# Task 88 — Nix-only qualification and recipe cleanup

The task branch was fast-forwarded to the completed task 87 baseline (72af771) before implementation. Routine storage reclamation ran under the shared maintenance lease before edits; no eligible ordinary artifacts were found. Approximately 33 GB remained free on internal storage, above the 20 GB reserve.

## Contract

- Live targets and their identities come only from evaluated typed Nix projections. The host validator remains data-only; file-byte recipe identity fallback and trusted host preparation dispatch are removed.
- New board software qualification requires a successful Nix manifest and maintained implementation replay, including private Vivado. Physical qualification and observation require the current Nix checklist and its matching published manifest, recipe/options, implementation evidence and exact artifact. Completed checklists can still be used without reclaimed bulk intermediates.
- Removed retired UART-font and fault-reporter qualification adapters and obsolete font-specific mapping dispatch. Independent component, font mapping, timing, flash and UART tests remain. The reviewed direct raster experiment helper remains because it has a live consumer.
- Historical records, protected artifacts and retention policy are unchanged. No historical record is promoted into current Nix evidence.
- APPLEPIE production behavior, physical permissions, destructive flash scope, hardware designs and toolchain pins are unchanged. Its test fixture now evaluates the board projection before mocking subprocess creation.

## Verification

- 271 host regression tests passed using the existing Python 3.12 environment and cached Pillow package. Coverage includes qualification, recipe validation, Nix target and private Vivado replay, artifact identity, capture verification, source builds, timing acceptance, storage retention, flash safety, APPLEPIE and CLI contracts.
- Git-backed registry validation passed for 21 targets (20 board, one simulation).
- No actual FPGA access, flash writes, implementation builds or fresh physical qualification were performed. The changed shared source fingerprints require fresh current-source qualification when applicable; historical observations retain their original scope.
