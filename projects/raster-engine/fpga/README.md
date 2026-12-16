# Production FPGA Raster Engine (RDC2)

The production editor uses Rounded Demand-driven Composition, version 2 (RDC2). The qualified Basys 3 firmware renders at 1920 × 1080, 60 Hz, with a constant RGB444 palette, runtime text composition and rounded endpoint geometry. See [the qualification checkpoints](../experiments/amber-components/README.md).

## Live scene upload

Open a 1920 × 1080 scene and click **Export .bin & upload FPGA** from Edit or Simulate. No engine selection or simulation is required. The current unsaved scene is snapshotted, its curve tables regenerated, and the result validated before hardware access. Unsupported canvas sizes and palette events disable the button and are rejected by the HTTP API and compiler. Additional geometry, text, memory and timing limits are enforced during compilation. In particular, RDC2 has a 127-pixel radius address limit, 16 top/bottom profile pairs including (0, 0), and four-bit curve deltas (at most eight pixels of horizontal movement per row) and a 12-entry pending frontier. These are independent constraints. The compiler must admit the complete scene; satisfying the radius address limit alone is insufficient.

The editor writes a unique downloadable RDC2 binary and uses the host-side
`program_assets.py` service to inspect, validate and publish the selected RFV2
font and scene. The firmware still looks up the font under its historical
`Anana-Regular-v2.bin` storage name, irrespective of the selected font's source
filename. Scene uploads use `rounded-scene.bin`. Both names are verified by
readback. The host holds the shared Basys 3 lease throughout the operation.
Hardware operations have a 180-second budget (including cleanup); the host
child has a 210-second timeout. Failed uploads retain the exported scene.

Before starting the editor, register its fixed backend application identity
`raster-engine` in APPLEPIE’s **Applications** section and confirm. Alternatively,
use an ordinary operator terminal at the workspace root:

```sh
./fpga lease register-app raster-engine
./fpga lease list-apps
```

The headless broker must be running and the operator must separately authorize
lab access. The backend automatically checks out and checks in for each complete
publication, without PGC or T3. The browser never receives a passkey. A busy or
queued upload reports contention without touching hardware; retry manually only
when the lab is available. A revoked registration must be explicitly registered
again by the operator. Uncertain cleanup retains the broker interlock. See
[registered application access](../../../platform/fpgatool/docs/applepie-lease.md#registered-local-applications).

A compatible font layout uses the resident reload mailbox. A different layout
requires an explicit confirmation in the editor before any asset writes. Configure
the server with `RASTER_RUNTIME_BITSTREAM` (absolute path to a qualified RDC2
runtime `.bit`) and `RASTER_RUNTIME_BITSTREAM_SHA256` (its recorded full-file
SHA-256). No automatic bitstream discovery or persistent configuration programming
is performed. The host checks the device ID, validates the pair and preflights both
append-only filesystem updates before programming. It then releases flash
ownership without requesting a hot reload and loads the verified bitstream into
volatile SRAM. VGA will briefly blank.

Interrupted publication is not an atomic two-file transaction. A shared
`~/.yardmaster/resources/abc-company/raster-font-recovery.json` marker prevents
subsequent hot uploads after interrupted cold publication. Recover by inspecting
the active named assets and explicitly authorizing publication of a complete
compatible pair followed by a cold restart. If the failed restart left USER2
unavailable, the confirmed recovery upload first verifies the configured runtime
bitstream and restores it to volatile SRAM after checking the device ID. This
initial boot may report an asset error if the staged pair is incomplete; the
restored bridge permits inspection and publication of the selected valid pair.
If the interrupted process instead left USER2 in GRANTED/BUSY, an explicitly
confirmed pending recovery under the exclusive board lease verifies the runtime
bitstream, waits for the SPI flash chip to finish any outstanding page program,
and sends RELEASE (never RELOAD) before obtaining a fresh grant. Ordinary
uploads refuse existing grants, even if cold restart was otherwise authorized.
A flash-ready or release timeout stops recovery without further writes or
reconfiguration and retains the marker for operator reconciliation.
The marker remains through that preliminary load and is removed only after
readback of both selected files and a subsequent successful cold boot (READY,
no BUSY/GRANTED/ERROR, initial generation 1). Without the marker and explicit
cold-restart authorization, an absent bridge is an error rather than permission
to load firmware. Do not erase the filesystem or clear the marker to bypass
recovery. If a stale board lease remains after process
termination, inspect its owner and confirm exclusive access before removing it.
The service never formats or erases flash. Journal slots and allocation space
are finite. Use `./setup` to install the host fpgatool Python environment.

For a CLI upload of a compiled scene, use `python3 compiler/backend.py program --scene
<scene.json>` (add `--allow-cold-restart` only after authorizing a cold restart and
configuring the verified bitstream).

The editor requires matching RDC2 firmware. Build the maintained architecture from the workspace root with `./fpga build-prod --target raster-engine/runtime`. Historical physical qualification applies only to the exact recorded artifact. The standalone backend accepts `--version 1` for explicit RDC1 compatibility with legacy firmware. Compatible-layout uploads do not change the FPGA configuration. See the [RDC2 qualification record](../../../docs/engineering/raster-rdc2-qualification-2026-11-30.md).

## Historical engineering targets

The following material describes older experimental hardware, not the active editor upload path. Their simulation/export tools and regression tests remain available; standalone board builds are retired. Do not load their firmware when using the production editor.

### Baked ROM X-program engine for Basys 3

The runtime **RECT + TEXT** target is documented in [SCENE.md](SCENE.md).
It uses the MFS1 files `Anana-Regular-v2.bin` and `scene.bin` rather than fixed addresses.
The shared addressed file service coordinates live font and scene reloads.
Its two-buffer scheduler is described in [PINGPONG.md](PINGPONG.md).
The baked Amber flash engine described below remains a separate target.

This folder contains the Pypeline implementation, binary compiler, simulator
controls and upload endpoint. The few changes outside it connect the controls
to the existing simulator and API. Hardware sources contain no Amber scene
data: the same bitstream reads any supported exported image at a fixed flash
address.

The first version displays **1920 × 1080 at 60 Hz**, with a constant 64-entry
RGB444 palette. The host bakes rectangles, hard rounded edges, Anana text,
clipping and overlaps into final visible runs. The FPGA executes those runs;
there is no runtime Y interpreter or text renderer. Other resolutions,
scanline palette changes and images exceeding 65,536 shared run records are
rejected before programming.

## Historical board implementation

The RX01 baked-ROM board producer is retired. Its original commands and source are preserved in Git history before task #89. For maintained hardware, build `raster-engine/runtime` from the workspace root; it uses RDC2 rather than RX01.

## Historical baked export

The standalone engineering command `python3 compiler/tool.py export` still exports RX01 for the old baked target. It is not used by the GUI or HTTP upload backend.

## Fixed flash ABI, version RX01

All multibyte values are little endian. Addresses below are physical flash
byte addresses, not FPGA process pointers.

| Address | File offset | Data |
| --- | --- | --- |
| `0x220000` | `0x0000` | Four 32-bit header words |
| `0x220100` | `0x0100` | 64 RGB444 palette values, two bytes each |
| `0x220200` | `0x0200` | 1,080 row starting addresses, two bytes each |
| **`0x221000`** | **`0x1000`** | **Linear X-program words, three bytes each** |

The four header words are magic `0x31305852` (bytes `RX01`),
`1920 | (1080 << 16)`, run count, and an unsigned 32-bit additive checksum.
The checksum is the sum of decoded palette values, row pointers and run
words, modulo 2^32; padding and the header are excluded. It detects accidental
corruption, not adversarial changes. fpgatool independently verifies the flash
write.

Each run word has `exclusive_end_x[16:6]` and `palette_index[5:0]`; all higher
bits are zero. It is stored in an 18-bit BRAM entry after loading. A row begins
at X=0, each following run begins at the preceding endpoint, and an endpoint
of 1920 terminates the row. Row pointers index run words, not bytes, and may
jump backward to share a complete row program. Palette, row and run offsets
are constants in `format.py`; the hardware does not depend on JSON or on any
host filesystem path.

## Hardware path

`top.py` generates a 148.5 MHz pixel clock from the board's 100 MHz oscillator.
The 100 MHz process contains only the MMCM clock generator. **SPI, the image
loader, every RAM write and read, and scanout share the 148.5 MHz clock.**
No image data or write enables cross clock domains, and no mailbox is needed.
The MMCM lock indication uses a two-register synchronizer. A single pixel-clock
register carries the loader output bundle into scanout, keeping checksum
validation off the scanout control path; this is ordinary pipelining, not CDC.

The inherited SPI transport is configured for fifteen pixel clocks per SCK
half period: **4.95 MHz SCK**. Startup and recovery delays are scaled to retain
the original physical timings, including 20 ms power-up and 100 us release
recovery. The slow transfer happens once at boot, not during video rendering.

`loader.py` checks header dimensions, count, palette and address ranges, run
fields and checksum while loading three memories. Word assembly, validation,
commit and the final checksum decision are staged. Display stays black until
loading succeeds and a frame boundary arrives. VGA sync continues while
loading or after an error. The center button requests a reload once the SPI
transport is idle.

`scanout.py` looks up the next row during horizontal blanking. It issues
sequential synchronous BRAM reads through an eight-entry run FIFO, with credits
covering both memory responses and queued records. A register separates the
large run memory's output from endpoint validation and FIFO writes. It stops offering records
at the row terminator and drains stale prefetched data before the next row.
The prefetcher checks endpoint range and ordering before consumption. The
consumer changes palette index when the beam reaches a run endpoint and
can consume one record every pixel clock. The selected index is registered
before palette lookup; active and sync follow the same two-clock pipeline.
Invalid endpoints or underruns blank the rest
of the row while timing continues.

The allocated run capacity is 65,536 × 18 logical bits, stored in parallel
8-bit, 8-bit and 2-bit RAM banks, each split into two 32K-entry halves to
avoid native 64K-depth cascades. The mapped banks use **36 BRAM blocks**;
the 2,048 × 16-bit row memory uses one more. The 64 × 12-bit palette is
small distributed RAM. No run payload uses BRAM parity pins. This reserves
capacity for scene changes; it is larger than Amber's actual payload.
There is no full-frame pixel buffer.

Diagnostics: LD0 = clock locked; LD11 = flash busy; LD12 = image ready;
LD13 = invalid image; LD14 = scanout fault detected. Other LEDs are zero.

## Validation

The original dual-clock version passed the HDL capture but produced missing
content on the physical board with LD0, LD12 and LD14 lit: clock lock and
loader success, plus a sticky scanout fault. Its bitstream, sources and report
are retained under ignored `fpga/build/dual-clock-debug/` for comparison.
The new version removes the image clock-domain crossing. Its final pin-constrained
route reached **159.49 MHz** for the required 148.5 MHz pixel clock. The updated
boot capture matches all **2,073,600** Amber pixels with no scanout fault.
Current build and programming results are recorded in `fpga/build/verification.json`.

```sh
python3 -m unittest fpga.test_image
bun test fpga/integration.test.js
python3 compiler/tool.py sim
```

The HDL capture harness uses the same exported binary and the same Pypeline
X interpreter, with initialized BRAM and an ideal pixel clock in place of
the board's boot-time SPI load and MMCM. It writes
`fpga/build/simulation.png`. This checks scanout separately from the physical
flash interface, then checks every captured RGB pixel against the binary.
Changes to both hardware source and image are included in the staged
entry point so fpgatool's simulation cache invalidates correctly.

Native hardware tests exercise the actual Pypeline loader and initially empty
scanout RAM on one clock, checksum rejection, one-pixel runs, row boundaries,
backward row-pointer jumps and palette/sync alignment. Run them with the
Pypeline runtime, compiler source and library on PYTHONPATH (as provided by
fpgatool's toolchain), using Python 3.13:

```sh
python3.13 -m unittest fpga.test_hardware -v
```

### Debug a board/capture mismatch

To reproduce the exact binary uploaded to the board, including its quantized
palette, run:

```sh
python3 compiler/tool.py sim --binary fpga/build/amber-components.bin
python3 compiler/tool.py sim --boot --binary fpga/build/amber-components.bin
```

The first command writes `fpga/build/simulation.png` using preinitialized
scanout RAM. The second writes `fpga/build/boot-simulation.png`: it starts
with empty scanout RAM, feeds the complete binary through the hardware loader
and exercises all RAM write ports before displaying.
Both commands compare every output pixel with the supplied binary. The boot
capture paints the output magenta if the loader or sticky scanout error fires,
so a fault before the captured frame also fails the pixel comparison.

The boot capture substitutes a fast byte ROM for the electrical SPI interface
and uses an ideal pixel clock in place of the MMCM. The loader and scanout
share that clock, matching the board architecture. Neither capture validates
physical MMCM behavior, routed timing, VGA voltage, or monitor compatibility.

### Read the first hardware fault over USB UART

The engine transmits repeating 115200-baud 8-N-1 diagnostic packets on the
Basys 3 USB UART. After [APPLEPIE checkout](../../../platform/fpgatool/docs/applepie-lease.md),
read them with:

```sh
python3 compiler/debug.py --port /dev/cu.usbserial-2101837357871 --binary fpga/build/amber-components.bin
```

The host prints JSON and saves `fpga/build/uart-diagnostics.json`. The first
fault remains latched until reload: reason (`empty_fifo`, `invalid_run`, or
`full_fifo`), beam X/Y, row being prefetched, run address/word, previous
endpoint, and outstanding-read credits. The reader compares an invalid run
with the word at that address in the exported binary. It also compares the
checksum and counts of writes presented to RAM with the expected image.
These counts validate the write stream, not independent BRAM readback.
The fault and UART paths are pipelined separately from video output.

### Physical bit-8 fault and data-lane workaround

The single-clock build still produced missing content and LD14. The UART
recorder isolated the first error while prefetching row 240: run address
10,625 read as 1,089 instead of 1,345 (XOR 0x100). That changed endpoint X=21
to X=17, below the preceding X=20, correctly triggering the row blanking guard.
All 64 palette, 1,080 row and 33,028 run writes were counted, and the write-stream
checksum matched the exported binary. The original capture is preserved in
`fpga/build/parity-fault-debug/uart-diagnostics.json`.

The original 18-bit memory mapped to 9-bit physical BRAM ports, with logical
bit 8 on a parity lane. The replacement uses 8/8/2-bit banks so every payload
bit uses a data lane. It preserves the flash ABI, reserved bit, capacity,
one-cycle RAM latency and one-run-per-clock throughput. The exact underlying
OpenXC7 parity-path defect has not been isolated; this design avoids that path.
`tool.py` checks the actual mapped netlist for dynamic parity inputs,
consumers of parity outputs, and native cascade connections before accepting
a build or programming it.


The data-only bank build passes final timing at **159.49 MHz** and its full
boot capture matches all 2,073,600 pixels. On the physical board, the temporary
SRAM-loaded build reports image ready, the correct 64/1,080/33,028 write counts,
matching checksum 1,950,245,796, and **no scanout fault**. This removes the
previously observed invalid run. See `fpga/build/uart-sram-verification.json`.


The corrected engine has also been programmed persistently. A fresh five-second
UART check after reconfiguration returned image ready, matching checksum and
write counts, and no load or scanout fault. The exact binary is unchanged.
See `fpga/build/uart-diagnostics.json` and `fpga/build/verification.json`.

The user also visually confirmed that the corrected persistent build displays
the expected Amber image, with the missing content and black streaks gone.


## Seamless RDC2 replacement

The maintained Basys 3 firmware uses ordinary RAM staging and single-bank VBI commit. Build the canonical target below. The previous flash-copy variant, which could interrupt a visible frame, is retired as a board producer. See the [historical qualification and handoff record](../../../docs/engineering/raster-staged-vbi-qualification-2026-11-30.md) for the architecture and exact tested artifact.

## Production build

Use `./fpga build --target raster-engine` from the workspace root. The maintained source overlay is in `projects/raster-engine/firmware/`, and the implementation profile is in `nix/targets/raster-engine/runtime/default.nix`. The production build does not require a scene fixture.

Scenes are loaded and hot-replaced from the filesystem. The current qualified firmware still embeds its RFV2 font during elaboration; restoring runtime font loading is the next hardware milestone. Shared default font exports live in `projects/font/exports/`.

### HTTP upload trust boundary

Programming requests must carry an exact trusted Host and Origin and use
`application/json`. The default listener is loopback-only; its actual bound
port determines the permitted local authorities. A reverse proxy such as
Tailscale Serve must set `RASTER_PUBLIC_ORIGIN` to its exact external HTTP(S)
origin (no path, query or credentials). The proxy may retain its configured
public Host or rewrite it to an allowed local Host. Untrusted Host headers,
missing or opaque programming origins, and arbitrary forwarded headers cannot
authorize publication. This check prevents browser-origin attacks; it does not
authenticate arbitrary HTTP clients. Only expose the editor through a trusted
access-controlled network or proxy.
