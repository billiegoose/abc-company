# Blink: single design source closure

OpenXC7 and Vivado Blink now share one exact Python design declaration in `nix/targets/fpgatool/blink-design.nix`. The conventional Nix Blink package selects the evaluated recipe's inputs and adds the board TOML and its declared pin constraints. The compatibility `lib.sources.blink` and `lib.sources.manifests.blink` interfaces derive from the same design declaration. Raster and compiler-test manifests remain unchanged.

## Updating dependencies

From the repository root, inspect the generated declaration:

```sh
python3 -B tools/fpgatool/python_source_closure.py \
  tools/fpgatool/examples blink.py \
  --external pypeline --external fractions --nix-design
```

Review the output before replacing the checked-in declaration. The target-modules check independently discovers Blink imports from the checkout and checks the exact evaluated design inputs for both backends. The scanner never executes design code, and Nix evaluation does not run the scanner or require import-from-derivation.

This is a bounded prototype for ordinary static imports under one explicit import root. It follows absolute and relative imports, package initializers, namespace packages with selected descendants, and cycles. It rejects unknown modules outside the explicit external allowlist, symlink import paths, unsupported local package star imports, bare namespaces without selected descendants and recognizable dynamic import calls. It is not a general runtime dependency resolver: computed/aliased imports, custom import hooks, alternate search roots and file accesses require separate review. Non-Python assets must be explicitly declared; the current Blink generator and exact-closure check cover Python files only. Do not apply this prototype mechanically to other targets. The existing broader legacy/private-build provenance scope is unchanged.

## Evidence

The initial experiment removed the empty hardware initializer and verified identical RTL. Consolidating the two declarations without changing that experimental source inventory preserved the exact auto-pipelined elaboration derivation `gghp98bs1j82vzz38dv6aji8phd8jf0y-fpga-elaborate-auto-pipelined.drv`.

Static discovery subsequently selected eight Python files, including the restored empty hardware initializer, instead of the experimental sixteen (or seventeen in the original main baseline). Board TOML and XDC add two more files. Including the initializer is intentional: future initializer contents can affect imports and must invalidate the graph.

Real capacity-admitted x86_64-linux builds:

| Check | Result | Execution attempt |
| --- | --- | --- |
| Blink elaboration | Both modes, 12 exact reference RTL artifacts each; GHDL and two native tests passed | `2d0105024a9e40819c23b632d1a2dd41` |
| Blink bitstream | Mapped, routed, accepted and packed | `54a0a6a494d54146be887eec9f9257e4` |
| Blink implementation | 14 regression tests passed | `5487110cd42d425abc09c72a5d4687cd` |
| Target modules | Seven scanner and seven registry tests passed; all 27 target projections checked | `b07756341d074788947680b373b8e354` |

The new production elaboration derivation is `ycd57hwqah79slriwrdlgvmdhd2r4k7l-fpga-elaborate-auto-pipelined.drv`. The new bitstream output is `/nix/store/pyj5axmnw1a1rx8c31vsvf5w79y991g1-fpga-blink-bitstream`.

Its 2,192,113-byte `blink.bit` has SHA-256 `f3b0bd1133595ee1883c925487a25003e424cac3505ab6c59d99c1b9911f6de5`, identical to the full deterministic bitstream documented for #77. Acceptance reports 261.848663 MHz against 100 MHz required, zero modeled hold violations, 11 mapped LUTs and 27 flip-flops. These are pinned OpenXC7 modeled results, not vendor timing signoff.

Host-side read-only derivation evaluation with temporary, subsequently restored source edits showed that changing the unrelated `fpgatool_board/basys3/buttons.py` preserved all five stage derivation identities. Changing either `hardware/blink.py` or `hardware/__init__.py` invalidated all five. Restoring the original bytes restored the entire graph.

No physical board access or new Vivado implementation was performed. Routine reclamation conservatively held an existing malformed/missing attempt record (`fixture-dcb705199d714a829fdcf0096096dda9/attempt.json`); the builds succeeded without changing storage policy or deleting that record. One initial target-modules evaluation failed on a historical equality assertion; the corrected check was subsequently realized successfully.

The source-identity suite passed for Blink, raster and compilerTests after correcting its flake reference to explicitly use Git filtering. The initial raw-directory evaluation timed out and was terminated; no storage safeguards were disabled.
