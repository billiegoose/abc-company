# Task #89 — legacy backend retirement

The standard FPGA build system uses Nix. Obsolete experiments were retired at operator direction rather than migrated unnecessarily. Independent additive checkpoint research and Asgard remain outside this retirement.

## Continued migration: staged development and entrant BRAM probes

The typed development graph now accepts explicitly enumerated generated-source
snapshots. Attempt-directory names are excluded from the logical recipe. The
snapshot rejects unsafe inputs and generated receipts, and uses the bounded Nix
executor and existing capacity guard. Typed routing seed, timing rip-up, and
placement timing weight preserve elaboration and mapping derivation identities
while invalidating route, acceptance and packing. Raster lane acceptance is
shared with the original experimental caller.

The entrant probe's three variants now use the common staged graph, with
explicit padding selection/count, normalization, corrected RFV2 timing, direct
100 MHz board clock and variant-specific BRAM geometry/pin checks. The producer
publishes only an accepted packed export and retains its original output name.
No generated legacy shell scripts are used by this producer.

| Build | Modeled MHz | Hold violations | Bitstream SHA-256 |
| --- | ---: | ---: | --- |
| Staged Blink, seed 2, timing weight 20 | 261.0966 | 0 | `adbc81d721855614ec23f77a84eaee392e1a858baf38bf1d401d821b2b5923b9` |
| Entrant wide, seed 1 | 145.4969 | 0 | `46e0f9d958d0494249d3c893425f5a580cc88c128090fce0fd6d00b6a3f32605` |
| Entrant bytes, seed 1 | 120.8605 | 0 | `a2d3a3488470cc23b3e4aa41df4ebbd901725301245736d71cdece283c1a8692` |
| Entrant split, seed 1 | 134.9164 | 0 | `4f5aee919664b09c3b373b5e5582f8520cd14c150129dcf3c9d2061d76d84de5` |

All three entrant invocations passed the typed acceptance and device-identity
gates. These are modeled implementation results, not vendor signoff or new
physical qualification. No board access occurred.

## Subsequent retirement-first disposition

The operator explicitly redirected the task from migrating obsolete experiments to retiring them.

- Entrant BRAM probe: migrated to immutable typed Nix development stages in `da751f1`; wide, bytes and split variants passed build acceptance and packing.
- Raster ROM, dynamic rectangle/stripes, scene and demand board-build paths, legacy reseeding, and Amber board-build variants: retired. Simulation, export and reusable staging functions remain.
- Standalone UART font board demos, filesystem SPI probes, file-bus and shared-clock probes: retired in `dae317e`; shared modules and useful simulation fixtures remain. The font-reader compiler fixture remains.
- Generic PipelineC wrapper and split legacy raster implementation scripts: deleted. Relevant wrapper tests now inspect the canonical implementation stages; historical timing-report validation remains available.
- Mini-filesystem UART shell and bespoke raster Vivado benchmark: explicitly retired at operator direction, including their exclusive recipes, scripts and tests. Shared MFS1, live flash, JTAG and Vivado enrollment/execution infrastructure remain.
- Historical additive physical-checkpoint research remains a distinct experiment family. Asgard is outside the fpgatool backend retirement.

Verification: 89 targeted FPGA tooling tests and 11 raster image/workspace tests passed. A further shared-subsystem run completed 107 tests with four skips and no failures. All 21 registered targets validated. Production preparation completed for both pre-retirement and post-retirement sources; the runtime entry and four principal firmware modules were byte-identical. This is not a fresh routed-bitstream qualification. The wider host raster test run encountered a missing distutils dependency in the local compiler environment. The guest quota prevented a fresh large raster implementation; neither storage admission nor acceptance policy was relaxed. The mini-filesystem build failed before the decision to retire that experiment, and no success is claimed for it.

## Qualification and cache policy

All 20 board targets now carry target-local `qualification.yaml` records, preserving 23 historical physical passes and original operator observations. Git commit, Nix input fingerprint, bitstream SHA-256 and observation date identify the tested artifact. The simulation-only target requires no physical checklist. All 21 evaluated recipes remained identical across the target-directory reorganization. Editing qualification metadata left all five Blink stage derivation and output paths unchanged.

Superseded aggregate reports, archive-driven eviction restrictions and special historical retirement commands were removed. Native reclamation recovered 9.15 GB of guest project quota and guest discard recovered 51.51 GB on the external backing volume. The 20 GB physical free-space reserves, guest quota and native Nix liveness checks remain unchanged. All 106 combined storage, execution, manifest and qualification regression tests passed. No new physical hardware tests were performed.

## Final production verification

`./fpga build-prod --target raster-engine/runtime` completed successfully after reconciling an externally interrupted packing attempt under the shared scratch lock. The accepted production bitstream SHA-256 is `5667c4388e686fc3dc969631862b133cbba3bf3bc444a92ab1528f7360ac8a78`, built from commit `b70400e99c15fe349affe2145c8564d42e6c07db`. Modeled pixel and renderer clocks achieved 171.44 and 76.51 MHz, respectively; DRCK and UPDATE achieved 437.25 and 924.21 MHz. No new physical qualification is claimed. The target-local historical checklist was not overwritten. All 21 registered targets validate; the additional pending-observation regression passed with the 35-test qualification suite.
