#!/usr/bin/env python3
"""Fast source-level contract checks for the public build; no native compilation."""
import importlib.util
import json
from pathlib import Path
import tempfile
import unittest

ROOT = Path(__file__).resolve().parents[1]
def load(name, path):
    spec = importlib.util.spec_from_file_location(name, ROOT / path)
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    return module

b = load("build_arm64", "scripts/build-arm64.py")
q = load("qualify_runtime", "tests/qualify-runtime.py")
pkg = load("package_sdk", "scripts/package-sdk-candidate.py")

class Contract(unittest.TestCase):
    def test_package_roundtrip_and_notice_inventory(self):
        import tarfile
        with tempfile.TemporaryDirectory() as folder:
            root = Path(folder)
            source = root / "source"
            source.mkdir()
            (source / "LICENSE").write_text("fixture licence")
            (source / "ThirdPartyNotices.txt").write_text("fixture notices")
            (source / "nested").mkdir()
            (source / "nested" / "COPYING.MPL2").write_text("fixture nested licence")
            (source / "nested" / "unrelated.bin").write_bytes(b"not a notice")
            (source / "LICENSES").mkdir()
            (source / "LICENSES" / "Apache-2.0.txt").write_text("fixture licence directory")
            (source / "LICENSES" / "BSD-3-Clause.txt").write_text("fixture BSD licence")
            (source / "nested" / "file.png.license").write_text("fixture REUSE notice")
            dest = root / "package"
            records = pkg.notices(source, dest)
            self.assertEqual({r["path"] for r in records},
                             {"LICENSE", "ThirdPartyNotices.txt", "nested/COPYING.MPL2",
                              "LICENSES/Apache-2.0.txt", "LICENSES/BSD-3-Clause.txt",
                              "nested/file.png.license"})
            archive = root / "candidate.tar.gz"
            pkg.archive_tree(dest, archive)
            unpacked = root / "unpacked"
            unpacked.mkdir()
            with tarfile.open(archive, "r:gz") as tar:
                tar.extractall(unpacked, filter="data")
            self.assertEqual(pkg.sha(dest / "LICENSE"), pkg.sha(unpacked / "LICENSE"))
            self.assertFalse((unpacked / "nested" / "unrelated.bin").exists())
            with self.assertRaises(RuntimeError):
                pkg.copy_checked(source / "LICENSE", root / "wrong", "0" * 64)

    def test_boost_notice_pin(self):
        import hashlib
        data = (ROOT / "third-party/boost/LICENSE_1_0.txt").read_bytes()
        blob = hashlib.sha1(b"blob "+str(len(data)).encode()+b"\0"+data).hexdigest()
        self.assertEqual(blob, "36b7cd93cdfbac762f5be4c6ce276df2ea6305c2")

    def test_unapproved_binary_uploads_remain_disabled(self):
        # A GitHub Actions artifact in a public repo is still downloadable;
        # calling it a development artifact does not clear licence obligations.
        request = json.loads((ROOT / ".github/scanner-qualification-request.json").read_text())
        workflow = (ROOT / ".github/workflows/arm64-rust-qualification.yml").read_text()
        self.assertIs(request["publish_binaries"], False)
        self.assertNotIn("actions/upload-artifact@", workflow)
        self.assertNotIn("gh release create", workflow)
        self.assertNotIn("softprops/action-gh-release", workflow)

    def test_release_policy(self):
        cache = dict(b.DEFINES, CMAKE_BUILD_TYPE="Release",
                     CMAKE_C_FLAGS_RELEASE="-O3 -DNDEBUG", CMAKE_CXX_FLAGS_RELEASE="-O3 -DNDEBUG")
        b.validate_cache(cache)
        for changes in ({"CMAKE_C_FLAGS_RELEASE": "-O2 -DNDEBUG"},
                        {"CMAKE_CXX_FLAGS": "-mcpu=cortex-a72"},
                        {"CMAKE_C_FLAGS": "-ffast-math"},
                        {"onnxruntime_ENABLE_LTO": "ON"},
                        {"onnxruntime_USE_XNNPACK": "OFF"}):
            with self.assertRaises(RuntimeError):
                b.validate_cache(dict(cache, **changes))

    def test_archive_completion(self):
        targets = {group[0] for group in b.REQUIRED}
        targets |= {"_deps/abseil_cpp-build/absl/base/libabsl_base.a",
                    "_deps/protobuf-build/third_party/utf8_range/libutf8_validity.a"}
        self.assertEqual(set(b.choose_targets(targets)), targets)
        with self.assertRaises(RuntimeError):
            b.choose_targets(targets - {"_deps/re2-build/libre2.a"})

    def test_synthetic_models(self):
        self.assertEqual(q.varint(128), b"\x80\x01")
        self.assertIn(b"Identity", q.model(False))
        self.assertIn(b"Conv", q.model(True))
        self.assertNotEqual(q.model(False), q.model(True))

    def test_placement(self):
        with tempfile.TemporaryDirectory() as folder:
            path = Path(folder) / "trace.json"
            path.write_text(json.dumps([{"cat":"Node","ph":"X","args":{
                "provider":"XnnpackExecutionProvider","op_name":"Conv"}}]))
            self.assertEqual(q.check_trace(path,"XnnpackExecutionProvider",True)["matching_nodes"],1)
            with self.assertRaises(RuntimeError):
                q.check_trace(path,"CPUExecutionProvider",True)

if __name__ == "__main__":
    unittest.main()
