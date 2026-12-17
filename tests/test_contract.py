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

class Contract(unittest.TestCase):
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
