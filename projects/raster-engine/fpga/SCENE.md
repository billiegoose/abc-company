For the replacement single-line RD02 compositor, see [DEMAND.md](DEMAND.md).

> Historical architecture: standalone board build/load commands in this document describe the pre-#89 implementation and are no longer supported. Maintained hardware uses `./fpga build-prod --target raster-engine/runtime` from the workspace root. Simulation and source-level findings remain useful.

# Dynamic RECT + TEXT engine — font v2

This documents the existing RY04 implementation. The intended replacement is
the [demand-driven mixed X-program design](../../../docs/plans/2026-11-12-demand-driven-raster-text.md),
with a single winning text stream and no transparent text-on-text composition.
The replacement is under development; existing blobs retain their old meaning.

The FPGA rebuilds each scanline's X program from square RECTs and transparent
text glyphs at 1920 × 1080 / 148.5 MHz. Text layout remains on the host:
UTF-8 buffer snapshots, Unicode fallback, two-glyph kerning, newlines, wrapping,
and placement use the selected **RFV2 binary's** maps, widths, spacing and kerning.
Glyph rasterization, clipping, layer composition and run generation execute
on the FPGA. The two-buffer scheduler is described in [PINGPONG.md](PINGPONG.md).

The integration follows fpgatool's [font-v2 module guide](../../../platform/fpgatool/docs/font-v2-module.md).
`scene_font.py` adapts positioned scene glyphs to the reusable `font_v2.memory`
and `font_v2.row_address` modules. The streaming `read_glyph_row` interface also
owns text fetching and placement, which the scene compiler already supplies.
The scene adapter retains a three-clock initiation interval for its 64 lanes.
Glyph-row responses have nine-clock latency; the Y interpreter delays lane tags
by the matching amount. The completed row address is registered before the
shared font-RAM port mux, separating address arithmetic from BRAM setup.
It does not use the UART demo's text compositor or pixel FIFO.

## Independent named assets

| MFS1 filename | Type | Format |
| --- | --- | --- |
| `Anana-Regular-v2.bin` | font | RFV2: 160-byte header + 1024 little-endian u32 words |
| `scene.bin` | scene | RY04 palette, Y pointers, and positioned RECT/glyph events |

Both names resolve through the MFS1 journal at `0x240000`. No physical blob
address is baked into this target. Existing indexed fonts can remain at their
legacy address; uploads append immutable blobs and replace only the name's
journal binding. Re-export RY03 scenes as RY04. The old `legacy-scene.bin`
import is not a substitute for a validated RY04 export named `scene.bin`.
The baked RX01 target retains its separate raw-flash programming path.

The checked-in font binary is a snapshot of the production anana-regular export;
`--font FILE` selects another RFV2 asset for scene compilation and simulation.
The binary contains the full font, with no scene-specific glyph subset.
Positioned glyph IDs remain compiled into the scene. Re-export the scene when
Unicode-to-ID mapping, spacing, widths, or kerning change its layout. Ink-only
edits preserving glyph identities can reload independently.

## Shared file service and live replacement

`hardware.file_bus` owns one filesystem reader and QSPI engine. Font address 1
has priority over scene address 2 when both claim it. Commands use VALID/READY
and destination address 0 for the filesystem. Byte delivery uses registered
DATA/VALID with payload READY tied high; armed consumers accept every byte.
A consumer keeps its immutable handle across preflight and copy. The shared
service is described in [the file-bus guide](../../../platform/fpgatool/docs/file-bus.md).

The resident proxy's global RELOAD invalidates both filename bindings. Each
consumer reopens its file, checks type/length, and compares its content ID to
the last successfully activated version. Only changed assets are copied.
An unrelated upload therefore checks both bindings and acknowledges without
rewriting either asset. One aggregate DONE waits for both consumers. Errors
are reported after both have completed, rather than acknowledging the first
consumer and leaving the other in flight.

`scene_assets.py` retains the existing single font RAM and scene RAM banks.
Font replacement preflights the complete RFV2 image, then copies during vblank
with exclusive font-BRAM writes. The deadline remains line 1123, reserving two
blank lines for scene preparation. Beam-boundary pulses are registered before
the clients, delaying both by one pixel clock within blank. A failed font
preflight preserves the old
active font; a failed in-place copy disables it until a successful retry.

Scene replacement preflights RY04 before issuing RAM writes. Its existing byte
parser requests file-relative bytes through the arbiter; physical addresses
never reach the scene consumer. During copy, rendering is disabled because
there is only one set of scene RAMs. The new palette, row pointers, and events
are published together at a vblank boundary. A failed preflight preserves the
old active scene; a failed copy leaves it disabled until recovery. Scene
replacement may therefore show blank frames, while font-only updates retain
the font loader's bounded vblank copy behavior.

The center button invalidates both bindings. Host BEGIN is blocked while either
client is active. When paused, new file commands/grants stop, and the existing
registered physical-pin acknowledgement gates host ownership. The top selects
real application pins until GRANTED; JTAG CDC stays in the resident proxy.

```sh
# Seed/update these names using an already running compatible resident bridge.
(cd ../anana-regular && python3 generate_font.py --export v2)
fpgatool program-file ../anana-regular/dist/Anana-Regular-v2.bin \
  --name Anana-Regular-v2.bin --type font --reload-timeout 15
python3 compiler/tool.py export --dynamic scene
fpgatool program-file PATH_TO_Y_PROGRAMS.bin \
  --name scene.bin --type scene --reload-timeout 15

# Build and load the new target after a passing routed timing report.
python3 compiler/tool.py build --dynamic scene
python3 compiler/tool.py load --dynamic scene

# Later font and simulator scene uploads use program-file and the global RELOAD.
python3 compiler/tool.py program-font --font ../anana-regular/dist/Anana-Regular-v2.bin
```

The simulator's dynamic TEXT/RECT upload uses `program-file --name scene.bin
--type scene`; it no longer erases/programs a fixed scene address. `program-font`
validates the RFV2 binary and updates `Anana-Regular-v2.bin` as type font. Both
operations preserve FPGA configuration and use a 15-second reload timeout.

LD0 indicates clock lock, LD11 selected flash activity, LD12 scene/font ready,
LD13 a scene/font/producer error, LD14 an X-consumer fault, and LD15 a Y deadline
miss. RYD2 UART diagnostics retain their packet format. USER2 generation advances
once per successful aggregate reload, including initial boot.
The shared target's UART write counters accumulate across scene copies;
compare before/after deltas for live updates. The diagnostic tool's absolute
export-checksum comparison applies to a fresh boot with one scene copy.

## Scanline scheduling and limits

Y builds row n+1 while X displays row n. Each row reads its event range,
updates expiring lane descriptors, refreshes all 64 glyph/RECT lanes, sweeps
1,920 X coordinates and emits layer transitions into the other X buffer.
Row zero is prepared in vertical blank. Next-row arithmetic and beam predicates
are registered together before buffer ownership decisions. Other jobs retain
the 2,200-clock budget. The first Y-pointer read overlaps nonzero job start, and the first event
fetch overlaps the registered range decision; two
subsequent drain clocks ensure the last descriptor write precedes lane reads.
Cancellation clears descriptor tags and pending publication.

Limits remain 64 simultaneous records, 4,096 events, 64 RGB444 palette entries,
and two 2,048-entry X buffers. Events and Y pointers retain their data-only
BRAM banks. The v2 memory uses fpgatool's 32-bit BRAM primitive, and the build
helper audits all mapped BRAM for unsupported cascades, keeps scene/run banks
on data lanes, and checks the upstream font RAM's 32-bit mapping explicitly
(29 data lanes plus three parity lanes used as data).
There is no full-frame pixel buffer.

## RY04 flash ABI

All multibyte values are little endian, relative to **`0x230000`**.

| Offset | Contents |
| --- | --- |
| `0x0000` | Eight u32 words: `RY04`, dimensions, event count, zero, checksum, lane count, zero, zero |
| `0x0100` | 64 RGB444 u16 palette values |
| `0x0200` | 1,081 u16 event addresses, including final sentinel |
| `0x1000` | Up to 4,096 ten-byte events; file ends after the last event |

Checksum is the unsigned sum of bytes in the palette, Y pointers and events,
excluding header/padding. No font bytes are stored or checksummed in RY04.
Row addresses index events; row Y consumes `events[rows[Y]:rows[Y+1]]`.

| Event bits | Field |
| --- | --- |
| 10:0, 21:11 | Left / exclusive right X |
| 32:22, 43:33 | Top / exclusive bottom Y |
| 49:44 | Foreground layer 1..63 |
| 50 | Solid RECT (1) or glyph mask (0) |
| 63:56 | RFV2 global glyph ID |
| 55:51 | Glyph-local Y at event top |
| 68:64 | Left clipping shift |
| 74:69 | Destination lane |
| 79:75 | Zero |

The glyph-local Y advances with each scanline and may not exceed 31. Missing
codepoints select glyph zero, including its width, kerning and ink. Other C0
controls are skipped except LF, which starts a new line.

## Verification

The 2026-10-30 shared-file target routes at **150.40 MHz** for the
**148.50 MHz** pixel clock, using seed 4, placement timing weight 30, and
timing-driven routing ripup. All mapped scene memories retain data-only lanes;
the single upstream font BRAM retains its audited three parity payload bits.
The current route is recorded in `fpga/build/scene-timing.log` after packing.
If a normal build's default seed misses timing, reroute its unchanged netlist:

```sh
python3 fpga/reseed.py 4 --timing-ripup --timing-weight 30
python3 fpga/reseed.py 4 --timing-ripup --timing-weight 30 --pack
```

This build was loaded into Basys 3 SRAM and checked through USER2 plus RYD2
UART diagnostics. Boot activated 480 events (4,800 event bytes), 64 palette
entries and 1,081 row pointers, with write checksum 543,368. An unchanged
refresh advanced generation 1→2 with identical scene-write counts/checksum.
A font-only update advanced 2→3 while preserving those counts; a scene-only
update advanced 3→4 and added exactly 4,800 event bytes, 64 palette entries,
and 1,081 row pointers, with the expected checksum delta. Restoring both
original assets completed at generation 6. Every observed snapshot was READY
with no load, producer, deadline, or scanout error. The FPGA kept running
through all uploads. Evidence is in fpgatool's
`build/raster-reload-hardware/verification.json` and `live-results.json`.

The shared-service regression in `test_scene_reload.py` runs both real client
FSMs and the arbiter against one deterministic file reader. It covers initial
boot, unchanged refreshes, font-only and scene-only replacements, and a corrupt
scene preflight that preserves the active scene. It checks RAM-write counts
and one aggregate completion per refresh. An exact-length regression rejects
unexpected trailing event bytes before scene RAM writes. The length check is
pipelined from the header's event count, avoiding a multiply/add/compare path
in the client FSM. A separate mailbox test holds BUSY
after the first client finishes and verifies that an eventual error does not
advance the successful-activation generation.

Fpgatool's `test_file_bus.py` checks priority, ownership, response routing, and
selection of both names/content IDs through the actual filesystem reader;
`test_file_reader.py` includes registered physical QSPI edge simulation.
Full raster timing and board evidence are separate from isolated block probes.

Run the shared reload regression in fpgatool's pinned simulation environment:

```sh
python3 -c "from compiler.tool import stage; stage('reload-tests')"
(cd ../fpgatool && ./test.sh discover \
  -s build/raster-engine-source/reload-tests/fpga \
  -t build/raster-engine-source/reload-tests -p test_scene_reload.py -v)
```

`asset_probe.py` isolates both real clients, their registered response ports,
and the shared file service at a 170 MHz target. Write checksums retain the
consumer data paths without instantiating renderer or asset BRAM. Like the
file-reader probe, it omits the existing startup initializer; the complete
application retains initialization and the resident host proxy.
The 2026-10-30 pin-constrained probe routes at **172.77 MHz** for its
**170.01 MHz** target with seed 4 and placement timing weight 30. It uses
2,167 LUT sites, 2,302 flip-flops, and no BRAM or DSP. Its frame-boundary stimulus
is registered before entering either consumer.

```sh
python3 -m unittest fpga.test_scene_compile fpga.test_font_v2.FontV2Tests fpga.test_image
bun test fpga/integration.test.js
python3 compiler/tool.py sim --dynamic scene --boot
python3 compiler/tool.py sim --dynamic scene --font PATH_TO_FONT.bin
```

With fpgatool's native Pypeline runtime/library/examples on `PYTHONPATH`:

```sh
PYPELINE_SIM_SOFT_OPS=none python3.13 -m unittest \
  fpga.test_scene_hardware.SceneHardwareTests \
  fpga.test_font_v2.FontV2HardwareTests -v
```

Native checks exercise all glyph rows, both banks/mirroring, gaps between
requests, readiness flushing, parser-driven replacement of the existing BRAM,
RECT/TEXT overlap, lane reuse, capacity/corruption, and UART diagnostics.
Host tests compare scene pixels against the existing independent text layout
engine supplied with the selected v2 data, and compare the decoder against
anana-regular's reference. HDL boot capture starts with both memories empty and
runs the real scene loader and RFV2 parser/write path. Captures validate pixels;
new physical routing and live-board programming require separate evidence.
Historical RY03 verification under `fpga/build/` does not validate this revision.

The 2026-10-28 implementation routes at **151.35 MHz** for the 148.5 MHz pixel
clock using seed 4, placement timing weight 30 and timing-driven routing ripup.
`reseed.py --pack` checks the mapped-source/FASM hashes, every routed clock and
the BRAM audit before accepting a bitstream. Boot HDL matches all 2,073,600
pixels; the eight-frame replacement capture is old, old, new, new, new, new,
new, new. The renderer sources match those captures after the top-level live
handoff/status registers were added. Native service tests cover idle ownership,
local-reload/BEGIN races, successful generation acknowledgement and failed
reload status. That historical validation did not include board programming.
Its artifact hashes and evidence are in `build/font-v2-verification.json`.
