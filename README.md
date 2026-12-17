# essentia-ort-build

Independent build recipes for ONNX Runtime CPU/MLAS and XNNPACK, intended for native ARM64 Linux consumers such as Essentia Analyser. The repository does not contain Essentia, FFmpeg, audio recordings, trained music models, private benchmark inputs or previous build artifacts.

## First milestone: native compile and synthetic qualification

- ONNX Runtime 1.31.0, exact upstream commit `402979ac1bef89dcd55add41eaa7277c407599eb`.
- XNNPACK commit `3cf85e705098622d59056dcb8f5f963ea7bb0a00`, pinned by the upstream dependency manifest.
- Native Linux ARM64, GCC 14, Release O3, CPU/MLAS and XNNPACK static archives, no PGO or LTO. No machine-specific global tuning or fast-math.
- Pinned Ubuntu base image. Apt packages are version-recorded, not fully snapshot-pinned; bit-for-bit reproducibility is not claimed.
- One public standard ARM64 CI job, explicit branch-specific request, no release, artifact upload or build cache. Tests use two tiny generated ONNX graphs (Identity and Conv), with exact FP32 values and actual provider placement checks.

The first candidate is intentionally not an SDK distribution. The build inventories real archives and links them by path for a C++ smoke probe. A separate relocated SDK and Rust/ort-sys consumer check are still required. Do not equate this new build with any previously built binary.

## Run locally on native ARM64 Linux

Use the builder image in `docker/arm64/Dockerfile`, and checkout the exact upstream ORT commit with recursive submodules. Mount the checked-out ORT source at `/ort-src`, this repository at `/work`, and an empty writable build output at `/out`. In the container:

```sh
git config --global --add safe.directory /ort-src
python3 -B /work/tests/test_contract.py
python3 -B /work/scripts/build-arm64.py --source /ort-src --build /out/native --jobs 3
python3 -B /work/tests/qualify-runtime.py --source /ort-src --build /out/native --output /out/probe
```

The build produces a local archive inventory and qualification diagnostics. No audio or user library is needed.

## Release policy

Own build and test code is MIT-licensed (see LICENSE). Third-party software retains its respective upstream licenses. ORT's MIT license and XNNPACK's BSD-3-Clause license do not alone cover the complete archive set. Before publishing SDK bytes, collect notices and licenses for actual native dependencies and headers, inspect package contents, verify exact static linkage with the intended consumer, and explicitly approve the package. Do not include an Essentia worker, FFmpeg distribution, or trained music models. Until that separate step, the workflow is compile/test only and no public SDK asset is produced.

## Source origin

This is a new, narrow implementation of the ARM64 O3 build policy. Public upstream ONNX Runtime and XNNPACK sources are fetched directly from their pinned revisions. No private Git history, private artifact, credentials, PGO training files or historical research records are imported.
