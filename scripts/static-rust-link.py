#!/usr/bin/env python3
"""Narrow static ORT link adapter for the locked ort-sys ARM64 consumer.

Use the actual native library directives from ort-sys, not an independently
guessed library order. Never bundle ORT into the Rust rlib; group the exact
archive block at final ELF link time. All other Rust and GCC calls pass through.
"""
import json
import os
from pathlib import Path
import re
import sys
import tempfile

CORE = {"onnxruntime_" + n for n in ("common","flatbuffers","framework","graph",
        "lora","mlas","optimizer","providers","session","util")}
REQUIRED = CORE | {"onnxruntime_providers_xnnpack","XNNPACK","microkernels-prod",
                   "pthreadpool","re2","utf8_range","utf8_validity"}

def require(ok, message):
    if not ok:
        raise RuntimeError(message)

def root():
    return Path(os.environ["ORT_LIB_PATH"]).resolve(strict=True)

def evidence_dir():
    return Path(os.environ["ORT_LINK_EVIDENCE"])

def record(prefix, obj):
    with tempfile.NamedTemporaryFile(mode="w", dir=evidence_dir(), prefix=prefix,
                                     suffix=".json", delete=False) as stream:
        json.dump(obj, stream, indent=2)

def rustc(args):
    tool, *args = args
    if "--crate-name" not in args or args[args.index("--crate-name")+1] != "ort_sys" \
            or "--crate-type" not in args:
        os.execvp(tool, [tool, *args])
    require("--target" in args and args[args.index("--target")+1] == "aarch64-unknown-linux-gnu",
            "Wrong ort-sys target")
    require(any("ort-sys-2.0.0-rc.14" in a and a.endswith("/src/lib.rs") for a in args),
            "Wrong ort-sys source")
    libs, paths = [], []
    actual = list(args)
    i = 0
    while i < len(args):
        arg = args[i]
        if arg in ("-L", "-l"):
            require(i+1 < len(args), "Incomplete link flag")
            flag, value, index, prefix = arg, args[i+1], i+1, ""
            i += 2
        elif len(arg) > 2 and arg.startswith(("-L", "-l")):
            flag, value, index, prefix = arg[:2], arg[2:], i, arg[:2]
            i += 1
        else:
            i += 1
            continue
        if flag == "-L" and value.startswith("native="):
            p = Path(value[7:]).resolve()
            require(p == root() or root() in p.parents, "Foreign ORT native directory")
            paths.append(str(p))
        elif flag == "-l" and value.startswith("static"):
            require(value.startswith("static="), "Unexpected static modifier")
            name = value[7:]
            require(re.fullmatch(r"[A-Za-z0-9_+-]+", name), "Unsafe library name")
            libs.append(name)
            actual[index] = prefix + "static:-bundle=" + name
        elif flag == "-l":
            require("onnxruntime" not in value.lower(), "Dynamic ORT not allowed")
    require(REQUIRED.issubset(libs) and str(root()) in paths, "Incomplete static ORT directives")
    record("rustc-", {"libraries": libs, "paths": paths})
    os.execvp(tool, [tool, *actual])

def linker(args):
    if "-lonnxruntime_common" not in args:
        os.execvp("gcc-14", ["gcc-14", *args])
    records = [json.loads(p.read_text()) for p in evidence_dir().glob("rustc-*.json")]
    require(records and all(x == records[0] for x in records), "Inconsistent ORT link evidence")
    libs, dirs = records[0]["libraries"], records[0]["paths"]
    expected = ["-l" + name for name in libs]
    hits = [i for i in range(len(args)) if args[i:i+len(expected)] == expected]
    require(len(hits) == 1, "Expected exact ordered native archive block")
    i = hits[0]
    j = i + len(expected)
    require(any(Path(a).name.startswith("libort_sys-") and a.endswith(".rlib") for a in args[:i]),
            "Missing Rust ort-sys input")
    modes = [a for a in args[:i] if a in ("-Wl,-Bstatic", "-Wl,-Bdynamic")]
    require(modes and modes[-1] == "-Wl,-Bstatic", "ORT block is not static")
    require(not any(a in expected for a in args[:i] + args[j:]), "Unexpected extra ORT library")
    paths = []
    for name in libs:
        candidates = [Path(d)/("lib"+name+".a") for d in dirs if (Path(d)/("lib"+name+".a")).is_file()]
        require(candidates, "Missing SDK archive: "+name)
        p = candidates[0].resolve(strict=True)
        require(root() in p.parents, "Archive escaped relocated SDK")
        paths.append(str(p))
    actual = args[:i] + ["-Wl,--start-group", *paths, "-Wl,--end-group"] + args[j:]
    record("link-", {"libraries": libs, "archives": paths})
    os.execvp("gcc-14", ["gcc-14", *actual])

if __name__ == "__main__":
    # Launcher symlinks select the mode without passing extra flags to Cargo.
    if Path(sys.argv[0]).name == "ort-rustc":
        rustc(sys.argv[1:])
    elif Path(sys.argv[0]).name == "ort-gcc":
        linker(sys.argv[1:])
    else:
        raise SystemExit("Invoke as ort-rustc or ort-gcc")
