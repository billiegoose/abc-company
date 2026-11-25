# Incremental ANANA FPGA workspace migration

Date: 2026-10-31

Status: Active. fpgatool, Anana Regular, and Raster Engine have accepted software
and representative build gates. Asgard is imported with a green software suite;
its hardware gate remains open because an unchanged original-source Fibonacci
lockstep failure reproduces before and after migration.

## Migration rule

Bring over **one project at a time**. For each project:

1. Run its existing tests and record meaningful baseline results in the original checkout.
2. Preserve original Git history, active working-tree changes, untracked source/tests, and relevant build provenance. Keep original repositories untouched during import.
3. Import the original commit history **without squashing**, then bring across active work in a clearly identified follow-up commit.
4. Fix only the paths, launchers, and integration points needed to make that project usable in `abc-company`. Keep pins and hardware behavior stable.
5. Re-run its full software tests and representative builds **from the monorepo**. Add tests for new integration points. Record failures and stop before importing anything else.
6. Accept the checkpoint only when results are green, sources/histories are verified, and remaining physical or expensive qualification checks are explicitly recorded.

Shared-library extraction and compiler unification are later, separately gated changes. A reorganization must not silently change which toolchain produced a qualified design.

## Checkpoint 1: fpgatool

- Destination: `tools/fpgatool/`, including all tracked `examples/`, `tests/`, board support, programming services, and pinned toolchain recipes.
- Import: unsquashed Git subtree from `ec25f192a5c17a1f004a627468968611812c97a5`. The exact imported Git tree ID matched the source.
- Active work: five modified files and four new files covering file-bus, mini-filesystem, font loading, and tests were copied without modifying the sibling checkout; `.DS_Store` and generated/cached files were excluded.
- Workspace interface: root `./setup`, root `./fpga` launcher, and `./fpga test` for both the Python and Node suites. The original `fpgatool.sh` and `test.sh` remain available.
- Baseline source checkout: complete Python suite passed; 12 Node.js filesystem-visualizer tests passed.
- Monorepo, before workspace launcher changes: complete Python suite passed; 12 Node tests passed.
- Monorepo, via `./fpga test`: **244 Python tests passed and 12 Node tests passed**.
- Representative synthesis: `./fpga build examples/blink.py` passed and produced the Basys 3 bitstream.
- Representative simulation: `./fpga sim examples/vga_test_bars.py --no-open` passed, locked to 640×480 VGA, and captured one frame.
- Root launcher: `./fpga --help` also works when invoked from an unrelated directory.
- No FPGA was programmed; physical-board qualification is not implied by these tests.

See [the import manifest](../migrations/fpgatool.md) for source commits, retained history refs, and backup locations.

**Gate:** fpgatool's software import and example build are green. The original sibling fpgatool checkout remains intact. Only after the documentation and import manifest are committed should we proceed to another project.

## Subsequent checkpoints (one decision at a time)

The order is Anana Regular, Raster Engine, then Asgard. On 2026-11-11 the user
requested continuation of the migration and testing; proceed through these
imports sequentially, accepting each gate before starting the next. Prompt the
user when physical FPGA validation is needed; builds and software tests do not
authorize loading or programming hardware.

## Checkpoint 2: Anana Regular (accepted 2026-11-11)

- Imported unsquashed into `libs/red2-font` (now `libs/anana-regular`) from `6169b83`; the source commit is
  an ancestor and the initial subtree exactly matches its root tree.
- All source refs and a verified recovery bundle are retained. The source
  working tree remains clean.
- Source and imported full suites each passed **90 tests**. Representative
  exports of WOFF2, TTF, BRAM, and RFV2 passed; comparisons of all 12 output
  files preserve their contents, with only documented timestamps/path metadata.
- Root `./setup anana-regular` provisions the validated dependencies separately.
  fpgatool font-source discovery has three passing focused integration tests.
- Existing consumer ROMs, assets, bitstreams, compiler pins, and timing database
  selections were not changed. No FPGA was loaded/programmed.

See [the import manifest](../migrations/anana-regular.md) and its linked evidence.
This software/export gate permits starting Raster Engine's source baseline.

## Remaining checkpoints

### Checkpoint 3: Raster Engine (accepted, 2026-11-11)

- Configured original-source baseline passed: 126 Bun tests, 50 software tests,
  and 61 native invocations (including repeated imported base TestCases).
- Original history imported unsquashed at `551b8ce`, then all 33 active changed
  or new files preserved in `d0c2396`. Original source remains untouched and its
  185 existing build artifacts are backed up separately.
- Imported browser and software checks pass: 126 Bun and 52 Python tests, plus
  49 focused fpgatool CLI checks. Legacy RX01 and RY04 scene exports are each
  byte-identical to the original active source.
- The legacy column oracle is explicitly pinned; production fonts and hardware
  semantics are preserved. All 32 distinct imported native tests passed with
  zero skips. The baked-engine final route passes at 156.84 MHz against 148.5
  MHz, with a clean BRAM lane/cascade audit and a preserved bitstream.
- On 2026-11-12 the user confirmed the baked display matched the reference.
  Original flash was restored and verified byte-identically across all 4 MiB;
  reset to the existing configuration succeeded. The RFV2 scene design has
  native coverage but is not qualified by this baked-target display check.

The subsequent RFV2 compositor replacement is tracked separately in
[the demand-driven implementation plan](2026-11-12-demand-driven-raster-text.md).
The earlier prototype passed software and full-frame HDL checks. The user
has since narrowed the replacement to single-line RD02 text; its current gates
are tracked in that plan. This does not alter the accepted baked-engine baseline.

See [the import manifest](../migrations/raster-engine.md) and
[source preflight](../migrations/raster-engine-preflight.md).

### Checkpoint 4: Asgard (software accepted; hardware gate open, 2026-11-11)

- Original history imported unsquashed at `c2b6bc0`; a separately preserved
  preparation commit repairs test import roots and removes an obsolete test
  for an intentionally deleted placeholder task. Original checkout stays clean.
- Prepared source: **1,417 tests passed**. Imported suite: **1,419 passed**.
  Both wheels have 43 byte-identical payload files; installed CLI smoke tests
  pass. Compiler bootstrap also passes with an empty cache and no sibling repo.
- Exact former submodule backend recipes live in `toolchains/asgard`; enhanced
  compiler patches and all nine fingerprints retain their original identities.
  The processor/library source tree is unchanged.
- Real frontend emission produced **213 VHDL files**. Native checking passed
  15 scalar cases, five unsupported-operation cases, and four structural cases,
  then failed Fibonacci at commit 212/address 11 (closure-slot flag mismatch).
  This exact failure reproduces in the original sibling checkout and prepared
  source; it is not a migration regression. No processor fix was folded in.
- Historical mapped-core outputs are absent from the original checkout. Existing
  target artifacts were backed up, but do not substitute for mapped qualification.
  Stop hardware acceptance here; resolve the native failure as a separate change,
  rerun the full native gate, then qualify a mapped build before board validation.

See [the Asgard manifest](../migrations/asgard.md) for evidence and next steps.

After each project passes its own gate, extract shared hardware, board support, and asset recipes in small changes with all affected consumer tests run immediately. Introduce workspace target registration and broader compiler vendoring only when their first concrete consumers can validate them. Large routed/physical builds remain separate named gates with recorded evidence.
