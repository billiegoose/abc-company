# ANANA-I channel primitives

Task #119 consumes the merged #132 ABI **v2**, superseding the ticket's v1
preamble (see `abi/v2/DOWNSTREAM.md`). `anana_i/channels.py` provides logical,
single-clock, synthesizable Pypeline boundaries. No production core, Raster
Engine, fixed-name reader, flash pins, grants or filesystem bytes change.

`request_t`, `response_t`, `payload_t` and reserved `event_t` match every field
and width in `abi/v2/abi.json`, including reserved bytes. Headers are atomic
records. Byte arrays are packed unsigned integers with byte zero in bits 7:0;
wire encoding remains ABI little endian. Struct declaration order is checked
against the independent schema; compiler-internal struct serialization is not a
wire encoder. Transaction/domain/path validation and authenticated ingress remain
router/controller responsibilities. Transport preserves malformed bits so that
validation can reject them explicitly. Event support remains disabled in the
initial service profile; testing an event buffer does not enable subscriptions.

## Refined channel storage (#135)

For new boundaries, import `make_elastic_buffer` and `make_framed_stream` from
`anana_i.channel_storage`. Continue importing ABI record types and
`framed_stream_t` from `anana_i.channels`. The original factory implementations
in that module are retained as the #119 reproducible baseline; no deployed
fabric caller used them. The refined factories preserve the exact public
ready/valid latency, capacities, cancellation, physical fenced-reset clearing,
and pre-edge semantics described below. Two ping-pong banks replace the
front/back copy, and a committed framer retains the transaction tag once while
buffering two 9-bit byte/final entries. Both implementations are exercised by
the independent full-width scoreboard. See the [mapped ownership, area,
latency and integration record](../../nix/machines/anana-channels/README.md)
for exact before/after evidence and the limits of the virtual cuts. Existing
fabric-owned dispatch, response and payload records should not acquire
redundant full-width queues merely to use these primitives.

## Elastic boundary

Create a separate `make_elastic_buffer(type)` instance at each hardware call site.
Call `(data, valid, ready, cancel, fenced_reset)` once per rising edge. Outputs
are **pre-edge** `input_ready`, `output_valid`, `data`, `idle` signals.

- Transfer occurs exactly when the respective ready and valid are both high.
- Exactly two entries; no combinational bypass and at least one cycle latency.
  Ready depends on registered occupancy and admission controls, never consumer
  ready. Valid/data come from stored state. One queued entry supports simultaneous
  push/pop every cycle; a full queue needs one pop before ready returns.
- All offered bits remain stable under stall, including during cancellation.
  `cancel` stops new admission. Hold it until `idle`, then the owner can start
  the next transaction. It never purges data, signals service cancellation or
  retracts an offer. Ordinary cancellation and responses require separate buffers;
  do not route their admission through the ordinary queue's cancel input.
- `fenced_reset` suppresses both handshakes, then synchronously clears occupancy
  and stored data. Only trusted fabric may assert it after isolating both ends.
  It is neither a CDC synchronizer nor permission for unfenced endpoint reset.

## Committed payload framing

`make_framed_stream()` accepts a ready/valid start descriptor `(transaction,
length: uint13_t)` for an already authorized, staged, immutable result. The
caller reserves result storage and guarantees byte availability before starting;
this primitive's two entries do not provide the ABI's full result reservation.

Feed bytes using `byte_valid`/`byte_ready`. The framer saves the transaction,
counts accepted bytes and sets `last=1` only on the final byte. It prevents
interleaving, rejects further byte transfers after the declared length, and holds
`done_valid`/`transaction` until `done_ready`. Completion is offered in the cycle
following final-byte transfer. A zero-length result offers completion without a
payload beat. The owner may offer terminal OK only after this notification.

Cancellation before a start prevents admission; after start the committed result
finishes unchanged, including a stalled final byte. Precommit CANCELLED/error
responses, policy checks, stall/deadline diagnostics, domain generation and
fencing acknowledgements belong to the transaction controller. The primitives
make no deadline or authorization decision and do not manufacture a terminal
response. Integration must enforce the ABI's bounded producer/consumer progress.

## Reproducible checks

From the repository root:

```sh
./test anana-i
platform/fpgatool/test.sh -v test_channels.ChannelTests.record
```

The second command deliberately refreshes `tests/channel-validation.json`; normal
tests never write it. Both use the existing guarded, pinned Podman/Nix simulation
shell. The regression has a 480-second process-group watchdog; GHDL simulation
has a 360-second wall deadline and an independent simulation-time watchdog.
Missing tools, mismatches, incomplete stimulus, missing coverage and timeouts
exit nonzero. The full-width canonical fixture is clocked at nominal 100 MHz;
this is elaboration/simulation, not placed timing acceptance.

The independent queue/packet scoreboard runs seed 119 for 10,000 randomized
cycles plus directed filling, a 64-cycle cancellation stall, fenced resets and
an 8191-byte drain (18,370 total cycles). Each lane has independent source and
consumer stalls. Sources hold pending data until accepted. Coverage requires
full/empty transitions, simultaneous enqueue/dequeue, independent control progress
while ordinary admission is cancelled, stalls on final bytes and completion,
occupied resets, zero/one/two-byte completion and the maximum result length.
Native outputs and every emitted HDL output bit must match on every cycle;
complete trace files must agree byte for byte. GHDL also synthesizes the actual
emitted design. Evidence records source/compiler/lock identities, RTL and
synthesis hashes, stimulus/trace hashes and coverage counts. Temporary HDL and
traces are disposable and regenerated; no physical qualification is claimed.
