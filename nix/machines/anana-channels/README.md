# ANANA-I channel characterization (#135)

**Status: blocked before mapping or simulation. The cuts are not implementation-
qualified and must not be routed or loaded.** No channel implementation, ABI,
predecessor validation record, production target or shared resource state has
been changed. Resume on the task branch after resolving the blocker below.

## Full-width logical cuts and ownership

All three development recipes use the existing pinned explicit-register
OpenXC7 graph, nominal 100 MHz, XC7A35T-1CPG236 (Basys 3). Inputs/outputs are
virtual, including every reserved bit. They are not physical package pins;
there is no CDC, test harness clock generator or new physical I/O allocation.
No event service is enabled by these cuts. There is no change to minimum ANANA,
Raster, the optional JTAG transport, or MFS1.

| Cut | Live logical boundaries | Record bits kept by two-entry queues (source bound, not mapped FFs) |
| --- | --- | ---: |
| request | One ABI request, independent valid/ready/cancel/reset | 2,048 |
| all-types | Existing #119 scoreboard boundary: request, control request, response, payload, event, framer | 5,856 |
| four-lanes | Four independent requester ordinary/control and response queues; four independent committed service framers | 18,624 |

Widths from ABI v2: request 1,024, response 256, payload 24 and event 576 bits.
The counts include both entries of the framer's payload FIFO, but exclude
control bits (count, tag, length, active/done). The 8191-byte result belongs to
its already-authorized immutable staging owner, not to the framer. Four
services' maximum combined staging reservation is 32,764 bytes. Use synchronous
RAM for bulk staging, not FF arrays. These cuts overlap: **do not add them**.
The four-lane cut deliberately does not instantiate the crossbar, grant broker,
private service envelopes, staging, or an extra set of service-side FIFOs. It
characterizes the cost of blindly replicating wide queues, not an integrated
resource estimate. The merged crossbar already stores owned dispatch records,
response/payload offers and a separate cancellation latch. Adding full-width
buffers on both sides would duplicate that storage; #136 must account for
existing ownership and admit no more than the original one transaction per
principal/destination, four global. No supported capacities are reduced.

## Proposed refinement and numerical planning envelope

The existing `make_elastic_buffer` has exactly two wide registers. On a full
pop it copies `back` into `front`, and fenced reset clears both. Evaluate a
ping-pong two-bank implementation with registered ownership (no wide bank-to-
bank copy), preserving both physical reset clearing and zero invalid output.
Compare the cost of bank-select logic against the transfer mux removed; do not
assume an improvement before mapping. Preserve all bits even for malformed
frames. Compare the framer with a byte + single final-bit queue and the saved
packet tag held once for the entire transaction, rather than duplicating tag
and zero-padded `last` in each beat. The observable ABI payload stays 24 bits.
No such candidate is applied yet.

Retain the existing one-cycle minimum queue latency and one transfer/clock
at occupancy one; full queue releases ready on the next cycle after a pop.
There is no consumer-ready combinational path to input-ready, and cancel
inhibits admission only. Fenced reset masks both handshakes immediately and
clears state on the edge. Framing allows 8191 accepted bytes, one/cycle when
unstalled, with the first available byte admitted after the start edge and
completion offered the cycle after the final payload transfer (zero length:
next cycle); consumer stalls must obey the ABI budget. A future optimization
must match these exact observations and not change ownership interpretation.

Provisional *integration planning*, not measured acceptance: reserve 20% of
device resources as unallocated headroom (4,160 LUT, 1,280 SLICEM subset,
8,320 FF, 20 BRAM18 equivalents, 18 DSP). For optional transport-only logic
beyond existing crossbar/service storage, investigate an allocation of <=1,000
LUT (<=256 SLICEM), <=1,600 FF, no BRAM, no DSP; leaves up to 15,640 LUT,
4,864 SLICEM, 31,680 FF, 80 BRAM18 and 72 DSP for other blocks/integration.
This is a proposed allocation to review in #136, not an assertion that the
existing machine fits. A fully replicated four-lane elastic composition alone
would exceed this optional allocation by construction: it needs 18,624 payload
state bits even before control, if all storage is FF. Preserve the capacity by
avoiding *additional* wide buffers wherever the producer/consumer already owns
stable offered records, not by dropping slots or malformed fields from the
primitives. A real diagnostic map is required to determine area and path cost.
The #127 historical filesystem cut overlaps other service cuts, and its failed
integrated map cannot be used to establish remaining headroom.

## Reproduce and review

From repository root (one guarded operation at a time):

```sh
./fpga build projects/anana-i/analysis/channel_request.py --recipe nix/machines/anana-channels/request/default.nix --comb --stage map --seconds 1200 --profile raster
./fpga build projects/anana-i/tests/fixtures/channel_boundary.py --recipe nix/machines/anana-channels/all-types/default.nix --comb --stage map --seconds 1200 --profile raster
./fpga build projects/anana-i/analysis/channel_four_lanes.py --recipe nix/machines/anana-channels/four-lanes/default.nix --comb --stage map --seconds 1200 --profile raster
./fpga analyze PATH_TO_EXPORTED_MAP/netlist.json --limit 10
```

Record exact source, tool/pin, recipe, netlist, report and execution identities;
compare each cut on identical interfaces before and after. Review individual
LUT/FF, memory LUTs, BRAM modes, undriven nets and depth/cone/fanout/path pressure
by clock/external output group. The cuts have virtual I/O and cannot be routed
as real board designs. Structural depth is not STA. #136 should characterize
actual fabric ownership at the next boundary; integrated routing remains #127's
responsibility after the dependency series. The final machine needs device,
clock, pad, reset and CDC/bundle-delay, setup and zero modeled hold acceptance
at 100 MHz plus the actual USER2 clocks where present; target 110–120 MHz for
separately routable clocked diagnostic blocks when practical.

## Attempt and blocker (2026-12-20)

Base `73a3a83b` (merged #134); #127 reference `b2f590d4` was read only. The
request baseline command exited 1 **before Nix evaluation or mapping**:

```
fpgatool: error: unresolved Nix execution at .../build-capacity.nix-active.json: not a canonical ordinary Nix attempt directory; no new build admitted
```

Log SHA-256 `76bb64176c3a8685ede2d9ddf2e824c41e70bcb32f086b07d94f5226827df8f3`.
Host available at the refusal: 49,019,117,568 bytes. The marker SHA-256 was
`aae77665144a5e75f914ba5cb10750c55125d63925604039540e7d77471ddc31`, phase
`regression`, belonging to the registered #127 worktree at `b2f590d4`.
Podman events independently record create/start/died/remove of the same name
`abc-regression-0842299c304b4547b8f1baad08c53708` and exact container ID
`52cc8ab835d4bedc9240c1de46b299b1b924d031421e01facc6ebb49e002652f`.
Read-only inspection confirmed no container by that name (exit 1), no running
containers, no corresponding local processes and a free scratch lock at the
probe. The existing ordinary Nix recovery explicitly refuses this nonordinary
marker format. Do not delete it on the basis of age or absence; reconcile its
exact identity and lifecycle under the shared scratch guard with operator
approval. The first attempt created no map artifact or writer. No shared state
was modified or guard bypassed.

The focused pinned channel test entry point also exited 127 because this
worktree lacks `platform/fpgatool/.venv/bin/python` (log SHA-256
`3ceef325ecf8eae564e80ba1ef6c745b860b8c510bdf844ef0f207eb7304db04`). Resume
with the supported setup procedure and recheck admission, not an unpinned
simulator or direct unguarded compiler. Static source-closure regeneration
and `--check` for all three recipes, Python AST syntax and `git diff --check`
passed. No fresh native/HDL trace or synthesis was produced, no existing
evidence was rewritten, and no map/report hashes or mapped resource values
exist for #135. Gates 1–3 remain open; no qualification claim is made.

After remediation, map these unchanged baseline sources first, implement the
candidate, rerun the independent #119 scoreboard (including every lane's
stalls, malformed bits, final and zero beats, cancellation, reset, full
8191-byte drain) and relevant dependent exact source/artifact gates, then
repeat mapping/analyzer checks and document measured comparisons. Do not
advance dependent implementation milestones on this provisional record.
