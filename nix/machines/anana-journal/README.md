# ANANA-I private journal characterization (#139)

**Private engine behavior and mapped structural gates passed. Not routed or
physically qualified.** This is the transport-independent #142/#139 cut. No
public ABI/authority implementation, production Raster, minimum ANANA,
resident USER2 transport or physical flash programming path changed.
The deprecated v2 public filesystem composition remains unqualified at the
new source identity (see downstream blocker below).

## Actual full-capacity boundaries

Basys 3 `xc7a35tcpg236-1`, explicit-register pinned OpenXC7, 100 MHz, one
system clock, no new pads or CDC. Every cut has virtual I/O. The storage
baseline replicates the original literal RAM interfaces; compact storage,
control and staged hash exercise the same production factories as the
complete engine. The old hash combinational kernel and record predicates
provide diagnostic cones, not sequential equivalents of the actual engine.
These cuts overlap; **do not sum their resource totals**.

| Cut | Interface | Scope |
| --- | --- | --- |
| engine | Existing full private query / 512-bit flash and row boundary | 1020 slots, all mount/query/hash/reset/cancel behavior |
| storage (baseline), storage-compact (new) | Independent raw/flag writes, one tagged synchronous read | 1024×512 → 1024×482, two 1024×1 flag RAMs |
| record | All record/outer/name/validation inputs live | Actual mount validation, name selection and overlap predicates |
| hash (baseline) | Dynamic round, G index, state, message, chaining and fold | Original combinational kernel |
| hash-staged | Start/reset, 512-bit block, 256-bit chaining, count/final, result | Actual one-block sequential compressor |
| control | Original private engine inputs plus compressor result, outputs plus compressor command | Actual mount/query scheduling, compact index and ownership; excludes compressor |

The original engine map was reproduced from merged `6f789260` with a tracked
recipe and warm guarded Nix export exactly matching the #127 historical
artifact `f70e795eb5ad9cb294f4140757a3809edcf3e3102dd8ef306dbc968da5d47c73`.
There are eight successful guarded maps and independently audited analyzer
reports. [map-evidence.json](map-evidence.json) binds exact source snapshots,
recipe/closure and compiler/tool digests, NARs, stage manifests/logs,
capacity receipts, analyzer/output digests, named endpoints and memory ports.
The new engine netlist SHA-256 is
`16b285df87c0715ea8a58eb436736ccadcc7e9d2b9ba9b7727f06c9e2b659e94`.
Three failed early elaborations (global input slicing, reserved VHDL port name,
multiple hardware returns) were diagnosed and corrected; writer cleanup was
verified. No bypass or VM resize was used.

## Structural comparison

Raw mapped primitive counts; RAM64M charges four SLICEM LUTs per primitive
separately as in physical acceptance. No DSP/SRL/undriven bits in any cut.

| Cut | LUT primitives | FF | BRAM18 eq. | RAM64M | Depth (clocked / external) |
| --- | ---: | ---: | ---: | ---: | --- |
| engine before | 6490 | 5318 | 29 | 32 | 38 / 5 |
| engine after | 5505 | 3708 | 27 | 32 | 14 / 5 |
| storage before | 50 | 13 | 29 | 32 | 5 / 1 |
| storage after | 51 | 13 | 27 | 32 | 5 / 1 |
| record | 645 | 0 | 0 | 0 | — / 15 |
| hash before | 1930 | 0 | 0 | 0 | — / 33 |
| hash after | 1669 | 729 | 0 | 0 | 12 / 3 |
| control after | 3789 | 2722 | 27 | 32 | 14 / 5 |

| Engine structural ranking | Before (clocked / external) | After (clocked / external) |
| --- | --- | --- |
| Maximum cone cells | 3251 / 8 | 2240 / 9 |
| Maximum upstream fanout | 718 / 518 | 567 / 489 |
| Path pressure | 82.745896 / 21.366322 | 43.378839 / 25.884975 |
| Depth | 38 / 5 | 14 / 5 |

The whole-engine LUT reduction is 985 (15.2%); FF reduction 1610 (30.3%);
BRAM reduction two, with no capacity reduction. The critical structural
witness changes from a 20-CARRY4 G/fold/digest-to-status feedback path to a
six-CARRY4 controller phase feedback path. The staged hash retains a worst
seven-CARRY4 witness through the selected modular adder and rotate/XOR, with
registered selection and writeback. Clocked cone reduction and lower fanout
are measured; the external pressure increase (21.37 → 25.88) is a trade-off,
not a setup timing result. The hash comparison is not a FF/latency-equivalent
cut: the original kernel was combinational and the new one is sequential.
The full engine is the comparable before/after boundary. The control cut
includes the index; the production integrated map, not subtraction of cuts,
is the allocation basis.

### BRAM modes and lifetime audit

The original 29 RAMB18E1s used 512 of 522 physical bits (456 main, 56 parity).
The new 27 RAMB18E1s are all TDP, READ_FIRST, port A write width 18/read 0,
port B read width 18/write 0, DOA/DOB_REG=0. Together they store 482 of 486
physical bits (429 main, 53 parity, four constant-zero padding bits).
Exactly those 482 output bits feed cells. All 27 share one ten-bit logical
write address, one ten-bit logical read address, clock and write-enable pair;
B writes tied off. The actual control and complete-engine maps independently
confirm the same structure. The two classification stores are each 16 RAM64M,
128 memory LUTs total, with distinct direct/hidden semantics and no reset of
bulk RAM. The compact count fences all old rows after reset; publication waits
for both protection passes. No blob-wide storage or duplicate index exists.

Only 30 invariant validated bits per record are reconstructed. `make_index`
receives raw 512-bit writes only from the strict CHECK state, and reconstitutes
exact 64-byte rows including unchanged CRC and statuses. No raw input is
normalized before validation. A single scratch block replaces the old separate
mount record/registered raw write, alias compare and hash message owners.
Mount's delayed write consumes the unchanged scratch at NEXT_INDEX; the
subsequent flash response is later. The latest register is the same owner as
the offered row (no update while ROW stalls); CURRENT uses that selection
before beginning the digest scan. The outer row is only used for classification
extent/digest; the flags remain separate. The shifted CRC byte stream, one
block of message data, 512-bit hash working vector and 256-bit chaining/return
registers are bounded; there is no full-blob RAM or per-alias replica.

## Allocation and deadlines

Use a provisional explicit local cap and preserve the following unallocated
physical reserve (see #135 and #134). Counts below charge memory LUTs.

| Resource | Basys 3 gate | Journal cap | Before → after | Other blocks + integration cap | Unallocated reserve |
| --- | ---: | ---: | ---: | ---: | ---: |
| Total LUT | 20800 | 7000 | 6618 → 5633 | 9640 | 4160 |
| SLICEM LUT subset | 6400 | 256 | 128 → 128 | 4864 | 1280 |
| FF | 41600 | 6000 | 5318 → 3708 | 27280 | 8320 |
| BRAM18 equivalent | 100 | 30 | 29 → 27 | 50 | 20 |
| DSP | 90 | 0 | 0 → 0 | 72 | 18 |

No extra pads/clocks/clock generators; one BUFG in actual clocked engine.
The cap is a planning envelope, not a whole-machine fit guarantee. The
historical #127 endpoint total (44 BRAM18) already includes the journal;
never add the overlapping 44 and 27. #140 must account for the actual RPC
result buffer and #127 must budget/route the full composition. The goal is
100 MHz system with 10–20% block margin where independently routable. No STA
claim from the 14-level score. All full-width private cuts exceed physical
pin count; a standalone route would replace the real interface with test
logic rather than qualify the intended composition. No separate route is
meaningful here. The first genuine integrated boundary is #140's private
engine plus RPC adapter and #127's actual 100 MHz/optional USER2 clocks,
clock constraints/CDC/reset, pad audit, setup and zero modeled hold checks.

The immutable lane remains 1–64 bytes with at most 1720 clocks **first offer
through return**, one outstanding block, no unsolicited/same-edge response.
There are no added lane clocks. Mount is unchanged: 1024 reads, 1020 slots,
`N*(P+N-D) <= 1020²`, at most 2,875,160 clocks. Metadata two clocks per index
row plus 100 rows with at most 64 clocks stall and a terminal, under 12,000
clocks and well below 4M. Hash consumes nine clocks per G, 80 Gs, 721 clocks
start→done, and separate return/decision clocks. Charge 728 clocks per block
and 30,000 scan/other-control clocks (including CURRENT's extra scan). Worst
resolve is 97,209,292,080 clocks < 100B < 160B. Private cancellation drains at
most one already offered lane block or row; during hashing it terminates
without waiting for the hash and resets stale state before a new command.
All original capacities and statuses, extent rules, digest conflict priority,
protected overlap/alias and immutable ownership semantics are maintained.

## Qualification and downstream integration blocker

- `platform/fpgatool/test.sh -v test_journal.JournalTests.test_schedule_ceiling test_journal.JournalTests.record`:
  successful actual reference/native and HDL, exact 296-file RTL, 1024×482 and
  two 1024×1 RAM instances. The host record extraction initially failed due to
  Podman's interleaved stdout/stderr; recovered the complete successful JSON
  by excising the two exact unittest status fragments and ran an independent
  exact replay against the committed manifest. No result hash was guessed.
- `platform/fpgatool/test.sh -v test_journal test_filesystem_service.PrivateEndpointTests test_filesystem_service.FilesystemServiceTests test_filesystem_service.QspiLaneTests test_interconnect_v2 test_subsystem_registry`:
  all 42 passed in 1981.159s, no skips. Reference/native: 190,085 cycles, 24
  mounts, 71 queries, 6,233 index and 63 blob blocks. Exact HDL 27,993 cycles,
  19 mounts, 47 queries; includes last physical slot, strict corruption and
  torn rows, protected overlaps/aliases, conflicts, reset and backpressure,
  cancel inside staged compression and immediate fresh-query reuse. Native
  additionally checks complete occupancy and a block returning exactly 1720
  clocks after first offer. Native = HDL SHA-256 `823b22435af551677d7e48e5ec5dc4d562b4c1f2640c1921104984369b463474`,
  synthesis `67a6d8afe50a5b274dc7e936652919fc59b4986df29a52e97d5e7e92d692de3c`.
  Independent actual QSPI verify-only/burst/zero-padding/1720-cycle oracle
  passed. The initial old filesystem native 35,000-clock fixture watchdog
  was too short for 132 staged hash blocks of the 8448-byte fixture. Charge
  exactly `132*(728-84)` extra clocks in that test-only bound; all original
  native service assertions then passed, without increasing any ABI deadline.
- Inspection predecessor: all three independent native tests and exact 420
  native/HDL cycle record passed, and exact HDL replay passed. Broad source
  inventory was rebuilt from actual successful evidence, not inferred.
- Actual private QSPI lane elaboration passed; actual old v2 QSPI-containing
  composition GHDL synthesis passed with 526 emitted files and synthesis
  SHA-256 `1177c62c6c52c63bdd699fc7430792df51d76a4d2d277e36c5ebe4134066e435`.
  The successful evidence record was recovered from Podman’s interleaved
  diagnostic stream and exact replay against the saved manifest passed.
  This is software-only synthesis, not physical acceptance. No hardware or flash access occurred.
- `./fpga targets --check` validated 21 canonical targets. All seven current
  source declarations pass static closure checks. The production Raster and
  minimum ANANA source graphs were not changed.

**Failed downstream gate (do not treat as qualified):** the explicitly
superseded v2 public filesystem composed trace elaborated 477 files, passed
its 7,573-cycle native oracle and GHDL synthesis, then `ghdl -r` exited −9 in
474.711 seconds. Guest kernel confirmed global OOM on 2026-12-21 00:29:31:
PID 1906308, anonymous RSS 6,677,724 KiB, total VM 7,524,688 KiB. Guest
10,414,395,392 bytes RAM, no swap; post-failure 44,286,140 KiB host free,
49,002,812 KiB guest free; container 371ee8531493a0090d5fef8546287396fb4aceaa3837f473c7e905eb43fd2c94
verified absent, guard released. Failed log SHA-256
`db2bfea7c6deaa6a857cb47399069463bf1a0e99c9cec121f2db3130e0f7d719`,
kernel/cleanup log `9562bec603722597bd505cdfcc029ab1a3cdbde29c7d099c53225d00cc84d087`.
No retry without changed bounded diagnosis, no memory resize, no promotion
of the failed old v2 `filesystem-validation.json`, or old downstream resident
JTAG integrated RTL record/source inventory. #140 owns the replacement RPC
filesystem integration and its exact new-profile evidence; #141/#127 own
resulting resident-JTAG integration and actual route. The old v2 full-system
regressions remain stale at this source identity until that work; do not merge
or deploy the old public composition as qualified. This failure is outside the
private journal mapped/scoreboard milestone and is not a passing integration
gate. Source intersections: #139 touches private journal/hash/index, their
fixtures/docs/evidence, the old filesystem test watchdog and synthesis/audit
expectations, and inspection's broad source inventory only. No new public wire
fields, authority, service adapter or JTAG code was changed.

## Reproduce

One guarded stage at a time. To reproduce each baseline exactly use its
recorded detached/tracked snapshot (not a mix of sources). Baseline engine
`254efab3`, baseline storage/hash `f11b48e9`, record `6a9e1d88`, compact storage
`c10738e8`, staged hash/control/engine `cda928b1`. Current refined recipes
remain tracked and exact hardware closure bytes match those recorded.

```sh
./fpga build projects/anana-i/tests/fixtures/journal_boundary.py --recipe nix/machines/anana-journal/engine/default.nix --comb --stage map --seconds 1800 --profile raster
./fpga build projects/anana-i/analysis/journal_control.py --recipe nix/machines/anana-journal/control/default.nix --comb --stage map --seconds 1800 --profile raster
./fpga build projects/anana-i/analysis/journal_hash_staged.py --recipe nix/machines/anana-journal/hash-staged/default.nix --comb --stage map --seconds 1800 --profile raster
./fpga build projects/anana-i/analysis/journal_storage_compact.py --recipe nix/machines/anana-journal/storage-compact/default.nix --comb --stage map --seconds 1800 --profile raster
# Substitute journal_{hash,record,storage}.py and respective baseline recipe
# at the recorded baseline commit for those overlapping virtual cuts.
./fpga analyze EXPORTED/netlist.json --limit 10 > analysis.json
python3 projects/anana-i/scripts/audit_journal_map.py EXPORTED analysis.json
platform/fpgatool/test.sh -v test_journal
```

All real maps/analysis artifacts and failed attempt identities are recorded;
source/artifact gates distinguish successful evidence from old historical
results and failures. Never route virtual I/O or program these development cuts.
