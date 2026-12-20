# ANANA-I channel characterization (#135)

**Status: behavior and mapped structural milestone passed, not routed or
physically qualified.** The development cuts have virtual I/O; do not load
or route them as board designs. The original ABI type declarations and #119
factory implementation in `anana_i/channels.py` remain unchanged as the
independently reproducible baseline. Use `anana_i/channel_storage.py` for new
elastic/framed channel instances. No deployed fabric, production target, minimum
ANANA, Raster, optional JTAG implementation, MFS1 or security rule was changed.

## Ownership, full widths and latency

The two-entry elastic buffer now alternates head and tail bank ownership. It
uses two physical complete data registers, exactly three one-bit control
registers (head, tail, full), and one common reset-masked input with separate
bank write enables. No bank receives data from another bank. Head/tail equality
with full clear means empty; equality with full set means two entries; differing
pointers means one entry. Only the accepted push writes a bank; when simultaneous
push/pop is legal at occupancy one, it writes the other bank. Reset overrides
both enables, clears both physical words and all three ownership bits and masks
both handshakes. Invalid output remains all zero. Readiness remains independent
of downstream ready; output depends only on stored ownership/data and reset.
Cancellation inhibits new admission without dropping/retracting a stalled word.
A separate control lane remains available when the ordinary lane is cancelled.

The committed-result framer preserves the public 24-bit payload and the
13-bit length. It owns one stable 8-bit tag until completion, and stores only
byte + 1-bit final flag per queue entry. The seven other final-byte padding
bits are zero by construction; a generic `payload_t` buffer still holds every
bit, even malformed ones. The caller's immutable, authorized reservation owns
the entire result, up to 8191 bytes. The framer's private storage is not a
second copy of that reservation. Cancellation after start drains committed work;
there is no interleaving, and done cannot be offered before the final transfer.
The old zero-length, reset, stalled final/done and invalid-record semantics are
unchanged. No authority is implied by queue admission.

At nominal 100 MHz and with the producer ready to provide data and consumer
ready to accept it:

- A generic push at edge t can be offered at the next edge (one-cycle
  minimum latency); occupancy one permits simultaneous push/pop per cycle.
  A full FIFO must pop before ready reappears on the following cycle.
- Start at edge t; for nonempty length L the earliest first byte acceptance
  is t+1, first payload transfer t+2, last input acceptance t+L, last output
  transfer t+L+1, done transfer t+L+2 if accepted. At L=8191 this is 8193
  clocks (81.93 us); zero-length offers done the next cycle with no beat.
- Backpressure can extend progress, but never changes an offer or consumes more
  storage. Fabric/service controllers, not these primitives, enforce the ABI
  64-cycle stalled-offer limit and service/deadline/cancellation policy.
  The unstalled cycle bounds do not assert progress with an indefinitely
  stalled consumer or unavailable producer.

The ABI v2 widths are request 1,024, response 256, payload 24 and reserved event
576 bits. No reserved bits or supported queue capacity have been truncated.
The RO-MFS1-1 profile still excludes subscriptions, and requires four global
admitted transactions, one per principal and destination. Four concurrent
full-length results reserve 32,764 bytes in their owners; use RAM for that
bulk storage, not per-channel FF arrays. Two-entry headers must remain atomic,
fully resettable and ready-independent; 2-deep FF banks are appropriate (no
BRAM/LUTRAM or duplicate result memories inferred). In the actual merged
crossbar, dispatch records and response/payload offers already have a single
owner and CANCEL has a separate level latch. **Do not add full-width queues
at every end of every link.** #136 must account for those existing owners when
allocating transport and withdrawing any redundant registers, without reducing
transaction capacities or bypassing validation.

## Actual logical cuts

Each cut uses pinned OpenXC7 explicit-register synthesis, fixed elaboration,
100 MHz on `xc7a35tcpg236-1`. Inputs and every bit of the corresponding outputs
are virtual and live. No physical I/O, additional clocks or CDC is allocated.
These deliberately overlapping cuts must not be summed.

| Cut | Purpose | Virtual input/output bits (mapped IBUF/OBUF) |
| --- | --- | ---: |
| request | Individual full 1,024-bit request FIFO | 1,029 / 1,027 |
| all-types | #119 independent scoreboard boundary; ordinary/control request, response, raw payload, reserved event, committed framer | 2,949 / 2,955 |
| four-lanes | Stress case: four requester ordinary/control and response FIFOs and four service framers; not an architecture to instantiate in addition to the crossbar | 9,378 / 9,396 |
| owned-lanes | Four independent committed service framers; no additional wide headers or existing owner/storage copies | 138 / 144 |

The last cut is the realistic *incremental transport* budget for integrating
with owners, not a model of fabric, policy, journal, filesystem or JTAG area.
None of these cuts implements the guard, authority, flash lane, service
ordering/commit, or a physical board wrapper. Four-lane and owned-lane maps
verify replication structurally; the common #119 independent cycle scoreboard
exercises the actual full-width primitives and the separate control path;
the existing fabric tests cover four requester fairness and saturation.

## Measured map and structural review (2026-12-20)

All eight successful guarded map exports and `./fpga analyze --limit 10`
reports are bound by [map-evidence.json](map-evidence.json), including exact
source snapshot/recipe/closure and tool-pin digests, evaluated derivations,
verified NAR identities, stage and execution receipts, map/build log and exact
netlist/report hashes. Each analyzer input digest matches the mapped artifact;
all mapped stage manifest artifacts were verified against their SHA-256 and
sizes. The file records named highest-ranked endpoints and high-fanout drivers.

| Cut | LUT primitives before → after | FF before → after | BRAM18 eq. | Memory LUT / SRL / DSP | Undriven |
| --- | ---: | ---: | ---: | ---: | ---: |
| request | 3,082 → 2,057 (−33.3%) | 2,050 → 2,051 | 0 | 0/0/0 | 0 |
| all-types | 8,868 → 5,921 (−33.2%) | 5,891 → 5,867 | 0 | 0/0/0 | 0 |
| four-lanes | 28,211 → 18,804 (−33.3%) | 18,748 → 18,644 | 0 | 0/0/0 | 0 |
| owned-lanes | 429 → 252 (−41.3%) | 292 → 176 (−39.7%) | 0 | 0/0/0 | 0 |

Counts are raw mapped primitive counts, not packed slice utilization. Each
request bit is held exactly twice: 2×1024+2 = 2050 baseline vs 2×1024+3 = 2051
refined. The all-types five generic queues total 2×(1024+1024+256+24+576)=5808
state bits plus 10→15 control bits. The framer is 23 control/tag/length bits
plus 2×24+2→2×9+3 queue bits: 73→44 FF. Thus 5808+10+73=5891 before and
5808+15+44=5867 after; every FF in the actual maps is accounted for. Four-lanes
are 4×(2×(1024+1024+256)+6+73)=18,748 before and
4×(2×(1024+1024+256)+9+44)=18,644 after. Owned-lanes are exactly 4×73→4×44.
There is no hidden full-word or full-result copy. All generic widths, even
reserved/malformed fields, are tested rather than pruned as constants.

Clocked maxima (external-output maxima in parentheses), advisory only:

| Cut | Primitive depth | Cone cells | Max upstream fanout | Path pressure |
| --- | --- | --- | --- | --- |
| request | 3→2 (3→3) | 8→6 (4→4) | 3083→2059 (same) | 24.59→23.01 (16.18→15.01) |
| all-types | 6→6 (5→5) | 27→28 (10→10) | 5914→2991 (same) | 38.53→28.72 (26.54→25.59) |
| four-lanes | 6→6 (5→5) | 29→28 (10→10) | 18803→9492 (same) | 38.20→30.38 (28.20→27.22) |
| owned-lanes | 6→6 (4→5) | 29→28 (9→10) | 284→172 (same) | 21.78→18.68 (17.96→15.82) |

The wide shift mux is eliminated and the common input mask/local write enables
reduce reset fanout (request reset IBUF drives 3083→2059 loads). Larger cuts
share one fenced-reset source; reset still needs physical distribution review.
The bank-select/output masking introduces one more external level in the owned
framer cut, with a smaller upstream fanout/pressure; counter decrement still
sets six-level clocked maxima (16 CARRY4 in four-framer cuts; 4 in single
framer cut). Small cone changes are explicit trade-offs. No SRL/RAM/DSP or
unexpected undriven bits are present, and exactly one BUFG per cut. Remaining
high reset fanout in the stress cut is another reason not to duplicate queues.
Primitive depth and heuristic pressure are not nanoseconds, setup, hold,
packing, congestion or CDC acceptance.

## Integration budget and checkpoint

Numerical allocation for *additional transport-only* logic, preserving explicit
headroom and assigning existing crossbar/other blocks their own storage. Raw
LUT primitive counts conservatively bound this local allocation; SLICEM is a
subset of total LUTs. The four-framer cut is below the proposed transport cap
at full multiplicity, leaving the budget for other blocks and integration
intact. The allocation is a planning limit for #136 onward, not a claim that
present authority/journal/fabric together fit. No capacity is reduced.

| Resource | Basys 3 gate | Other blocks + integration ceiling | Transport allocation | Owned cut measured | Unallocated headroom |
| --- | ---: | ---: | ---: | ---: | ---: |
| LUT | 20,800 | 15,640 | 1,000 | 252 | 4,160 |
| SLICEM LUT (subset) | 6,400 | 4,864 | 256 | 0 memory LUT | 1,280 |
| FF | 41,600 | 31,680 | 1,600 | 176 | 8,320 |
| BRAM18 equivalents | 100 | 80 | 0 | 0 | 20 |
| DSP | 90 | 72 | 0 | 0 | 18 |

The all-wide stress cut's 18,804 raw LUTs alone would leave just 1,996 against
the physical LUT count (even before other blocks, not a packed-utilization
claim), failing the transport allocation and recommended headroom. It is a
measured warning against redundant buffering, not a proposed configuration.
Preserve ownership at the real fabric's existing dispatch/held-offer boundary
rather than instantiate those duplicates; isolated 2-entry queues remain
available with their original semantics wherever necessary. No new physical
I/O, oscillator or clock generator required by these primitives; they share the
system clock. The diagnostic cuts' virtual interfaces exceed usable physical
pins and are not honest route candidates. The next real integration boundary
is the actual fabric in #136 (review actual owner registers and full-capacity
map); #127 owns eventual periodic integrated route after the dependent cuts.
It must verify Basys 3 pads/clock coverage, 100 MHz system timing and actual
USER2 clock relationships when present, bundle/skew and reset recovery/removal,
setup and zero modeled hold violations, resource/packing and remaining headroom.
Target 110–120 MHz for separately routable real clocked blocks when practical.
No independent routed/timing or board acceptance is claimed here.

## Behavior/evidence checkpoints

`platform/fpgatool/test.sh -v test_channels` runs both baseline and refined
independent deterministic deque/packet scoreboards. Seed 119 includes 10,000
randomized cycles plus directed full queues, independent stalls, cancellation and
occupied resets, zero/one/two-byte packets and maximum 8191-byte drain (18,370
cycles each). The new worker reuses the unchanged reference model and stimulus,
selects the refined native DUT and separately elaborates its actual full-width
fixture. Native and every emitted HDL bit match the original trace exactly:
`43f7098a59a2407b16801913d44ed394aed2dd0c0e1d0b1fe4db401dccdef568`.
Stimulus SHA-256 `cb638f3e37283e25d7711927aaff7bcabd4e2327a11394e4c878c5202eb99701`.
Refined GHDL synthesis SHA-256
`ab8260eed544b54c3cac877839a6f476debdd678b2aaf84599152d017205d168`.
The test checks exact RTL, synthesis, compiler, stimuli, trace and source
identities against `tests/refined-channel-validation.json`. The seeded replay
initially differed in GHDL synthesized file comments containing unique temporary
paths (RTL, native and HDL traces matched). Passing relative source filenames,
as the existing crossbar regression does, corrected the raw byte identity;
the final explicit record + exact replay + source check all passed without
normalizing or relaxing hash checks. The baseline worker was also rerun
successfully to refresh the test-source identity; no downstream hardware input
changed.

The initial focused suite passed 46/47 cases: baseline channel, all crossbar cases
(including exact independent 6,600-cycle native/HDL trace/synthesis, four
requester fairness, maximum-length overflow), ABI v2 (21), subsystem registry
(13), minimum ANANA boot (2), and source identity tests. The sole failed case
was the stricter new synthesis digest check described above; the final repaired
refined record/replay and source proof passed. A fresh complete focused suite
on committed `1499edcf` then **passed all 47 tests with no failures or skips**
(728.060 s; exact log SHA-256
`7226b01123dab45c058fe1bf790a858a3c38af0543c5a71579e0d23e388ee3e6`). The
same closeout independently reverified all eight retained map manifests,
netlists and analyzer report identities against `map-evidence.json`. The
complete command was `platform/fpgatool/test.sh -v test_channels test_crossbar
test_interconnect_v2 test_subsystem_registry test_anana_core`.
The eight predecessor source
inventories and new refined inventory were verified; no other hardware or
evidence was regenerated. `./fpga targets --check` validated 21 targets.
All five declarations passed static source-closure regeneration/checks.
Full unrelated authority/journal/filesystem/resident JTAG emitted HDL suites
were not rerun: their exact recorded source identities remain unchanged
and none call the new factory. No hardware/flash access was performed.

## Reproduce

Use the existing guarded graph, one operation at a time. The initial three
baseline recipes/fixtures are exactly at `eb944406`; reproduce them from that
tracked snapshot, not a mixture of current and baseline files. Both owned-lane
variants are separately retained in this tree. The current request/all-types/
four-lane recipes select the refined factories. Examples:

```sh
./fpga build projects/anana-i/analysis/channel_request.py --recipe nix/machines/anana-channels/request/default.nix --comb --stage map --seconds 1200 --profile raster
./fpga build projects/anana-i/tests/fixtures/refined_channel_boundary.py --recipe nix/machines/anana-channels/all-types/default.nix --comb --stage map --seconds 1200 --profile raster
./fpga build projects/anana-i/analysis/channel_four_lanes.py --recipe nix/machines/anana-channels/four-lanes/default.nix --comb --stage map --seconds 1200 --profile raster
./fpga build projects/anana-i/analysis/channel_owned_lanes_baseline.py --recipe nix/machines/anana-channels/owned-lanes-baseline/default.nix --comb --stage map --seconds 1200 --profile raster
./fpga build projects/anana-i/analysis/channel_owned_lanes.py --recipe nix/machines/anana-channels/owned-lanes-refined/default.nix --comb --stage map --seconds 1200 --profile raster
./fpga analyze PATH_TO_EXPORTED_MAP/netlist.json --limit 10
./setup fpga
platform/fpgatool/test.sh -v test_channels
```

The exact before/after source and report identity record specifies the actual
exported artifacts; normal retention rules apply. Runtime statistics and
absolute path in a new analyzer report may differ; its input hash and ranked
structural metrics must identify the actual map.

## Interrupted baseline recovery

The first attempt on merged #134 `73a3a83b` was blocked before mapping by #127's
stale nonordinary regression marker, with 49,019,117,568 bytes free. The first
scoreboard admission was also blocked before execution by the missing worktree
venv. No writer was admitted. The operator explicitly authorized reconciling
that exact marker on 2026-12-20. Under the exclusive shared scratch lock,
we verified the unchanged marker SHA-256
`aae77665144a5e75f914ba5cb10750c55125d63925604039540e7d77471ddc31`, the
registered #127 worktree at `b2f590d4`, the create/start/died/remove events
for `abc-regression-0842299c304b4547b8f1baad08c53708` / ID
`52cc8ab835d4bedc9240c1de46b299b1b924d031421e01facc6ebb49e002652f`, confirmed
absence by name and ID and no running containers, synchronized the guest, and
persisted the receipt SHA-256
`8e7e98ffb0c70267a5fb40f0ce59ae8d99692bd65efa55d280fe99b0922d529b` before
clearing only that marker. Host free space was 49,004,728,320 bytes. No guard
bypass, VM resize/restart or other writer/state removal was performed. The
normal guarded builds then succeeded. `./setup fpga` provisioned the ordinary
pinned worktree simulation environment. The first refined map failed on a
VHDL-invalid leading underscore in the private beat type and verified writer
cleanup; the name was corrected and the subsequent actual maps passed. Failed
logs/receipt identities and successful evidence are distinguished in the map
record. The shared recovery deficiency for interrupted regressions remains
an independent infrastructure follow-up.
