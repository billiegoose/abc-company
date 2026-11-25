# Investigation of imported fpgatool demo build failures

Date: 2026-11-01

The observed failures are pre-existing source/compiler compatibility problems
and timing limitations, rather than damage caused by the repository move.
The import preserved both the committed QSPI regression and the sibling
checkout's uncommitted file-reader regression.

The prior agent's [hardware checklist](fpgatool-basys3-hardware-validation.md)
has been recovered into this repository. Its physical observations remain
attributed to that agent; this investigation and the subsequent fixes performed
software operations only.

## Evidence and scope

- Compared 139 files under `examples/`, `toolchain/`, `boards/`, `tests/`, and
  `assets/` with `../fpgatool`, excluding Python caches and `.DS_Store`. The only
  difference was `tests/test_fpgatool.py`, which contains the migration's CLI
  integration tests. All compared design, board, asset, and toolchain files match.
- Both compiler caches are clean at PipelineC
  `b5a81c92f22ae613ffb1bfcad30db7410922f2c7`. The compiler pin was not advanced.
- Both checkouts retain matching QSPI, font-reader, and filesystem-demo failure
  logs under their `build/basys3/` directories.
- Independently reproduced the QSPI reader's missing-reset error and the font
  probe's call-field parser error using fresh elaboration output directories
  in the imported pinned Podman/Nix simulation environment.
- Initially tested small workarounds in disposable copies of the examples. Both QSPI
  demos and the font-reader probe then completed `PY_TO_LOGIC.PARSE_FILE`,
  including logic trimming. This establishes removal of the compiler blockers,
  not a complete synthesis, route, bitstream, or hardware qualification. The
  subsequent source fixes and complete build results are recorded below.

Local scripts, staged examples, and baseline/fixed logs are retained under
`tools/fpgatool/build/migration-investigation/` (ignored generated output).
The initial investigation did not change production designs. The subsequent
source fixes are described below. No compiler pin, original sibling file, or
existing qualified artifact was changed. No FPGA was loaded or programmed.

## Causes and verified workarounds

| Examples | Cause | Evidence / next action |
| --- | --- | --- |
| `flash_qspi_read.py`, `flash_qspi_write.py` | A new optional `reset` argument is omitted by old callers; the pinned hardware elaborator does not supply its Python default. Logic trimming crashes with `KeyError: ...____reset`. | Pass an explicit `uint1_t(0)` as the fifth argument. Both complete builds now pass. |
| `font_v2_file_reader_probe.py`, `vga_uart_1920_1080_font_v2_demo.py` | The imported active work introduced `return reader(...).file` in `hardware/mini_filesystem.py`. The pinned elaborator cannot parse an attribute reference whose base is a call. | Assign `result = reader(...)` before `return result.file`. Both consumers now pass final routed timing. |
| `mini_filesystem_demo.py` | Its unpipelined console misses the 100 MHz throughput goal: 98.11 MHz, about 1.9% short. | Register the record checks before committing a handle. The fixed console completes its build and routes at 116.47 MHz. |
| `mini_filesystem_spi_probe.py`, `mini_filesystem_spi_engine_probe.py` | Earlier attempts reported intermediate 1 GHz timing failures. Later `--comb` builds succeeded. | The prior agent's recorded commands and retained clean-baseline logs confirm bitstream generation with `--comb`. Do not treat those successes as evidence that default-mode builds pass. |

### QSPI history and compiler behavior

Commit `0a8ec837af93623c5219441915d8ee96a77b8b79` added
`reset: uint1_t = 0` to `hardware/QSPI.py:flash_byte_io`. Existing top-level
read/write demos still pass only four arguments. The pinned compiler's
`PY_TO_LOGIC.py:_elab_call` wires supplied positional and keyword arguments,
without binding omitted defaults; `C_TO_LOGIC.py` subsequently assumes every
input has a driver and fails when looking up `reset`.

The previous agent bisected this boundary and recorded successful bitstream
builds for both demos at parent `646408d`, followed by the reset-wire failure
at `0a8ec83`. This investigation checked the introducing diff and independently
verified the explicit-reset workaround; it did not rerun that historical bisect.

### Font source regression versus remaining timing work

The call-field expression was uncommitted in the sibling checkout, then
preserved in this repository by import snapshot `99639f4`. It is absent from
clean original commit `ec25f19`. Git bisect of committed history alone therefore
cannot find the parser regression.

Removing the syntax blocker does not imply that the font designs meet timing:

- The prior clean `ec25f19` probe's retained final route log reports
  **159.74 MHz against 170.01 MHz**. Its earlier placement report passed at
  208.07 MHz; the final routed failure is the relevant result.
- The prior clean VGA/font build passed its initial sweep at **150.22 MHz
  against 148.5 MHz**, but final implementation was stopped before completion.
  A full routed build remains unverified.

Those clean-baseline artifacts are retained in the prior agent's isolated
worktree at `/private/tmp/fpgatool-bisect-20261101/`. They were inspected without
modifying that worktree.

## Applied source fixes

At the user's request, the verified compiler workarounds are now applied to the
real examples and shared reader, rather than remaining only in diagnostic copies:

- Both QSPI demos pass an explicit zero for the inactive reset input.
- The shared filename-reader adapter assigns the bank result before selecting
  its `file` field.
- The UART filesystem console registers record validity, name matching, and
  address-range checks in a separate commit state. This breaks the former wide
  comparison-to-handle-enable path while retaining its 100 MHz clock target.
- A compiler regression test elaborates both QSPI demos and the real filename
  probe. Console simulation coverage now includes torn replacements, forbidden
  metadata/blob ranges, overflow, and deletion.

The standalone file-reader probe's new final route passes **191.98 MHz against
170.01 MHz**, using the ordinary pinned timing database. The prior clean-commit
timing miss does not describe the imported active reader after its parser fix.
The full VGA/font design continues to use its existing isolated corrected-timing
recipe; that database is not selected globally.

The complete root `./fpga test` run passed **245 Python tests and 12 Node
tests**. Its transcript is retained at
`tools/fpgatool/build/migration-investigation/fix-tests.log`.

Completed bitstream builds:

| Command | Final routed application clock |
| --- | --- |
| `./fpga build examples/flash_qspi_read.py` | 139.20 MHz, passes 100 MHz |
| `./fpga build examples/flash_qspi_write.py` | 149.57 MHz, passes 100 MHz |
| `./fpga build examples/mini_filesystem_demo.py` | 116.47 MHz, passes 100 MHz |
| `./fpga build examples/font_v2_file_reader_probe.py --comb` | 191.98 MHz, passes 170.01 MHz |
| `bash toolchain/build-font-demo-with-corrected-timing.sh` inside `./fpga shell` | 155.01 MHz, passes 148.5 MHz |

The full font design uses its existing isolated corrected database and seed 2.
Its preliminary route reported only 124.44 MHz, whereas the final
pin-constrained implementation passes at 155.01 MHz. Only the latter qualifies
the bitstream. No initializer retiming or clock reduction is part of the fix.

The font recipe's complete transcript is retained as
`tools/fpgatool/build/migration-investigation/font-v2-corrected-build.log`.
The complete build manifest, including source, bitstream, and final-report
SHA-256 hashes and per-clock results, is retained as
`tools/fpgatool/build/migration-investigation/fix-build-results.json`.

## Follow-up gates

- [x] Recover the prior hardware checklist into the repository.
- [x] Compare migrated design and toolchain inputs with the original checkout.
- [x] Reproduce both classes of compiler failure independently.
- [x] Verify explicit-reset and temporary-result workarounds through elaboration.
- [x] Apply the compiler fixes to the real sources and add regression coverage.
- [x] Run the complete software suites.
- [x] Finish all affected bitstream builds.
- [x] Resolve the filesystem console timing miss without
  silently lowering requirements or changing compiler/database profiles.
- [x] Verify the fixed font probe's final routed timing at its existing target.
- [x] Complete the VGA/font final route and validate final timing.

Physical qualification remains a separate user-authorized activity. Existing
physical checklist entries have not been upgraded by these software checks.
