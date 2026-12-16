# Shared named-file service

> Historical engineering record: standalone board experiment build commands in this document were retired on 2026-12-12. Reusable hardware modules and simulation tests remain supported; historical results refer to the original source revisions.

`hardware.file_bus.make_file_arbiter(font_name, scene_name)` gives two registered
asset consumers one MFS1 lookup engine, quad initializer, and burst reader.
It does not instantiate a flash engine per consumer. The single-client
`make_file_reader(name)` API remains available and uses the same reader core.

| Address | Subsystem |
| --- | --- |
| 0 | Filesystem command endpoint |
| 1 | Font consumer (first arbitration priority) |
| 2 | Scene consumer |

Each client presents `file_command_t`: `valid`, `destination`, `operation`,
`offset`, `length`, `claim`, and `release`. OPEN=0 resolves its configured UTF-8
name, READ=1 starts a bounded read, and ABORT=2 clears pending reader state at
an idle command boundary. An accepted READ runs to completion; this arbiter
does not accept a cancellation command while its engine is busy. Commands transfer
when `valid & port.ready`; hold all command fields until acceptance. Claims are
held until granted; release ends the complete operation only after the engine
is idle. Simultaneous claims use the lower subsystem address first. A granted
client can keep its handle through preflight, a vblank wait, and a second read
without another consumer replacing that handle. Do not continuously reclaim
ownership between operations: fixed priority is not a fairness guarantee.

Replies carry the destination, grant/command-ready, file metadata, the stored
128-bit content ID, and registered byte `data`/`valid` plus `done`. Replies and
metadata are routed only to their owner. There is no byte-level backpressure:
payload TREADY is tied high and an armed consumer must accept every valid byte,
at most one per twenty application clocks. This is an AXI4-Stream-inspired
subset, not an AXI IP implementation or a general stallable interconnect.
The command stream may stall before acceptance. No payload FIFO or extra BRAM
is needed. A READ is limited to 8,191 bytes; consumers split larger files.
The reader registers the requested address/end before checking bounds, then
launches the burst only after validation. Consumers wait for DATA/VALID and
DONE rather than assuming a fixed request-to-first-byte latency.

`pause` prevents new grants and commands. The top must finish existing work,
confirm CS high/SCK low through the existing quiescence acknowledgement, and
route the host proxy only after ownership is granted. Raster-engine blocks
host BEGIN while its reload clients are active. A single application-domain
clock drives the file service and both consumers; the existing JTAG mailbox
owns the CDC logic.

The MFS1 reader bank accepts up to four compile-time names, selected only on
OPEN. Names select records in the journal at `0x240000`; blobs can reside in
the preserved legacy region or after `0x250000`. The handle contains the
selected record's content ID, type, and length. CRC32 validates the record;
the consumer still validates the asset format and checksum.

Raster-engine treats the existing global RELOAD as invalidation of both name
bindings. Each consumer reopens its own file and compares the content ID with
the one it last successfully published. Unchanged content completes without
RAM writes. A single aggregate acknowledgement waits for both consumers;
an early completion from one cannot acknowledge unfinished work in the other.
The mailbox ABI and host `program-file` notification remain compatible.

Regression commands:

```sh
./test.sh discover -s tests -p 'test_file_bus.py' -v
./test.sh discover -s tests -p 'test_file_reader.py' -v
```

`examples/file_bus_probe.py` isolates the shared reader/arbiter at 170 MHz,
14.5% above the integrated 148.5 MHz clock target. It omits initialization and
is a timing probe, not a replacement application bitstream. Check its routed
timing and the complete consuming design before loading hardware.

This probe uses constant offsets. Raster-engine's `fpga/asset_probe.py` also
exercises both real consumers and variable scene offsets. Validate that block
and the complete application: constant requests can optimize away bounds and
controller paths that are present with real clients.

The client/service probe's 2026-10-30 pin-constrained route passes at 172.77 MHz
for a 170.01 MHz target (seed 4, placement timing weight 30).
It includes both consumers and write-checksum instrumentation, uses 2,167 LUT
sites and 2,302 FFs, and adds no BRAM or DSP. It excludes flash initialization
and rendering, which must still pass in the complete application.
