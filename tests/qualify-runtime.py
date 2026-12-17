#!/usr/bin/env python3
"""Generate tiny original ONNX fixtures, link static archives and check EP placement."""
import argparse
import hashlib
import json
from pathlib import Path
import struct
import subprocess

def require(condition, message):
    if not condition:
        raise RuntimeError(message)

# Only the small protobuf subset needed for these two fixtures. No downloaded
# model, generated protobuf dependency, or third-party model weights.
def varint(n):
    require(type(n) is int and n >= 0, "Invalid unsigned varint")
    out = bytearray()
    while n >= 128:
        out.append((n & 127) | 128)
        n >>= 7
    out.append(n)
    return bytes(out)

def integer(field, value):
    return varint(field << 3) + varint(value)

def blob(field, value):
    if isinstance(value, str):
        value = value.encode("ascii")
    return varint((field << 3) | 2) + varint(len(value)) + value

def value_info(name, shape):
    dims = b"".join(blob(1, integer(1, n)) for n in shape)
    tensor = integer(1, 1) + blob(2, dims)  # TensorProto.FLOAT
    return blob(1, name) + blob(2, blob(1, tensor))

def model(convolution):
    op = "Conv" if convolution else "Identity"
    node = blob(1, "x") + (blob(1, "w") if convolution else b"") + blob(2, "y") + blob(4, op)
    graph = blob(1, node) + blob(2, "synthetic-" + op)
    if convolution:
        weight = b"".join(integer(1, n) for n in (1,1,2,2))
        weight += integer(2, 1) + blob(8, "w") + blob(9, struct.pack("<4f", 1,0,0,1))
        graph += blob(5, weight)
    graph += blob(11, value_info("x", (1,1,3,3) if convolution else (2,)))
    graph += blob(12, value_info("y", (1,1,2,2) if convolution else (2,)))
    return integer(1, 8) + blob(7, graph) + blob(8, integer(2, 13))

def check_trace(path, expected, conv):
    events = json.loads(path.read_text())
    nodes = [e for e in events if e.get("cat") == "Node" and e.get("ph") == "X"]
    relevant = [e for e in nodes if e.get("args", {}).get("provider") == expected
                and (not conv or e.get("args", {}).get("op_name") == "Conv")]
    require(bool(relevant), f"No expected operation on {expected}")
    if expected == "CPUExecutionProvider":
        require(not any(e.get("args", {}).get("provider") == "XnnpackExecutionProvider" for e in nodes),
                "CPU control unexpectedly executed XNNPACK")
    return {"trace": path.name, "expected_provider": expected, "matching_nodes": len(relevant)}

def main():
    parser = argparse.ArgumentParser(description=__doc__)
    for name in ("source", "build", "output"):
        parser.add_argument("--"+name, type=Path, required=True)
    args = parser.parse_args()
    src = args.source.resolve(strict=True)
    build = args.build.resolve(strict=True)
    release = build / "Release"
    out = args.output.resolve()
    out.mkdir()
    report = json.loads((build / "native-report.json").read_text())
    require(report["distribution_approved"] is False, "Unexpected publication status")
    # Use the actual archive inventory rather than implicit system -l resolution.
    # This first smoke probe is NOT the final ort-sys SDK consumer qualification.
    paths = []
    for entry in report["archives"]:
        path = (release / entry["path"]).resolve(strict=True)
        require(path.is_relative_to(release) and path.is_file(), "Invalid archive path")
        with path.open("rb") as stream:
            require(hashlib.file_digest(stream, "sha256").hexdigest() == entry["sha256"], "Archive hash changed")
        paths.append(path)
    require(paths and len(paths) == len(set(paths)), "Missing or duplicate archives")
    (out / "identity.onnx").write_bytes(model(False))
    (out / "conv.onnx").write_bytes(model(True))
    exe = out / "probe"
    command = ["g++-14", "-std=c++17", "-O2",
               "-I" + str(src / "include/onnxruntime/core/session"),
               str(Path(__file__).with_name("runtime-probe.cpp").resolve()),
               "-o", str(exe), "-Wl,--start-group", *map(str, paths), "-Wl,--end-group",
               "-pthread", "-ldl", "-lrt", "-latomic", "-lm"]
    subprocess.run(command, check=True)
    dynamic = subprocess.check_output(["readelf", "-d", exe], text=True)
    require("libonnxruntime.so" not in dynamic, "Unexpected dynamic ORT")
    subprocess.run([exe, "identity.onnx", "conv.onnx"], cwd=out, check=True)
    results = []
    for name, provider, conv in (
        ("identity-cpu", "CPUExecutionProvider", False),
        ("conv-cpu", "CPUExecutionProvider", True),
        ("conv-xnnpack", "XnnpackExecutionProvider", True),
    ):
        traces = list(out.glob(name + "*.json"))
        require(len(traces) == 1, "Expected exactly one trace for " + name)
        results.append(check_trace(traces[0], provider, conv))
    print(json.dumps({"status": "SYNTHETIC_QUALIFICATION_PASS", "placement": results,
                      "linked_archive_count": len(paths), "distribution_approved": False}, indent=2))

if __name__ == "__main__":
    main()
