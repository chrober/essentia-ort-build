#!/usr/bin/env python3
"""Build a narrow, local SDK candidate from qualified link inputs.

This is a packaging/replay gate, not permission to distribute binaries.
"""
import argparse
import gzip
import hashlib
import json
import os
from pathlib import Path
import re
import shutil
import subprocess
import tarfile

def require(ok, message):
    if not ok:
        raise RuntimeError(message)

def sha(path):
    with path.open("rb") as stream:
        return hashlib.file_digest(stream, "sha256").hexdigest()

def write(path, value):
    path.write_text(json.dumps(value, indent=2, sort_keys=True) + "\n")

def capture(*args, cwd=None):
    return subprocess.check_output([str(x) for x in args], cwd=cwd, text=True)

def link_records(directory, root):
    records = [json.loads(p.read_text()) for p in sorted(directory.glob("link-*.json"))]
    require(records, "Missing final link evidence")
    normalized = []
    for record in records:
        paths = []
        for value in record["archives"]:
            path = Path(value).resolve(strict=True)
            require(path.is_relative_to(root) and path.is_file(), "Archive escaped SDK")
            paths.append(path.relative_to(root).as_posix())
        require(len(paths) == len(record["libraries"]) == 76, "Unexpected locked link count")
        require(all(Path(p).name == "lib" + n + ".a" for p,n in zip(paths,record["libraries"])),
                "Archive names differ from link directives")
        normalized.append({"libraries":record["libraries"],"archives":paths})
    require(all(x == normalized[0] for x in normalized), "Inconsistent final link evidence")
    return normalized[0]

def copy_checked(source, destination, expected=None):
    require(source.is_file() and not source.is_symlink(), "Invalid package input " + str(source))
    destination.parent.mkdir(parents=True, exist_ok=True)
    require(not destination.exists(), "Duplicate package file")
    digest = sha(source)
    if expected is not None:
        require(digest == expected, "Source archive hash mismatch")
    shutil.copyfile(source, destination)
    require(sha(destination) == digest, "Copy changed bytes")
    return {"bytes": destination.stat().st_size,"sha256":digest}

NOTICE = re.compile(r"^(?:licen[cs]e|copying|copyright|notice|thirdpartynotices|third.party.notices|patents)(?:[._ -].*|[0-9].*)?$",re.I)

def notices(root, dest):
    result = []
    for parent, dirs, names in os.walk(root, followlinks=False):
        dirs[:] = sorted(d for d in dirs if d != ".git" and not (Path(parent)/d).is_symlink())
        for name in sorted(names):
            if not NOTICE.fullmatch(name):
                continue
            path = Path(parent)/name
            if not path.is_file() or path.is_symlink():
                continue
            rel = path.relative_to(root)
            item = copy_checked(path, dest/rel)
            result.append({"path":rel.as_posix(), **item})
    return result

def source_evidence(source, native, dest):
    release = native/"Release"
    dependencies = {}
    for line in (source/"cmake/deps.txt").read_text().splitlines():
        parts = line.strip().split(";")
        if len(parts) == 3 and not parts[0].startswith("#"):
            dependencies[parts[0]] = {"url":parts[1],"upstream_sha1":parts[2]}
    aliases = {"eigen3":"eigen","gsl":"microsoft_gsl","nlohmann_json":"json"}
    deps = sorted((release/"_deps").glob("*-src"))
    # Ninja's dependency log records the headers seen by compiled translation
    # units. This is conservative build-level evidence, not final object membership.
    used = set()
    commands = json.loads((release/"compile_commands.json").read_text())
    for row in commands:
        p = Path(row["file"])
        if not p.is_absolute():
            p = Path(row["directory"])/p
        used.add(p.resolve())
    for line in capture("ninja","-t","deps",cwd=release).splitlines():
        if line.startswith("    ") and line.strip():
            used.add((release/line.strip()).resolve())
    rows = []
    for tree in deps:
        if not tree.is_dir():
            continue
        name = tree.name.removesuffix("-src")
        pin = dependencies.get(aliases.get(name,name))
        files = [p for p in used if p.is_relative_to(tree)]
        existing = any(tree.iterdir())
        records = notices(tree, dest/"dependencies"/name)
        rows.append({"tree":tree.name,"source_pin":pin,"nonempty":existing,
                     "observed_compiler_inputs":len(files),
                     "notice_count":len(records),"notices":records})
    ort_notices = notices(source, dest/"onnxruntime")
    require(any(x["path"]=="LICENSE" for x in ort_notices) and
            any(x["path"]=="ThirdPartyNotices.txt" for x in ort_notices),
            "Missing root ORT notices")
    shutil.copyfile(source/"cmake/deps.txt",dest/"deps.txt")
    return {"ort_commit":capture("git","rev-parse","HEAD",cwd=source),
            "submodules":capture("git","submodule","status","--recursive",cwd=source).splitlines(),
            "upstream_manifest_sha256":sha(dest/"deps.txt"),
            "ort_notices":ort_notices,"dependencies":rows,
            "limitations":["Compiler inputs are build-level, not an exact list of linked object files.",
                           "Header-only and nested vendored dependencies need review.",
                           "Notice inventory is not a licence determination or redistribution clearance."]}

def archive_tree(tree, target):
    with target.open("wb") as stream:
        with gzip.GzipFile(filename="",mode="wb",fileobj=stream,mtime=0) as zipped:
            with tarfile.open(fileobj=zipped,mode="w",format=tarfile.PAX_FORMAT) as tar:
                for path in sorted(tree.rglob("*")):
                    require(not path.is_symlink(), "Symlink in candidate")
                    info = tar.gettarinfo(str(path), arcname=path.relative_to(tree).as_posix())
                    info.uid=info.gid=info.mtime=0
                    info.uname=info.gname=""
                    info.mode=0o755 if path.is_dir() else 0o644
                    if path.is_file():
                        with path.open("rb") as data:
                            tar.addfile(info,data)
                    else:
                        require(path.is_dir(),"Unexpected package entry")
                        tar.addfile(info)

def main():
    parser = argparse.ArgumentParser(description=__doc__)
    for name in ("source","native","consumer","scanner","probe","output"):
        parser.add_argument("--"+name,type=Path,required=True)
    a=parser.parse_args()
    source,native,consumer,scanner,probe=[p.resolve(strict=True) for p in
        (a.source,a.native,a.consumer,a.scanner,a.probe)]
    out=a.output.resolve()
    out.mkdir()
    original=(consumer/"sdk/Release").resolve(strict=True)
    linked=link_records(consumer/"link-evidence",original)
    inv=json.loads((consumer/"sdk-inventory.json").read_text())
    require(inv["distribution_approved"] is False,"Unexpected distribution status")
    known={x["path"]:x for x in inv["native_archives"]}
    stage=out/"candidate"
    release=stage/"Release"
    release.mkdir(parents=True)
    inventory=[]
    for rel in sorted(set(linked["archives"])):
        require(rel in known, "Unknown linked archive")
        copied=copy_checked(original/rel,release/rel,known[rel]["sha256"])
        inventory.append({"path":rel,**copied})
    evidence=stage/"source-notices"
    evidence.mkdir()
    sources=source_evidence(source,native,evidence)
    write(evidence/"inventory.json",sources)
    # This candidate targets ort-sys rc.14, not a general C/C++ SDK.
    write(stage/"sdk-manifest.json",{
        "schema":"ort-arm64-rust-sdk-candidate-v1",
        "target":"aarch64-unknown-linux-gnu","ort_sys":"2.0.0-rc.14",
        "ort_commit":sources["ort_commit"],"native_build":json.loads((native/"native-report.json").read_text())["defines"],
        "scanner_source":capture("git","rev-parse","HEAD",cwd=scanner),
        "archives":inventory,"ordered_link":linked,"distribution_approved":False})
    copy_checked(Path(__file__).with_name("static-rust-link.py"),stage/"static-rust-link.py")
    archive=out/"ort-arm64-rust-sdk-candidate.tar.gz"
    archive_tree(stage,archive)
    extracted=out/"unpacked"
    extracted.mkdir()
    with tarfile.open(archive,"r:gz") as tar:
        tar.extractall(extracted,filter="data")
    expected={p.relative_to(stage).as_posix():sha(p) for p in stage.rglob("*") if p.is_file()}
    actual={p.relative_to(extracted).as_posix():sha(p) for p in extracted.rglob("*") if p.is_file()}
    require(actual==expected,"Package roundtrip changed files")
    relocated=(extracted/"Release").resolve(strict=True)
    links=out/"replay-link-evidence"
    links.mkdir()
    adapter=extracted/"static-rust-link.py"
    adapter.chmod(0o755)
    for name in ("ort-rustc","ort-gcc"):
        (extracted/name).symlink_to(adapter.name)
    target="aarch64-unknown-linux-gnu"
    env=dict(os.environ,ORT_LIB_PATH=str(relocated),ORT_SKIP_DOWNLOAD="1",ORT_PREFER_DYNAMIC_LINK="0",
             ORT_LINK_EVIDENCE=str(links),RUSTC_WRAPPER=str(extracted/"ort-rustc"),
             CARGO_TARGET_AARCH64_UNKNOWN_LINUX_GNU_LINKER=str(extracted/"ort-gcc"),
             CARGO_TARGET_DIR=str(out/"replay-target"),CARGO_INCREMENTAL="0",
             ESSENTIA_SYNTHETIC_CONV_MODEL=str(probe/"conv.onnx"))
    require(Path(env["ESSENTIA_SYNTHETIC_CONV_MODEL"]).is_file(),"Missing synthetic fixture")
    # Fresh Cargo target: no previous rlib or full-SDK link result can satisfy replay.
    subprocess.run(["cargo","test","--locked","--target",target,"--features","xnnpack",
                    "features::tests::public_sdk_candidate_sessions_execute_synthetic_conv",
                    "--","--exact"],cwd=scanner,env=env,check=True)
    subprocess.run(["cargo","build","--locked","--release","--target",target,"--features","xnnpack"],
                   cwd=scanner,env=env,check=True)
    require(link_records(links,relocated)==linked,"Packaged SDK link set changed")
    exe=out/"replay-target"/target/"release/essentia-analyser"
    dynamic=capture("readelf","-d",exe)
    require("libonnxruntime.so" not in dynamic,"Unexpected dynamic ORT")
    versions=capture("readelf","--version-info",exe)
    print(versions)
    # Compact public evidence only; do not upload the candidate ZIP or binary.
    print(json.dumps({"status":"SDK_PACKAGE_REPLAY_PASS","archive_sha256":sha(archive),
        "archive_bytes":archive.stat().st_size,"unique_archives":len(inventory),
        "static_directives":len(linked["libraries"]),"archive_payload_bytes":sum(x["bytes"] for x in inventory),
        "scanner_sha256":sha(exe),"dependency_review":[{k:v for k,v in x.items() if k!="notices"}
             for x in sources["dependencies"]],"ort_notice_count":len(sources["ort_notices"]),
        "distribution_approved":False},indent=2),flush=True)

if __name__=="__main__":
    main()
