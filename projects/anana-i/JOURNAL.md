# Private MFS1 journal engine (#123)

`anana_i/journal.py` implements the strict, immutable catalog of the frozen
[ABI v2 RO-MFS1-1](abi/v2/SPEC.md), not the superseded v1 ticket preamble.
The legacy fixed-name reader and its QSPI/file bus consumers are untouched.
There is no flash write, resident JTAG, mount-time blob hashing, or public
filesystem endpoint in this task. `make_journal()` is a private hardware
component for #124 to connect behind authenticated admission and disclosure.

## Clock and ownership contract

One clock; the fabric/adapter owns the immutable volume and exclusively reserves
its downward read-only lane. Fenced `reset` clears publication and compact count;
RAM contents are not cleared, but never accessed beyond the new compact count.
Pulse `mount` from reset-idle. `mounted` becomes true only after the entire
header, all 1020 slots, and both required protection passes succeed. A committed
malformation latches mount status CORRUPT, a bad header INVALID_HEADER; failed
mounts require fenced reset. Torn/uncommitted records are skipped regardless of
other bits. No queries are admitted before successful mount.

The private `flash_valid/address/length` command is held until `flash_ready`;
exactly one `block_valid` response follows on a later cycle, with `block_error`
on a failed transfer. Pack 1–64 consecutive bytes into the low bytes of
`block_data` in address order, zero-padding high bytes. Never offer an unsolicited
or same-edge response. The adapter must guarantee at most 1720 clocks from first
command offer through block return, including acceptance, burst startup and
packing. This is an explicit lane budget, not a measurement: the existing
`read_burst` uses 400 command/dummy clocks, 20 clocks/byte and a bounded finish.
#124 must implement/check the lane adapter and reserve the complete service
budget before admitting public work; an unbounded service lane is inadmissible.

Query accepts `query_valid && query_ready` with an immutable `query_t`.
Caller validates canonical zero-padded UTF-8 name, length, selector and unused
fields, and authorizes the requested action before dispatch. The engine handles
scoped names and protected digest policy independently. Operations:

- 1 CURRENT: private named binding resolution, not public READ. Latest FF row
  only; absence is NOT_FOUND, protected selection DENIED; verify the retained
  digest before returning the canonical extent.
- 2 OPEN_HASH: require a retained FF/FD row under the exact originating name;
  reject protected digest even if the only protected record is FE. Zero digest
  UNSUPPORTED. Compare lengths of all retained references, then compare bytes
  at every distinct address against the lowest-slot candidate. Same address
  and size are identical by immutable flash. HASH_CONFLICT takes priority over
  digest mismatch; only after comparison hash the agreed bytes using the full
  BLAKE2s-128 parameterization. Empty blobs hash without issuing a zero-length
  request. Successful result is digest, size, and **private** canonical address;
  the public OPEN_HASH returns only digest/size.
- 3 LIST: exact name, omit unnamed, select latest before checking visibility;
  FF only, at most one original 64-byte row. Never resurrect a hidden/deleted row.
- 4 HISTORY: all committed statuses in slot order under exact name, including
  unnamed. Filter protected digests before offset/count. Offset equal to the
  eligible row count returns empty OK, greater returns RANGE; max 100 rows.

`row_valid/row` is a private staged record offer held until `row_ready`; terminal
`done/status/rows/digest/address/size` held until `done_ready`. Metadata rows are
never published directly to clients. #124 reserves full private output staging,
checks final authorization (and named object selection) at the serialized commit,
then exposes only the allowed bounded bytes. A private cancellation is latched
until any already offered read or row drains; CANCELLED may count a staged
prefix which must be discarded. Once `done` is offered the local result is
stable; the outer adapter still owns public cancellation/commit. Flash error
ends the current operation CORRUPT (mount failure is sticky). No retry or
unfenced restart is provided. Neither digest nor address conveys authority.

## Storage and cycle bounds

Compact raw index: 1024 × 512 bits = 65,536 bytes, including four unused addresses.
Two separate synchronous 1024 × 1 classification RAMs = 256 bytes total. No
full-blob RAM, cache eviction or dynamic allocation. Fixed working registers
hold the incoming row, current outer row, last selection, compare/hash block,
BLAKE2s state, counters and one offered row. Each extent uses widened 32-bit
addition before comparison against either allowed legacy/new data partition;
all later blob requests stay within a validated extent. A zero-length extent
still starts strictly inside one partition. The full header occupies four
64-byte reads. With no protected names, skip both classification passes.

Classification initializes direct membership on compact writes. Pass one scans
only protected-name outer rows, marking every intersecting inner row (including
FD/FE), with adjacency allowed. Pass two scans only outer rows not directly
marked, propagating the digests of direct marks to aliases. With N records,
P protected-name rows and D direct marks, D >= P, so the inner comparisons
are N × (P + N − D) <= N² <= 1,040,400. An independent hardware counter fails
closed on any excess. This is not transitive extent closure. Each inner
comparison consumes one synchronous tagged row per clock. Including fixed
start/finish clocks per outer record, index transfers and CRC/UTF-8 validation,
the revised conservative mount bound is
`1024 × 1722 + 1020 × 60 + 1020² + 10 × 1020 + 32 = 2,875,160` clocks
(less than 4M). With 100 private rows, allowing at most 64 clocks of stall per
offered row or terminal keeps metadata query well within 4M clocks. No flash
blob is read for metadata.

Resolve is two bounded index scans, then at most 1019 pairwise comparisons at
`ceil(0x1b0000/64)` chunks each, and one canonical hash pass (80 G steps per
chunk). 1720 clocks per lane transfer, plus at most 8 control clocks per compare
pair and 84 clocks per hash block give a conservative full-volume upper bound
under 100 billion cycles, below the ABI 160 billion cycle limit. The minimum
short-burst overhead is covered by charging every candidate the maximum extent;
no claim that tiny bursts amortize to 80 clocks/byte. No cached-read shortcut is
implemented. Cancellation needs at most a single outstanding read/row drain,
which is below 4M under the reserved lane/staging contracts. The 64-bit outer
admission/deadline/fence remains #124's responsibility.

## Verification

`./test anana-i` includes `test_journal`. Its independent fixtures are built by
the host ABI v2 test fixture writer using Python `zlib` and `hashlib`; expected
results come from the independent strict `Volume` decoder. The native stress
suite includes a completely occupied 1020-slot journal and corruption of its
last committed row. The emitted HDL trace covers a sparse journal including
the last physical slot, retained/deleted/latest/unnamed records, exact UTF-8 and
32-byte names, zero-length blobs, aliases, protected overlap and conflicts,
strict malformed fixtures, pagination, block/row/terminal stalls, cancellation
and flash failure. All flash commands are independently checked for index order
or containment in one permitted partition. The canonical boundary has dynamic
inputs, both classification RAM instances, one raw RAM and no physical pins.
Exact HDL evidence is recorded by the bounded pinned regression; this is not
mapped resource, timing, physical qualification or a #124 service claim.

### Original #123 software qualification (2026-12-18)

Historical evidence below predates the #124 comparison-ceiling correction; see
the current checked-in manifest for the revised implementation.

- Independent reference/native: 166,971 cycles; 23 mount attempts, 67 queries,
  5,209 index-block and 59 blob-block requests. Includes the completely filled
  journal, malformed last slot, both protected namespaces and nontransitive
  overlap cases.
- Canonical emitted HDL: 13,601 exact native/HDL cycles (19 mount attempts,
  45 queries), with identical trace SHA-256
  `d4c0d06b1976d6c27eb38a78d231907b980fdabac234fce86fbc478eb528daae`.
  GHDL analysis, elaboration and synthesis passed. Actual RAM instances:
  1024×512, 1024×1, 1024×1. Synthesis transcript SHA-256
  `3aa6e2fd955644708e36882a2b32716cbc1c963ed655b0fe79bc15e3e6f2a221`.
  Exact compiler, stimulus, emitted RTL, source and result identities are in
  [tests/journal-validation.json](tests/journal-validation.json). Two earlier
  HDL attempts exceeded their 1500-second watchdogs; the final complete trace
  passed with a 2100-second bounded HDL watchdog and 3200-second worker bound.
  The full occupancy stress test is native-only; the HDL trace scans every
  physical slot of the representative sparse volume.
- Derived maximum mount cost: 3,915,560 cycles. Conservative resolve bound:
  97,191,476,768 cycles. Schedule ceiling and source identity checks passed.
- ABI v2 exact vectors and subsystem registry checks passed. Focused pinned
  mini-filesystem, legacy reader, file bus, ANANA core and font V2 tests passed;
  `./test raster-engine font` passed all eight setup and regression stages,
  including Raster native simulation. Existing inspection regression passed all
  four tests and its unchanged 420-cycle exact native/HDL trace. Predecessor
  evidence source inventories were extended for the new test selector and broad
  inspection inventory only; recorded RTL and trace identities are unchanged.
- No physical FPGA, flash, or camera operation. No timing closure or routed
  resource claim; public authority, QSPI block adapter and integration evidence
  remain #124 and later qualification obligations.

### #124 revised software qualification (2026-12-19)

- Independent native/reference: 166,145 cycles, 23 mount attempts, 67 queries,
  5,209 index blocks and 59 blob blocks.
- Canonical HDL: 12,824 exact native/HDL cycles (19 mount attempts, 45 queries),
  trace SHA-256 `ba65712643a884faf1cd12d5a716bfd01919cc64567a4b25344f3fd9174aba08`.
  GHDL synthesis SHA-256
  `51fe41d6ccd02e3a55284a01744c704933d710a1cabf5e99a0bcaeaf2a5e2757`.
  The 1024×512 journal RAM and two 1024×1 classification memories remain.
  Exact evidence: [tests/journal-validation.json](tests/journal-validation.json).
- Revised mount bound 2,875,160 cycles and at most 1,040,400 comparisons; the
  independent schedule ceiling and evidence source checks pass. The bound
  does not weaken nontransitive extent exclusion or digest-alias propagation.
