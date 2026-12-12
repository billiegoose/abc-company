# Nix direct sources and experimental recipes — December 11, 2026

Task #84, implementation commits `c13ecce` and `0e85a8d`, based on local main
`176e9e7` (#83). The clean task branch originally started at `64a0839` and was
fast-forwarded to the completed dependency before implementation. No compiler
pins, timing databases, production hardware sources or physical equipment changed.

Registered sources now resolve through the same canonical Nix recipes as named
commands. Backend-specific Blink/parity spellings select the existing explicit
recipe, while unsupported board/backend/source/synthesis combinations fail.
The raw compiler function in `fpgatool.py` is gone. The composed kitchen-sink
aliases are unchanged; the retired monolithic source is rejected.

Unregistered sources use explicit typed development modules through
`fpgaDevelopment` and the existing common OpenXC7 stages, immutable source
selector, bounded offline Linux executor and verified host NAR export.
The [development guide](../../tools/fpgatool/docs/nix-development-recipes.md)
contains commands and a minimal module; the
[T11 inventory](../../tools/fpgatool/docs/nix-t11-command-inventory.md) records
remaining experimental script callers and the exact capabilities to preserve.

## Completed software builds

Both unregistered fixture commands completed elaborate → map → route → accept
→ pack, using Basys 3 constraints, seed 2 and the pinned-default timing model.
The exports below passed native NAR size/hash verification. Artifact paths are
relative to this task worktree; Nix identities are exact `/nix/store` paths.

### automatic

- Source snapshot: `/nix/store/i3jbic7z2041cl57ngiksbrgyhadvvy8-source`.
- Developer record: `tools/fpgatool/build/nix-developer/6500bf68d25c461e9840aa45db17c814/developer.json`.
- Derivation: `/nix/store/2rk8a81kqipigd7g92ra1kr9jv6rv656-fpga-development-automatic-bitstream.drv`.
- Output: `/nix/store/2mi3z1grvldpjnqr6j1vn3j8dmgraj7w-fpga-development-automatic-bitstream`.
- Export NAR: `sha256-RogOb88hjiyWgYrpqatigj4J9iPCgzjsCzws4EaqkE4=`, 8095560 bytes.
- Bitstream SHA-256: `b49e92eb348d8e8f09f2213f0c90d1d97043e1f2adc64fb0e74af13d05d5d890`.
- Configuration SHA-256: `f4836a2f8d457a9abafec5fa77188652ec3a74d86900b31f0ee5b0feca1119ba`.
- Acceptance: `passed`, seed 2, zero modeled hold violations.

### registers

- Source snapshot: `/nix/store/gr55h76cyjq7aqi8v6wm1fzkpxqr1kzn-source`.
- Developer record: `tools/fpgatool/build/nix-developer/63bb8391d060426c88fbb2eddd8193d6/developer.json`.
- Derivation: `/nix/store/qxgy35v0v0kxwacw6ricjarjmd4khxpz-fpga-development-registers-bitstream.drv`.
- Output: `/nix/store/cky2dkk3ljnc0wa33ya3hvpc94vxm995-fpga-development-registers-bitstream`.
- Export NAR: `sha256-dQLThdrtmjeM9BcO2KrqHap2g4vVy7KcRFE1uH5qLfk=`, 7824176 bytes.
- Bitstream SHA-256: `dbfe6db9653b5475ef790302293f064bd715765b232f7bd4c43e19f9e13876b7`.
- Configuration SHA-256: `a637ca58ae829ec78ef49057813f686979e1a7350a474731d6d21dafa575a56c`.
- Acceptance: `passed`, seed 2, zero modeled hold violations.

The automatic fixture deliberately exercises timing-driven insertion: the
zero-cut measurement was 70.01 MHz against 100 MHz; two cuts measured
151.19 MHz, then trimming selected one cut at 103.51 MHz. Final pin-constrained
routing passed at 115.247 MHz. The explicit-register fixture used fixed
elaboration without automatic characterization and passed at 373.692 MHz.
These are OpenXC7 modeled timing results, not vendor signoff or physical observations.

An initial explicit-register fixture failed because it did not drive every
declared LED output. All outputs were fixed and the successful run above
replaced it. A simpler automatic fixture passed with zero added cuts; the
final fixture was strengthened to demonstrate real timing-driven insertion.
Original ordinary attempt diagnostics remain available; none is physical evidence.

## Clean direct-source release and interactive interface

`./fpga build-prod tools/fpgatool/examples/blink.py` succeeded at clean commit
`c13ecce`. Its manifest is
`tools/fpgatool/build/basys3/examples_blink_20261212_011406_de17211b10b443acbd1f3c97318f4a0c/build-manifest.json`.
It records `engine = nix`, canonical recipe `examples/blink`, and bitstream
SHA-256 `f3b0bd1133595ee1883c925487a25003e424cac3505ab6c59d99c1b9911f6de5`.
A fresh `nix_targets.graph(workspace, "examples/blink")` exactly matched all
recorded derivation and output identities, including after the unrelated
automatic fixture source change.

`./fpga build .#checks.x86_64-linux.target-modules` passed from a tracked
working-tree snapshot containing the edited T11 inventory. It ran nine source
closure tests and eleven target-module tests, validating all 21 live registrations.
Developer record `3fa3cb90fc344fc78c386bc40424f015` records derivation
`/nix/store/43vbw5qmmi7d57nqldn4j9pbraa62qj8-fpga-target-modules-check.drv` and
output `/nix/store/29i5p8xl703638s1v77vk1inpx13qbcq-fpga-target-modules-check`.

The explicit-register experiment was repeated with `--comb` after the tracked
inventory edit. Developer record `fb5bae3ed180459b9fc9490de719a6f3` reports
`cache = warm`, zero missing inputs and the identical derivation, output and
export NAR hash. This exercises tracked working-tree edits without invalidating
stages whose actual implementation inputs are unchanged.

## Regression and storage

- Host regression: 142 tests passed, zero skips, using `.venv/bin/python -m unittest`
  with `test_cli test_nix_developer test_source_build test_nix_targets`
  `test_build_manifest test_vivado_backend test_raster_build_target`
  `test_netlist_compression test_fpgatool`.
- Pinned runner: `./test.sh test_cli test_nix_developer test_python_source_closure`
  passed 29 tests, zero skips. Registry-dependent tests ran on the designated
  host: the test container lacks the root flake's exact pinned nixpkgs library
  source, so an initial combined container invocation reported a setup error.
  No pins were changed or tests skipped to hide that environmental distinction.
- Source resolution covers every registered board entry, both explicit backends,
  conflicting boards/modes, retired monolithic rejection and build-before-load.
  Nix evaluation verifies that changing a seed preserves elaboration/mapping
  derivations and changes routing/packing derivations.
- The documented static closure command for `mini_filesystem_demo.py` completed.
- Final CLI help/validation recheck: eight tests passed after clarifying that
  the retained `--engine legacy` spelling executes Nix. Python AST parsing,
  shell syntax and `git diff --check` passed.

Before implementation, the supported reclamation preflight ran under an
exclusive maintenance lease. It found no eligible outputs to delete and held
an incomplete main-checkout `nix-attempts/fixture-dcb705199d714a829fdcf0096096dda9`
receipt, along with unreleased/dirty worktrees. Actual host availability was
40,851,996,672 bytes before and 40,851,693,568 bytes after preflight: zero
reclaimed bytes; the small decrease is metadata/other host allocation.
A separate supported guest-maintenance attempt rejected the relocated Podman
backing with `backing is not on the measured host volume`. No protected or
unknown material was removed. Maintenance records are under
`~/.yardmaster/resources/abc-company/developer-reconciliation/` and `reclamation/`.
Normal builds used the existing shared lock, continuous free-space checks,
20 GB reserve/shutdown margin, bounded containers and hard guest Nix quota.
The existing clean pinned compiler checkout was reused read-only for test
bootstrap; the task has its own virtual environment and simulation runtime.

All fixture outputs are ordinary software-development artifacts. The clean
Blink attempt is not a fresh physical qualification. `run` retains the existing
APPLEPIE-protected volatile loader, but no load, flash write, UART stimulus,
camera operation or human hardware acceptance was performed.

Closeout availability: 40443207680 host bytes and 32034885632 external backing bytes; both exceed the 20,000,000,000-byte reserve.
