# Subsystem registry and legacy audit — #118

Baseline: merged local main `23cf546cf8b869e12767d7f8e37828ed2a0a3b4b`, including
accepted #132 ABI v2. The old `anana_i/error_codes.tsv` rows were imported without
changing any existing code, status, subsystem, symbol or meaning. The TSV is now
a generated compatibility view of `anana_i/subsystems.json`, alongside hardware
constants and host tables. No production raster or fixed-name MFS1 source changed.

| Logical component | ID / top-level path | Display allocation |
| --- | --- | --- |
| QSPI (private) | 01 / [1] | 0101 QE disabled; 0102 startup failure |
| Filesystem | 02 / [2] | 0201 invalid header; 0202 missing file; 0203 read bounds; 0204 read failed |
| JTAG (optional) | 03 / [3] | 0301–03FF reserved, no producer |
| Fabric router | 04 / [4] | 0401 MALFORMED_FRAME, 0402 STALE_ENDPOINT, 0403 UNKNOWN_ROUTE, 0404 CHANNEL_STALL, 0405 DEADLINE |
| Authority broker | 05 / [5] | 0501 POLICY_OVERFLOW, 0502 IDENTITY_EXHAUSTED, 0503 INVALID_TRUSTED_UPDATE, 0504 CATALOG_IMMUTABILITY |
| Trusted lifecycle | 06 / [6] | none; 06–0F unallocated for diagnostics |

ID 00 is not an address; 0000 means no fault. Each allocated diagnostic high byte
has one subsystem owner; local fault number zero is unavailable. Namespace size
is independent of physical fan-out. Sparse fixtures omit optional services and
route child component 255 through [4], without allocating a 256-port fabric.
The broker is at [5] from #132; the discarded #117 proposal is not used.

## Audited legacy producers

| Preserved code/range | Sources and decoding context |
| --- | --- |
| 1000; 1000–1FFF; 7000; 8000 | `projects/raster-engine/fpga/rounded_faults.py`: loader failure, renderer fault kind plus row, pixel deadline and FIFO failure. |
| 1001–1006 | `projects/raster-engine/experiments/amber-components/flash_curve_capture.py`: asset/curve/descriptor/codepoint/palette/entrant diagnostics. |
| 1007; 1008 | `projects/raster-engine/experiments/amber-components/stage_lease_probe.py` and `stage_switch_probe.py`. |
| 1000–5FFF; 6000–6FFF | `projects/raster-engine/firmware/fpga/demand_row_handoff.py`: renderer kind with row and row-packet diagnostics. |
| 2000–9FFF; 7A00–7A1F | `projects/raster-engine/fpga/demand_entrant_boot.py`: entrant structure/load/valid/address/data/write/asset failures with index/count or detail flags. |
| B000–B3FF; C000–C3FF; D000–D3FF; E000–E6FF; 600D | `projects/raster-engine/experiments/entrant-bram-probe/probe.py`, `probe_split.py`, `probe_bytes.py`: data/polarity/count, valid, address, observed byte details; 600D means success. |

The audit precedes 04/05 allocation. The conservative existing ranges are retained
whole; the exact rows and contextual overlaps remain in JSON, TSV and host output.
A host decoder must select the producing design's context: these legacy values
are not new subsystem-owned ANANA faults. In particular 600D is not an error.
The validator forbids allocation of an entire subsystem high byte if any audited
legacy code occupies it. It rejects active/reserved/legacy intersections while
allowing documented legacy-to-legacy overlap.

## Reproducible software gates

- `python3 projects/anana-i/scripts/generate_error_codes.py --check`
- `python3 projects/anana-i/scripts/check_registry.py` (60-second subprocess deadline, nonzero on failures, skips or incomplete discovery)
- `python3 projects/anana-i/abi/v2/check.py` (predecessor conformance and accepted Lean source mapping)
- `./test anana-i` (registry, ABI and pinned core simulations)
- `(cd platform/fpgatool && ./test.sh -v test_anana_core test_file_reader test_mini_filesystem test_fault_reporter)`
- `bash projects/anana-i/authority/check.sh` (accepted authority proofs and audit pins)

The independent `tests/subsystem_vectors.json` pins exact IDs, eight-byte addresses,
old/new fault values and sparse routes. Negative tests exercise stale/missing views,
CLI failure exits, duplicate IDs/codes/symbols, zero sentinel, invalid ranges and
owners, reserved/legacy collisions and ABI disagreement. Generated Python modules
use literal constants; hardware does not load JSON at runtime.

This task allocates constants and software validation only. It does not qualify a
new bitstream or access equipment. Existing physical evidence continues to identify
its historical exact artifacts. New fault producers, routing RTL and final machine
qualification belong to downstream tasks.

## Validation result — 2026-12-18

All listed software gates passed on the dedicated #118 worktree. The offline
registry gate ran 13 tests; the predecessor ABI gate ran 21. `./test anana-i`
passed setup, registry, ABI and both native core tests. The focused pinned
core/file-reader/MFS1/fault-reporter run passed 41 tests. The authority gate
checked 118 public theorems, 48 exact paper references, 113 executable trace
assertions and five audit tests. The static ANANA source closure and 21-target
Git-backed Nix registry checks passed; `git diff --check` was clean.

The golden vectors also retain SHA-256 of the exact predecessor TSV bytes.
Filtering only the nine new Fabric/Broker rows from the generated view reproduces
that digest, checking every prior code, status, meaning and contextual overlap.
The compiler checkout was reused only after verifying its clean pinned revision;
no compiler pins, production source, bitstreams or physical evidence changed.
No board, flash, UART or camera operations were performed.
