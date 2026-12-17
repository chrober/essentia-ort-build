#!/usr/bin/env python3
"""Build a native Linux/aarch64 static ORT + XNNPACK candidate, without publishing it."""
import argparse
import hashlib
import json
import os
from pathlib import Path
import platform
import re
import subprocess
import sys

ORT_COMMIT = "402979ac1bef89dcd55add41eaa7277c407599eb"
ORT_VERSION = "1.31.0"
XNNPACK_COMMIT = "3cf85e705098622d59056dcb8f5f963ea7bb0a00"
XNNPACK_SHA1 = "6f6bbba627241f89463ca845febaf063982b34fe"
DISABLED = (
    "BUILD_SHARED_LIB", "USE_DML", "USE_CUDA", "USE_TENSORRT",
    "USE_DNNL", "USE_OPENVINO", "USE_COREML", "USE_NNAPI_BUILTIN",
    "USE_QNN", "USE_ROCM", "USE_MIGRAPHX", "USE_WEBGPU",
    "USE_TELEMETRY", "USE_WINDOWS_TELEMETRY", "USE_KLEIDIAI", "USE_SVE",
    "USE_ARM_NEON_NCHWC", "ENABLE_LTO", "ENABLE_TRAINING",
    "ENABLE_PYTHON", "BUILD_UNIT_TESTS", "MINIMAL_BUILD",
    "DISABLE_CONTRIB_OPS", "USE_VCPKG",
)
DEFINES = {
    **{"onnxruntime_" + key: "OFF" for key in DISABLED},
    "onnxruntime_USE_XNNPACK": "ON",
    "onnxruntime_ENABLE_CPUINFO": "ON",
    "XNNPACK_ENABLE_KLEIDIAI": "OFF",
    "XNNPACK_BUILD_ALL_MICROKERNELS": "OFF",
    "XNNPACK_LIBRARY_TYPE": "static",
    "CMAKE_SKIP_INSTALL_RULES": "ON",
    "FETCHCONTENT_TRY_FIND_PACKAGE_MODE": "NEVER",
    "BUILD_SHARED_LIBS": "OFF",
    "CMAKE_EXPORT_COMPILE_COMMANDS": "ON",
}
CORE = ["common", "flatbuffers", "framework", "graph", "lora",
        "mlas", "optimizer", "providers", "session", "util", "providers_xnnpack"]
REQUIRED = [(f"libonnxruntime_{name}.a",) for name in CORE] + [
    ("_deps/onnx-build/libonnx.a",),
    ("_deps/onnx-build/libonnx_proto.a",),
    ("_deps/pytorch_cpuinfo-build/libcpuinfo.a",),
    ("_deps/re2-build/libre2.a",),
    ("_deps/protobuf-build/libprotobuf-lite.a", "_deps/protobuf-build/libprotobuf.a"),
    ("_deps/googlexnnpack-build/libXNNPACK.a",),
    ("_deps/googlexnnpack-build/libmicrokernels-prod.a",
     "_deps/googlexnnpack-build/libxnnpack-microkernels-prod.a"),
    ("_deps/pthreadpool-build/libpthreadpool.a",),
]
UNSAFE = re.compile(r"(?:-march=native|-mcpu=native|-mtune=native|-ffast-math|-Ofast|-flto(?:=[^\s]+)?)(?:\s|[\"']|$)")
GLOBAL_ISA = re.compile(r"(?:^|\s)(?:-march=|-mcpu=|-mtune=|-m(?:sve|neon))")

def require(condition, message):
    if not condition:
        raise RuntimeError(message)

def run(*args, cwd=None):
    cmd = [str(x) for x in args]
    print("+", subprocess.list2cmdline(cmd), flush=True)
    subprocess.run(cmd, cwd=cwd, check=True)

def capture(*args, cwd=None):
    return subprocess.check_output([str(x) for x in args], cwd=cwd, text=True).strip()

def sha(path):
    with path.open("rb") as stream:
        return hashlib.file_digest(stream, "sha256").hexdigest()

def validate_pins(src):
    require(capture("git", "rev-parse", "HEAD", cwd=src) == ORT_COMMIT, "Wrong ORT commit")
    require((src / "VERSION_NUMBER").read_text().strip() == ORT_VERSION, "Wrong ORT version")
    require(not capture("git", "status", "--porcelain", "--untracked-files=no", cwd=src), "Dirty upstream tree")
    submodules = capture("git", "submodule", "status", "--recursive", cwd=src)
    require(not any(line.startswith(("-", "+", "U")) for line in submodules.splitlines()),
            "Uninitialized or modified submodule")
    deps = (src / "cmake/deps.txt").read_text().splitlines()
    expected = f"googlexnnpack;https://github.com/google/XNNPACK/archive/{XNNPACK_COMMIT}.zip;{XNNPACK_SHA1}"
    require([line for line in deps if line.startswith("googlexnnpack;")] == [expected], "Wrong XNNPACK dependency pin")
    return {"ort_commit": ORT_COMMIT, "ort_version": ORT_VERSION, "xnnpack_commit": XNNPACK_COMMIT,
            "deps_sha256": sha(src / "cmake/deps.txt"), "submodules": submodules.splitlines()}

def cache_entries(path):
    result = {}
    for line in path.read_text().splitlines():
        if line.startswith(("#", "//")) or "=" not in line:
            continue
        key, value = line.split("=", 1)
        if ":" in key:
            result[key.split(":", 1)[0]] = value
    return result

def validate_cache(cache):
    for key, expected in DEFINES.items():
        require(cache.get(key) == expected, f"Unexpected {key}: {cache.get(key)}")
    require(cache.get("CMAKE_BUILD_TYPE") == "Release", "Not Release")
    for language in ("C", "CXX"):
        require(cache.get(f"CMAKE_{language}_FLAGS_RELEASE") == "-O3 -DNDEBUG", "Expected GCC O3")
    for key, value in cache.items():
        if re.fullmatch(r"CMAKE_(C|CXX|ASM)_FLAGS(?:_.*)?", key):
            require(not GLOBAL_ISA.search(value) and not UNSAFE.search(value), f"Unsafe global flags: {key}")

def check_commands(path):
    rows = json.loads(path.read_text())
    require(rows, "No compile commands")
    for row in rows:
        cmd = row.get("command") or " ".join(row["arguments"])
        require(not UNSAFE.search(cmd), f"Unsafe optimization: {row['file']}")
    return len(rows)

def planned_targets(release):
    listing = capture("ninja", "-t", "targets", "all", cwd=release)
    return {line.rsplit(": ", 1)[0] for line in listing.splitlines() if ": " in line}

def choose_targets(targets):
    chosen = []
    for group in REQUIRED:
        candidate = next((name for name in group if name in targets), None)
        require(candidate is not None, f"Missing required archive target: {group}")
        chosen.append(candidate)
    # Complete the full static dependency families rather than relying on
    # Ninja's default target to materialize every transitive library.
    families = ("_deps/abseil_cpp-build/absl/", "_deps/protobuf-build/third_party/utf8_range/")
    chosen.extend(sorted(name for name in targets
                         if name.startswith(families) and name.endswith(".a")))
    require(any("libabsl_base.a" in x for x in chosen), "Missing Abseil targets")
    require(any("libutf8_validity.a" in x for x in chosen), "Missing UTF8 validation target")
    return list(dict.fromkeys(chosen))

def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--source", type=Path, required=True)
    parser.add_argument("--build", type=Path, required=True)
    parser.add_argument("--jobs", type=int, default=3, choices=range(1, 5))
    args = parser.parse_args()
    require(sys.platform == "linux" and platform.machine() == "aarch64", "Native Linux ARM64 required")
    require(os.environ.get("CC") == "gcc-14" and os.environ.get("CXX") == "g++-14", "Use GCC 14")
    for var in ("CFLAGS", "CXXFLAGS", "CPPFLAGS", "LDFLAGS", "RUSTFLAGS", "CARGO_ENCODED_RUSTFLAGS"):
        require(not os.environ.get(var), f"Unexpected environment override: {var}")
    source = args.source.resolve(strict=True)
    build = args.build.resolve()
    require(not build.exists(), "Use a fresh build directory")
    pins = validate_pins(source)
    build.mkdir(parents=True)
    common = [sys.executable, source / "tools/ci_build/build.py",
              "--build_dir", build, "--config", "Release", "--cmake_generator", "Ninja",
              "--parallel", args.jobs, "--skip_tests", "--skip_submodule_sync", "--use_xnnpack"]
    if os.getuid() == 0:
        common.append("--allow_running_as_root")
    definitions = [f"{k}={v}" for k, v in DEFINES.items()]
    run(*common, "--update", "--cmake_extra_defines", *definitions, cwd=source)
    release = build / "Release"
    validate_cache(cache_entries(release / "CMakeCache.txt"))
    check_commands(release / "compile_commands.json")
    targets = choose_targets(planned_targets(release))
    run(*common, "--build", "--cmake_extra_defines", *definitions, cwd=source)
    missing = [target for target in targets if not (release / target).is_file()]
    if missing:
        run("ninja", "-j", args.jobs, *missing, cwd=release)
    validate_cache(cache_entries(release / "CMakeCache.txt"))
    units = check_commands(release / "compile_commands.json")
    require(all((release / target).is_file() and (release / target).stat().st_size for target in targets),
            "Required static library missing or empty")
    require(validate_pins(source) == pins, "Source identity changed")
    archives = sorted(p for p in release.rglob("*.a")
                      if not any(part.endswith(("-src", "-subbuild")) for part in p.relative_to(release).parts))
    inventory = [{"path": p.relative_to(release).as_posix(), "bytes": p.stat().st_size,
                  "sha256": sha(p)} for p in archives]
    report = {"schema": "ort-arm64-native-candidate-v1", **pins, "defines": DEFINES,
              "compiler": capture("gcc-14", "--version"), "compile_units": units,
              "required_targets": targets, "archives": inventory, "distribution_approved": False}
    (build / "native-report.json").write_text(json.dumps(report, indent=2) + "\n")
    print(f"NATIVE_COMPILE_PASS: {len(archives)} archives; no publication", flush=True)

if __name__ == "__main__":
    main()
