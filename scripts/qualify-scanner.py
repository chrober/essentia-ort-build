#!/usr/bin/env python3
"""Qualify the real Rust consumer against a relocated local SDK, no publication."""
import argparse
import hashlib
import json
import os
from pathlib import Path
import shutil
import subprocess

def require(ok, message):
    if not ok:
        raise RuntimeError(message)

def sha(path):
    with path.open("rb") as f:
        return hashlib.file_digest(f, "sha256").hexdigest()

def run(*args, cwd=None, env=None):
    subprocess.run([str(x) for x in args], cwd=cwd, env=env, check=True)

def main():
    p = argparse.ArgumentParser(description=__doc__)
    for name in ("source", "native", "scanner", "probe", "output"):
        p.add_argument("--"+name, type=Path, required=True)
    a = p.parse_args()
    source, native, scanner, probe = [x.resolve(strict=True) for x in (a.source,a.native,a.scanner,a.probe)]
    out = a.output.resolve()
    out.mkdir()
    report = json.loads((native/"native-report.json").read_text())
    require(report["distribution_approved"] is False, "Unexpected publication status")
    release = native/"Release"
    relocated = out/"sdk/Release"
    relocated.mkdir(parents=True)
    inventory = []
    for item in report["archives"]:
        src = (release/item["path"]).resolve(strict=True)
        dst = relocated/item["path"]
        require(src.is_relative_to(release) and dst.resolve().is_relative_to(relocated)
                and sha(src)==item["sha256"], "Unexpected SDK input")
        dst.parent.mkdir(parents=True, exist_ok=True)
        shutil.copyfile(src,dst)
        require(sha(dst)==item["sha256"], "Relocation changed bytes")
        inventory.append(item)
    xnn = relocated/"_deps/googlexnnpack-build"
    alias = xnn/"libmicrokernels-prod.a"
    original = xnn/"libxnnpack-microkernels-prod.a"
    if not alias.exists():
        require(original.is_file(), "Missing XNNPACK production microkernels")
        shutil.copyfile(original,alias)
        inventory.append({"path":alias.relative_to(relocated).as_posix(),"bytes":alias.stat().st_size,
                          "sha256":sha(alias),"alias_of":original.relative_to(relocated).as_posix()})
    require(alias.is_file(), "Missing Rust consumer alias")
    # Inventory actual compiled native dependency trees and notice candidates.
    # This is evidence for review, not a licence determination or redistribution clearance.
    evidence = []
    for dep in sorted((release/"_deps").glob("*-src")):
        if not dep.is_dir():
            continue
        notices = []
        for f in sorted(dep.iterdir()):
            if f.is_file() and f.name.lower().startswith(("license","licence","copying","notice","copyright")):
                notices.append({"name":f.name,"sha256":sha(f)})
        evidence.append({"source_tree":dep.name,"notice_candidates":notices})
    manifest = {"schema":"ort-relocated-candidate-v1","native_archives":inventory,
                "dependency_notice_candidates":evidence,"ort_license_sha256":sha(source/"LICENSE"),
                "ort_third_party_notices_sha256":sha(source/"ThirdPartyNotices.txt"),
                "distribution_approved":False}
    (out/"sdk-inventory.json").write_text(json.dumps(manifest,indent=2)+"\n")
    print(json.dumps({"candidate_inventory":manifest},indent=2),flush=True)
    links = out/"link-evidence"
    links.mkdir()
    adapter = out/"static-rust-link.py"
    shutil.copyfile(Path(__file__).with_name("static-rust-link.py"),adapter)
    adapter.chmod(0o755)
    for name in ("ort-rustc","ort-gcc"):
        (out/name).symlink_to(adapter.name)
    env = dict(os.environ, ORT_LIB_PATH=str(relocated), ORT_SKIP_DOWNLOAD="1",
               ORT_PREFER_DYNAMIC_LINK="0", ORT_LINK_EVIDENCE=str(links),
               RUSTC_WRAPPER=str(out/"ort-rustc"),
               CARGO_TARGET_AARCH64_UNKNOWN_LINUX_GNU_LINKER=str(out/"ort-gcc"),
               CARGO_TARGET_DIR=str(out/"target"), CARGO_INCREMENTAL="0",
               ESSENTIA_SYNTHETIC_CONV_MODEL=str(probe/"conv.onnx"))
    require(Path(env["ESSENTIA_SYNTHETIC_CONV_MODEL"]).is_file(), "Missing synthetic Conv")
    target = "aarch64-unknown-linux-gnu"
    run("cargo","test","--locked","--target",target,"--features","xnnpack",
        cwd=scanner,env=env)
    run("cargo","build","--locked","--release","--target",target,"--features","xnnpack",
        cwd=scanner,env=env)
    exe = out/"target"/target/"release/essentia-analyser"
    for cmd in (("--help",),("analyze-features","--help"),("scan-features","--help")):
        help_text = subprocess.check_output([exe,*cmd],text=True)
        if len(cmd)==2:
            require("--inference-provider" in help_text, "Missing provider CLI")
        print(help_text)
    dynamic = subprocess.check_output(["readelf","-d",exe],text=True)
    require("libonnxruntime.so" not in dynamic,"Unexpected dynamic ORT")
    print(dynamic)
    ldd = subprocess.check_output(["ldd",exe],text=True)
    require("not found" not in ldd, "Missing runtime library")
    print(ldd)
    records = [json.loads(p.read_text()) for p in links.glob("link-*.json")]
    require(records and all(len(r["libraries"])==len(r["archives"]) and
                            all(Path(x).is_relative_to(relocated) for x in r["archives"]) for r in records),
            "Missing relocated static link evidence")
    print(json.dumps({"status":"RUST_SCANNER_CANDIDATE_PASS","scanner_sha256":sha(exe),
                      "native_link_counts":[len(r["libraries"]) for r in records],
                      "distribution_approved":False},indent=2))
if __name__=="__main__":
    main()
