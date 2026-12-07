# Blink elaboration derivation — task #54

## Interface

The root flake exposes `packages.<system>.fpgatool--blink--elaborate` for the
existing Basys 3 Blink recipe (`auto-pipelined`, pinned-default OpenXC7 timing)
and `fpgatool--blink--elaborate-explicit` as a fixed-only software comparison
control. The latter is not a second production recipe. Both consume the
prepared board PipelineC package, filtered Blink source, board part and pin
constraints, and explicit pinned tool paths. The adapter executes in private
scratch with an explicit environment, one compiler job, a fixed Python hash
seed, and no mutable compiler checkout. Automatic elaboration runs the actual
OpenXC7 characterization sweep at seed 1; fixed-only elaboration skips that
sweep. Final board implementation is a separate stage in either case.

The output is a stage-manifest v1 bundle: `rtl/` (the exact ordered VHDL
closure and relative mapping script), `rtl-files.json`, `top.json`,
`clocks.json`, `clocks.py`, `pins.xdc`, `reports/` and `input-receipt.json`.
The manifest enumerates every payload file by relative path, format, size
and SHA-256, without hashing itself. The receipt records the selected board,
part, effective options, compiler revision and ordered patch hashes, actual
tool store identities, OpenXC7 and nixpkgs pins, source/adapter inventories
and constraints hash. Source/adapter inventory digests are SHA-256 over a
canonical JSON file-hash map, not NAR hashes. The derivation intentionally
excludes the recipe's routing seed, bitstream name and qualification policy.
The reviewed stage adapter is reused; the legacy positional shell path is
unchanged. Diagnostic logs are retained with private scratch aliases replaced;
log timing and other diagnostic text are not claimed to be reproducible.

The next mapping stage consumes `rtl-files.json` in its recorded order,
`top.json`, clock/constraint data, and validates artifact digests. The native
Yosys script under `rtl/top/` uses relative paths. It is not the prior native
shell script or an invitation to run an undeclared implementation step.

## Qualification performed

- Six publication contract tests and six existing isolated OpenXC7 stage
  adapter regressions passed on the host.
- Offline `nix flake check --no-build --all-systems` passed for x86_64-linux
  and aarch64-linux. This is evaluation, not realization.
- The retained December 4 Blink attempt
  `fpgatool_blink_20261204_050937_88c82535f52047af870ac82767091684`
  was used as a comparison reference. Its manifest SHA-256 is
  `6e408b9fbd639adac511f9d46c2326f4e40d8462d26877c4c03c22afb94e3c1c`.
  The ordered inventory and all 12 RTL hashes were checked against the
  original attempt manifest before creating the compact reference fixture.
  Replaying publication and independent verification of that retained RTL
  passed, including the 100 MHz clock and completed characterization record.
  This verifies the comparison machinery, not a fresh generated result.

## Outstanding execution gate

The #53 storage admission rules prohibit cold realization on this host until
there is a verified tighter host allocation bound and a dedicated guest Nix
volume project quota. The existing Podman raw image has a 107,374,182,400-byte
logical capacity; host free space was approximately 47.8 GB during the resumed
run. The mandatory 20 GB reserve cannot accommodate the conservative cold
bound. The complete storage inventory was also unavailable because the UTM
data directory timed out. No capacity lease was asserted on incomplete
accounting. No second store, writable cache, quota change, cleanup, or board
operation was performed to bypass those gates.

After admission is possible, instantiate the following exact Linux outputs,
then realize their `.drv` paths using the shared-capacity Nix adapter from
#53. Transfer/instantiate the pinned input graph only under its own admitted
procedure. Use the same store for both invocations and compare their attempt
receipts (output paths, NAR hashes, closure and warm/cold decision):

```sh
nix eval --offline --raw .#packages.x86_64-linux.fpgatool--blink--elaborate.drvPath
nix eval --offline --raw .#packages.x86_64-linux.fpgatool--blink--elaborate-explicit.drvPath
nix eval --offline --raw .#checks.x86_64-linux.blink-elaboration.drvPath
```

`checks.x86_64-linux.blink-elaboration` depends on both actual bundles,
validates manifest/file hashes, compares the automatic output's exact ordered
RTL bytes against the retained supported-build reference, requires the
completed successful characterization history, imports and elaborates both
bundles with GHDL, and runs the existing native Blink counter-boundary test
through the pinned simulation environment. Any mismatch or skipped native
check fails the derivation. Repeat the identical admitted automatic build
and verify the warm cache path rather than inferring cache reuse from an
identical evaluated derivation path.

Until that qualification runs, successful new RTL generation, the new output's
behavioral/HDL comparison and actual store cache reuse remain **unverified**.
Do not treat the comparison replay or evaluation as implementation acceptance.
