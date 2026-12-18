# ARM64 candidate distribution review — 2026-12-18

## Qualified technical baseline

Run 50247822319, job 154975609439, producer revision 2cf84574a1da442ad74343adb49c7f3115f80394, consumer cae756f8a460e78f4070b9886f8141d8d0f5ac7d. 127/127 Rust tests, fresh package replay 1/1 synthetic Conv test, 76 ordered and 76 unique native archives. Native archive payload 135986448 bytes, candidate tar.gz 28038830 bytes SHA256 e87159c71a997c9043c710ac3256208cd0536686fd4b574efc0e066109f5ed2d. Scanner SHA256 3ed24311fa9cbcd0a1d3f5bb4ede5e9c6872971cf4a6848000be12b820b855fd, identical to previous qualified release and replay. Compile-only: no downloadable artifact exists.

ELF version requirements: GLIBC through 2.39, GLIBCXX through 3.4.31, CXXABI through 1.3.15, GCC through 4.2.0. Exact version requirements grouped by the five needed shared libraries are in the log. CI runtime success is not target runtime qualification.

## Native review scope

The compiler evidence in that run combined configured translation units with Ninja-recorded dependencies; it is conservative and does not prove each input is in a final linked object. The new collector separates those measures and records existing build-observed files by relative path and SHA256. Include header-only dependencies in the review even when no archive of their own is linked.

| Source tree | Previous compiler-input count | Review |
|---|---:|---|
| abseil_cpp |446|Apache-2.0 root licence; nested code review|
| date |0|Fetched, no observed input in previous evidence; retain notice|
| eigen3 |369|MPL-2.0 and compatible third-party licences; source availability|
| flatbuffers |93|Apache-2.0 and nested notices|
| fxdiv |1|Retain upstream licence|
| googlexnnpack |1078|BSD-3-Clause and applicable notices|
| gsl |10|Retain upstream and nested notices|
| kleidiai |343|Do not infer exclusion solely from CMake switch; previous collector missed LICENSES/Apache-2.0.txt and LICENSES/BSD-3-Clause.txt|
| mp11 |27|Boost-1.0; standalone archive omits referenced text|
| nlohmann_json |45|Retain upstream and nested notices|
| onnx |156|Apache-2.0, NOTICE|
| protobuf |664|Retain upstream and nested notices including utf8_range|
| pthreadpool |9|Retain upstream licence|
| pytorch_cpuinfo |25|Retain upstream and nested notices|
| re2 |39|Retain upstream licence|
| safeint |1|Retain upstream and nested notices|

All archive source URL/checksum pins are in the exact ORT cmake/deps.txt. The pinned KleidiAI v1.30.0 source tree (74b1a12d3620c89dae4766de640e064952000f4d) has both licence files in LICENSES. Mp11 boost-1.82.0 header include/boost/mp11.hpp explicitly references Boost Software License 1.0; the matching superproject licence file at https://github.com/boostorg/boost/blob/boost-1.82.0/LICENSE_1_0.txt has Git blob 36b7cd93cdfbac762f5be4c6ce276df2ea6305c2. This verbatim text is retained in third-party/boost/LICENSE_1_0.txt and hash-checked. The revised package collector captures LICENSES directory texts and REUSE .license files, requires the KleidiAI files, adds the Boost text, requires pins and notices for observed/configured inputs and emits SOURCE-AVAILABILITY.md. New tests cover these cases. No new native build requested solely for this correction; tests still need execution.

Eigen's pinned COPYING.README identifies primary MPL-2.0 with compatible third-party files. MPL section 3.2 requires informing recipients of executable form how to obtain applicable source code form. See https://www.mozilla.org/en-US/MPL/2.0/ and https://www.mozilla.org/en-US/MPL/2.0/FAQ/. Pinned upstream archive URL and SHA1 are evidence, not proof of actual source availability or absence of modifications. Verify upstream archive retrieval, actual build-time modifications and source delivery before release. Do not blanket-label SDK MIT.

## Open release gates

1. Read-only target ABI preflight against exact ELF needs; real target launch and Conv/real audio still required.
2. Run the updated collector and tests, verify exact compiler input/notice inventory, upstream source availability and any local patches. Review nested licences including ORT submodules and protobuf dependencies. Review actual Rust/Cargo/runtime dependencies separately for a scanner binary, not as though they were part of the native SDK.
3. Explicit distribution decision for the actual reviewed package. Keep licence and source notice evidence with the SDK and scanner. No native Essentia/FFmpeg worker, music model or user data in this public package. No private artifact reuse or blanket approval of past packages.
4. Isolated Pi test using existing verified worker, separate DB, fixed 2 workers, ORT/XNNPACK one thread, batch one. Compare CPU and XNNPACK scores and verify scan provenance, incremental skip and bounded errors. Admission of historical data is separate.

No default branch changes, no publication and no further private build authorization.

## Qualification update — run 50256791135

Job 155005271948 completed successfully at 2026-12-18 09:10:33 UTC. Consumer cae756f8a460e78f4070b9886f8141d8d0f5ac7d; 127/127 Rust tests and 1/1 replay test passed. SDK_PACKAGE_REPLAY_PASS; 76 unique archives and 76 static directives, 135986448 payload bytes, 28232498 compressed bytes. SDK SHA256 9849eaafe01c0736f42010484fa8d9cd1f54f204cbb40d34da1953c699ccb5eb. Scanner SHA256 unchanged: 3ed24311fa9cbcd0a1d3f5bb4ede5e9c6872971cf4a6848000be12b820b855fd.

The corrected collector reports 16 pinned dependency trees, 45 dependency notice entries and 14 ORT notice entries. KleidiAI: zero observed compiler inputs, 343 configured translation units, 10 notices; Mp11: 27 observed inputs, one notice; Eigen: 369 observed inputs, seven notices. This supersedes the earlier combined compiler-input interpretation. Counts are not proof of licence completeness. The run explicitly reports distribution_approved=false and the artifact API returns an empty list. No package is available for independent inspection or reuse.

Next packaging run should preserve exact source and notice evidence and the qualified SDK, subject to the distribution gate. Before rebuilding native code, obtain locked ARM64 Cargo metadata and feature/dependency graph using the exact scanner build features, distinguish build/dev dependencies from runtime dependencies, collect crate licence texts, and inspect bundled SQLite and any TLS linkage. Check Eigen source retrieval and build modifications. Keep the worker, models and private data outside the SDK/scanner packages. No additional performance experiment is needed.

## Subsequent development upload and remediation — 2026-12-18

Run 50265288660 succeeded at source da8894b6eb3b31159997af0cfaffb616e5630697 and reproduced the same scanner SHA256
`3ed24311fa9cbcd0a1d3f5bb4ede5e9c6872971cf4a6848000be12b820b855fd`
and SDK candidate SHA256
`9849eaafe01c0736f42010484fa8d9cd1f54f204cbb40d34da1953c699ccb5eb`.
The run uploaded development artifacts 17215582692 (scanner, retention 14 days)
and 17215383753 (SDK, retention 30 days), although the request and
candidate manifests still say `publish_binaries=false` and
`distribution_approved=false`.

**Review finding:** A downloadable Actions artifact in a public repository
is not exempt from distribution obligations merely because its name contains
"development" or no GitHub Release was created. The scanner artifact contained
native SDK source notices, but not the complete locked Rust crate notice inventory
or a separately reviewed bundled SQLite notice; actual Eigen source-availability
obligations also remain open. Thus the upload was premature relative to this
project's explicit pre-publication policy. Workflow artifact-upload steps were
removed in commit d7114e653e27ab14eaefe0eff58344057d0a5781, and
a source-level regression check was added. These corrective commits do **not**
remove the already-uploaded artifacts. Delete both artifacts through the
GitHub Actions run UI/API if the owner wishes to withdraw these publicly accessible
copies; their absence should be verified before treating the incident as closed.
No new native SDK rebuild is needed to address this review.

The standalone Rust licence inventory from analyser run 50264614152 is useful
review evidence and remains valid. It lists 101 package records on the
XNNPACK ARM64 target, but does not prove which native/static library code was
actually embedded. Do not equate complete Cargo-declared licence strings with
a complete binary distribution notice set. The outstanding work is inspection,
packaging and exact-source verification, not more speed benchmarking.
