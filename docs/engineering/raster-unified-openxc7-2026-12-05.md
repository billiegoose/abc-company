# Raster runtime on the shared OpenXC7 backend

Task 48, December 5, 2026. Software implementation and configuration-equivalence evidence only. No physical FPGA, flash or camera operation was performed.

The maintained `raster-engine/runtime` recipe now selects `fpgatool-openxc7`. It retains trusted preparation, fixed-register elaboration, seed 4, corrected RFV2 timing, four clock requirements and the existing runtime memory contract. The common implementation sequence is elaborate, map, route, accept, pack and verify device identity. The recipe selects late memory padding, XC7 normalization and BRAM input buffering, including packed parity data lanes. The mapping passes do not dispatch on the target name. The reviewed raster memory contract is a separate structural acceptance check. Historical experimental entry points remain available but are not the maintained target backend.

Fresh successful attempt: `tools/fpgatool/build/basys3/raster_engine_runtime_20261205_195954_2b8f0fdd73cc408d9a09bcf44767a487` in the Task 48 worktree. All 14 manifest stages passed, including source and staged-source identity, corrected timing generation, acceptance and publication. Bitstream SHA-256: `b55c84ccb08a568759c206083a1eeafda16cd1066f70795be084a578cfa2433a`.

The original canonical rebuild, `raster_engine_20261130_234213_8a5aff77` in the primary checkout, was read without modification. The following old and new artifacts have identical SHA-256 digests (logical file bytes, including compressed retained netlists):

| Old artifact | New artifact | SHA-256 |
| --- | --- | --- |
| fixed-route-input.json | top.json | e0213f3c36422e3677907bbc0decbe47f2d17dd9c737630522c6513fa79f1e8d |
| fixed-60-routed.json | routed.json | 1c38d3597327d2e7275d8f549c07677badb08aa474c5417c5818f89bc505a1de |
| fixed-60.fasm | top.fasm | 0b273d91671b7bb88dd694dc848063c1c01b6db89fc2089183bcd6aad4f282d7 |
| fixed-60.frames | top.frames | b1c9bbeb60c0a7fa706e3d7d5355949b4f80957276ff1266d4f3cdefdfc4b425 |

The full bitstream hash differs; configuration frame identity is established independently of the bitstream container. This is reproduction evidence, not a replacement for the historically programmed artifacts or human observations.

| Clock | Required MHz | Achieved MHz |
| --- | ---: | ---: |
| Pixel | 148.5 | 183.722214 |
| Renderer | 74.25 | 84.580902 |
| USER command DRCK | 12 | 318.979279 |
| USER command UPDATE | 12 | 1043.841309 |

Modeled hold violations: zero. The narrow USER1 CDC exception remains explicitly reported with two FDCE consumers, not classified as an interior hold pass. Mapped resources: 9,243 LUTs, 8,931 FFs, 21 RAMB36 and 2 RAMB18 (44 RAMB18 equivalents), zero DSPs. Eleven logical memories padded; 112 identity LUTs retained through route; zero undefined FDSE data-input repairs required. The shared acceptance gate replayed the retained original implementation successfully before the fresh build (68.51 s). The current qualification reuse path independently accepted the fresh manifest and verified 16 retained implementation reports (66.64 s).

The initial build failed because the current project font metrics catalog was not included in staged source. The staging helper and recipe inputs now include `scene-font-metrics.json`, with a regression comparing the actual staged bytes. The retry passed with the original configuration payload. No source compiler pin was changed.

The admitted build reserved 12 GB peak and 5 GB retained growth under the cooperative capacity lease; measured free space was 58,385,047,552 bytes at admission and 52,452,536 KiB after completion. Retained netlists were losslessly compressed by the existing mechanism. The lease was released. The attempt is retained as ordinary reproduction evidence, not newly promoted physical qualification.

Final host regression: 134 test executions across the twelve selected suites passed. This covers qualification, RFV2 mapping, UART font qualification, recipes, manifests, generic transforms, OpenXC7 acceptance, legacy raster acceptance, prepared-target dispatch, Vivado benchmark/backend contracts and Pypeline parity. The complete HDL behavioral and physical qualification suites were not rerun.

## Review round 1

Padding-only recipes now verify the mapped handoff by comparing the canonical encoding of `fixed-mapped.json` with `top.json`. Normalized recipes retain their existing chained normalization and buffering replay. The new regression rejects independently altered mapped and route-input artifacts even when the coarse padding projection and audit remain valid. Nine transform tests passed in the pinned simulation shell; 65 additional recipe, acceptance and qualification tests passed in the configured local environment. No implementation or physical rerun was performed for this acceptance-only change. The original implementation evidence remains unchanged.
