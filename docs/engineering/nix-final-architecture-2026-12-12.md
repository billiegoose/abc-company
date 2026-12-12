# Final Nix architecture verification — 2026-12-12

Task #90 verifies the consolidated Nix architecture following the implementation migration and retirement of the legacy backend. This report records software evidence and remaining verification gaps; it does not establish new physical qualification.

## Architecture and ownership

The root `./fpga` launcher is the supported entry point. The Nix target registry owns canonical target identities, aliases, backend selection, stage graphs and qualification contracts. Target-local qualification YAML preserves historical physical observations. The registry contains 21 targets: 17 OpenXC7 implementations, three private Vivado implementations and one simulation target. The formerly separate monolithic kitchen-sink registration is represented by aliases of the composed implementation.

The implementation graph separates preparation, elaboration, mapping or component synthesis and composition, routing, acceptance and packing. Acceptance gates bitstream publication. Independently mapped components can be reused, but logical composition is not a claim of physical placement preservation. The corrected raster timing database is an explicit graph dependency. Private Vivado execution remains bounded by its verified installation identity and execution receipt. Independent incremental implementation research and the Asgard compiler workflow remain separate from the supported production path.

Ordinary Nix operations use the shared automatic build guard and interrupted-execution recovery. Explicit maintenance and private toolchain admissions retain their separate ownership requirements. Physical FPGA operations remain subject to APPLEPIE authority and operator authorization. Flash recovery inputs and irreplaceable research evidence are not ordinary reproducible caches.

See `tools/fpgatool/docs/nix-developer.md`, `tools/fpgatool/docs/nix-target-modules.md`, `tools/fpgatool/docs/build-attempts.md`, `tools/fpgatool/docs/storage-retention.md` and the generated target inventory for operational details.

## Passing verification

- All 22 exported Nix checks passed during task #90. Derivation reconciliation matched 19 earlier passing runs, including compiler compatibility, and freshly realized the remaining three: blink-elaboration, machine-generation and target-modules.
- The architecture check retained identical cold and warm derivation/output identities. Independent pack reproducibility passed.
- Fresh software qualification passed for 17 registered targets: blink, five flash examples, four VGA bars examples, composed kitchen sink, LED chaser, mouse demo, UART echo, both OpenXC7 Pypeline parity variants and UART text capture.
- UART text capture initially failed its host image-verification adapter because Pillow was missing. The HDL realization succeeded. After provision of pinned native dependencies, the complete software qualification passed.
- The consolidated host regression selection passed 202 tests, including seven isolated stage tests, target discovery, source-build contracts, storage, recovery, compression, manifests, qualification and private Vivado integration contracts.
- Native setup was verified offline using the pinned compiler and cached Python dependencies.
- Ad hoc automatic and explicit-register development builds passed.
- Raster runtime native font and scene suites each passed six tests. The production raster Nix realization, including acceptance and packing, passed cold.

## Retained evidence and compression

The verified Nix exporter retains sufficient stage evidence for independent identity and acceptance replay. Host-side APFS compression remains supported for retained netlists; compression occurs after successful verification and before publication. The compression tests cover nested reservation exclusion, verified replacement, and failure preservation. Actual Blink mapped allocation decreased from 10,231,808 to 987,136 bytes, and routed allocation from 262,144 to 24,576 bytes. The bitstream SHA-256 remained `f3b0bd1133595ee1883c925487a25003e424cac3505ab6c59d99c1b9911f6de5`. Flash write exports also demonstrated substantial allocation reductions.

This compression does not eliminate the transient allocation required for the initial uncompressed export. The raster graph's measured stage outputs total approximately 2.57 GB, including approximately 2.28 GB for mapping alone. The conservative raster export bound remains 4 GiB. Do not reduce the admission bound merely to force a successful qualification.

## Outstanding verification

- Production raster: cold Nix realization passed, but the host export was stopped by the storage guard. The successful pack derivation is `/nix/store/9i290vpfj8bvj9w786lhxrcx506n90sd-fpga-raster-runtime-bitstream.drv`, output `/nix/store/hwbgkypvlv76afa58jx499d61qxzlzbk-fpga-raster-runtime-bitstream`. Exact HDL qualification requires a separately admitted capacity lease. Neither a fresh complete software qualification nor fresh physical qualification is claimed.
- Private Vivado: the three registered targets have not been freshly qualified in this task. Existing receipts predate execution/recovery changes and require explicit re-enrollment and verification under a valid capacity admission. Historical observations are not substitutes for this step.
- Full regression launcher: the earlier 652-test run reported nine failures and 98 errors. Investigation identified missing exact pinned nixpkgs input in the guest, native dependency omissions and shell-environment problems. Native dependencies and fixture Bash discovery have been repaired, and the 202-test host subset passed. The complete guest regression suite has not subsequently passed; its environment provisioning remains unresolved.
- Retained project suites: the font setup was attempted offline but lacked cached `brotli==1.2.0`. The full font, raster-engine and Asgard project suites and a fresh entrant BRAM probe build have not been completed in this task.
- Storage maintenance preserved the 20 GB host/external reserve. Routine reclamation held unreleased worktrees and declined an ambiguous Nix store path; it did not recover sufficient additional host capacity. Do not bypass these checks or delete unknown inputs.

No physical hardware operations were performed during this task. Existing target-local historical qualification records were preserved. The completed software evidence supports the architecture and the listed targets, but the remaining gaps preclude declaring the complete final qualification matrix green.
