# fpgatool — ANANA FPGA engineering

This is the ANANA workspace's opinionated FPGA build and programming tool, not
an independently packaged, board-agnostic product. It owns the host CLI,
build/simulation orchestration, examples, and regression tests. Reusable hardware and Basys 3 board support live in `hardware/`; pinned compiler inputs live in `toolchains/fpgatool/`. We retain useful reusable modules without promising
unverified boards, backends, or public extension interfaces.

For board access, see [Headless FPGA checkout](docs/applepie-lease.md).

FPGA implementation uses the root typed Nix graph exclusively, with pinned PipelineC/OpenXC7 and explicitly enrolled private Vivado backends under Podman;
programming stays on the host so USB/JTAG passthrough is not part of the build
contract. Existing toolchain pins and flash safety boundaries are unchanged.

Before disk-intensive builds, setup or cleanup, follow the [shared FPGA storage
and retention policy](docs/storage-retention.md). The current 20 GB host free-space reserve and automatic exclusive build lock
apply across all worktrees; the former fixed aggregate retention cap is disabled.

## Flash-memory demos

The five `examples/flash-{spi-read,spi-write,dspi-read,qspi-read,qspi-write}` targets use the staged Nix/OpenXC7 implementation graph by default. Named aliases and direct paths to the corresponding bundled Python examples select the same graph; there is no alternative build engine. The target owns its implementation profile and does not support Vivado.

For example, `./fpga build --target examples/flash-spi-read` builds the accepted bitstream, and `./fpga qualify --target examples/flash-spi-read` runs software qualification. Neither command programs the board. Physical flash qualification remains subject to the separate [flash safety procedure](docs/flash-qualification.md).

## Interactive Nix development (Intel macOS)

```sh
./fpga build .#packages.x86_64-linux.examples--blink--elaborate
./fpga build .#checks.x86_64-linux.blink-elaboration
```

The developer command automatically handles free-space monitoring, exact
missing-input transport, Linux realization and host artifact export. It accepts
tracked working-tree edits and does not produce a qualified release. For the
existing named release workflow, use `./fpga build-prod --target ID`
with its normal clean-source and capacity requirements. Existing `fpga build
SOURCE` and `fpga build --target ID` invocations retain their old semantics.
See [interactive Nix development](docs/nix-developer.md) for bounds, examples,
logs, recovery and the qualification boundary.

## Pre-placement structural diagnostics

Substantial FPGA changes must follow the [incremental hardware qualification
and ticket checklist](docs/incremental-hardware-qualification.md), including
full-capacity mapping and structural/budget review before dependent work.

```sh
./fpga build .#packages.x86_64-linux.examples--blink--map
./fpga analyze /path/to/exported/netlist.json --text --limit 10
```

`analyze` reads existing mapped XC7 JSON, ranks logic depth, cone size and
fanout risks by clock domain, and defaults to machine-readable JSON. It is
advisory, not static timing analysis or qualification. It never invokes the
compiler, router or lab broker. See [structural analysis and retrospective
results](docs/netlist-structural-analysis.md).

## Quick start

From the `abc-company` repository root:

```sh
./setup
./fpga test
./fpga build examples/blink.py
./fpga sim examples/vga_test_bars.py --no-open
```

The `fpga` launcher resolves to `platform/fpgatool/fpgatool.sh` and works from
other directories as well. It resolves relative paths against the caller's
working directory first, then this tool's directory for built-in examples and
outputs. Registered sources select the canonical target. Unregistered sources anywhere in the repository require an [explicit development module](docs/nix-development-recipes.md).

The remaining examples in this engineering manual use project-local paths.
To run them verbatim, start with `cd platform/fpgatool` from the repository root.
The project-local `./fpgatool.sh` remains available for compatibility, and a
bare invocation prints usage without touching hardware.

Build and immediately run a design with:

```sh
./fpgatool.sh run examples/blink.py
```

The default board is `basys3`; spell it out with `--board basys3` when useful.
`load` writes a bitstream to **volatile SRAM** and disappears when the FPGA loses
power. `program` writes a bitstream to the board's persistent flash using
`openFPGALoader -f`, so it survives power cycling.

Ordinary implementation builds are offline and reuse the provisioned pinned Nix store in `fpgatool-nix`. Missing inputs fail closed. Native test setup may acquire a pinned compiler checkout; perform provisioning separately under the shared capacity procedure.

## Development environment and tests

Run `.venv/bin/python scripts/setup-dev.py` after creating or recreating the
virtual environment. It fetches the pinned PipelineC checkout if needed, prepares
the compatibility patches, and registers the runtime in that virtual environment.
Plain `.venv/bin/python` and IDEs using this interpreter can then import `pypeline`
from any working directory without setting `PYTHONPATH` or activating a shell.
Run setup again after changing the toolchain pin or patches; unchanged setup is
cached. The pinned checkout itself stays read-only.

From the repository root, `./fpga test` runs the complete Python and Node.js
regression suites. For focused Python tests, run the project-local launcher:

```sh
./test.sh
./test.sh discover -s tests -p 'test_mini_filesystem*.py' -v
./test.sh discover -s tests -p 'test_live_jtag_vhdl.py' -v
```

The launcher refreshes the local runtime registration automatically, then runs
tests in the pinned Podman/Nix simulation environment, which supplies Pypeline's
compiler dependencies and GHDL. Missing runtime dependencies fail the launcher
before test discovery. The first run may download Nix dependencies; later runs
reuse `fpgatool-nix`. No FPGA is needed. Direct host `unittest` commands also find
Pypeline after setup, but GHDL and compiler dependencies come from the test launcher.
Native tests use the simulator's typed arithmetic mode for speed. To exercise
the arithmetic operators' per-bit implementations as well, use
`PYPELINE_SIM_SOFT_OPS=all ./test.sh`.
The browser visualizer has a separate Node test suite:
`node --test ../../platform/filesystem_visualizer/filesystem.test.mjs`.

Run `./fpga --help` from the repository root for the command index. Each
command has its own help and accepts only its applicable options, for example:

```sh
./fpga build --help
./fpga sim --help
./fpga program-data --help
./fpga qualify-physical --help
./fpga lease checkout --help
./fpga storage preflight --help
```

Put options after the command (or after the action for `lease` and `storage`).
Use either a source path or `--target ID` with `build`, not both. Commands
requiring an input file or target reject a missing input before doing work.

Commands are deliberately literal:

```sh
./fpgatool.sh build examples/blink.py
./fpgatool.sh load PATH_TO_ACCEPTED_BITSTREAM
./fpgatool.sh run examples/blink.py
./fpgatool.sh program PATH_TO_ACCEPTED_BITSTREAM
./fpgatool.sh program-data assets.bin
./fpgatool.sh program-data assets.bin --offset 0x230000
./fpgatool.sh program-data assets.bin --offset 0x230000 --live
./fpgatool.sh program-data assets.bin --live --reload
./fpgatool.sh program-file notes.txt --name notes.txt
./fpgatool.sh doctor
./fpgatool.sh shell
```

- `build`: design source -> `.bit`
- `load`: existing `.bit` -> volatile FPGA SRAM
- `run`: build a design source, then load it into volatile SRAM
- `program`: existing `.bit` -> persistent board flash
- `program-data`: raw binary -> verified user-data area in configuration flash; defaults to `0x220000` on Basys 3. `--live` uses a resident JTAG flash bridge without resetting the FPGA. Add `--reload` to request the running design's data validation/activation hook.
- `program-file`: append an immutable content-addressed blob with a mutable filename to the Basys 3 mini-filesystem through the resident JTAG bridge. An erased index initializes automatically. `--format-filesystem` resets only the index sector, discarding filename records while preserving blob bytes. See [mini-filesystem setup, layout, and safety](docs/mini-filesystem.md).

`program` intentionally requires an already-built `.bit` file so a persistent flash
write is always an explicit operation. `doctor` and `shell` do not require a source.

On Basys 3, the XC7A35T full configuration payload is fixed at `0x21728c` bytes.
The flash programmer erases through the containing 64 KiB block, so fpgatool reserves
`0x000000..0x21ffff` for FPGA configuration and treats `0x220000..0x3fffff`
as user data. `program-data` refuses writes below `0x220000` or past the 4 MiB end
of flash, passes the raw file to openFPGALoader with an explicit offset, and enables
readback verification. Writes may erase whole 64 KiB blocks touched by the requested
range, so unrelated data sharing those blocks should be packed together.
Live writes accept any nonempty binary and any permitted user-data address.
They check board flash limits and verify bytes by reading them back. Asset
formats, memory capacities and activation timing belong to the running design.
`--live` alone releases flash after writing; `--live --reload` also requests the
design's reload hook and waits for READY and an incremented generation counter.
That hook knows its own storage layout: the mailbox does not send an asset type,
address or length. A compatible resident bridge is required. The board profile
selects the cable/FPGA transport; the current implementation supports Digilent
Artix-7 with a six-bit JTAG instruction register. See the
[resident protocol and hardware integration guide](docs/live-flash.md) when adding
it to another design. The reusable `fpgatool_board.basys3.live_flash.proxy()`
bundles the bridge and ownership handshake, accepts MISO, and returns the
selected QSPI bus. The top level drives the pins; each application supplies its
own data loader and activation policy.
Normal builds keep the underlying Nix/PipelineC/programmer output quiet and save it
as `build.log`, `load.log`, or `program.log` beside the design output. Pass
`--verbose` (or `-v`) to stream the full tool output directly to the terminal.

## VGA simulation

Launch a live VGA monitor with no FPGA attached:

```sh
./fpgatool.sh sim examples/vga_test_bars.py
```

The default backend generates the design's as-written VHDL, optimizes it with
GHDL/Yosys, and runs the resulting hardware model with Verilator. The bundled
MIT-licensed [vga-monitor-sim](https://github.com/DFiantWorks/vga-monitor-sim)
receiver reconstructs images from the actual Basys 3 RGB and sync outputs and
opens an ffplay window. Simulation continues until you close the window (or
press **Q**, **Escape**, or **Ctrl+C**). The 640×480 test design runs at about
5 frames per second on the development machine. This is simulated hardware
speed, independent of the VGA timing's nominal refresh rate.

The first launch compiles the model; unchanged designs reuse a cached binary.
Changes to local Python sources, compiler patches, toolchain pins, monitor code,
or host compiler versions invalidate the cache. The CLI resolves the immutable
elaboration through the provisioned Podman/Nix environment, including warm runs;
host dependencies are Python 3.11+, Git, Verilator, a C++ compiler, and Make.
HDL elaboration uses the pinned Nix simulation compiler and a reusable immutable
stage. It needs the provisioned Linux Nix environment; no separate compiler
checkout or FPGA bitstream build is used. Interactive display and native host
compilation remain on the host. The registered UART fixture can also run wholly
inside Nix:

```sh
./fpga build .#checks.x86_64-linux.uart-text-hdl-capture
./fpga qualify --target tests/uart-text-capture
./fpga sim examples/vga_uart_1920_1080_capture.py --no-open --frames 4 \
  --uart-file platform/fpgatool/assets/anana-readme-example.txt --uart-baud 115200
```

The fixture checks four complete frames against a blank no-UART control using
a positive pixel difference, not exact text rendering. Board implementation
and physical qualification are not applicable. See the
[simulation engineering record](../../docs/engineering/nix-simulation-2026-12-11.md).

Live viewing also requires ffplay (included with FFmpeg). On macOS:

```sh
brew install verilator ffmpeg
```

Save screenshots without opening a window, or limit a live run:

```sh
./fpgatool.sh sim examples/vga_test_bars.py --no-open --screenshot build/bars.png
./fpgatool.sh sim examples/vga_test_bars.py --no-open --frames 2
./fpgatool.sh sim examples/vga_test_bars.py --frames 60
```

`--no-open` captures one frame by default. `--frames N` stops after N received
frames; `--cycles N` limits input clock cycles and fails if the requested capture
cannot finish. RGB444 expands to RGB888 (`channel * 17`). The latest frame and
capture metadata are saved in `build/basys3/<design>/sim/frame.png` and
`capture.json`; headless runs also save numbered frames. `--screenshot PATH`
saves the last frame there when the run ends. Receiver and viewer diagnostics
are in the same directory; compilation logs are in `.fpgatool/cache/hdl-sim/`.

The compiled backend currently supports a single input clock and the upstream
monitor's standard 640×480, 800×600, 1024×768, 1280×960, and 1920×1080 timings. External
inputs default to zero; Python simulation hooks do not execute in the compiled
model. Designs using MMCM primitives, multiple clocks, or other VGA timings can
use the native Python backend:

```sh
./fpgatool.sh sim examples/vga_800_600_test_bars.py --sim-backend python
./fpgatool.sh sim examples/vga_1280_720_test_bars.py --sim-backend python
./fpgatool.sh sim examples/vga_1920_1080_test_bars.py --sim-backend python
```

The Python backend opens a browser monitor and captures one frame by default,
then stays open until Ctrl+C. It can take several minutes for a 640×480 capture.
It needs only Python, Git, and `patch`, and supports ideal MMCM clock/lock models
and design simulation hooks. `--vga-mode` is available for this backend when
timing cannot be discovered from `make_vga_timing`. Both paths follow explicit
registers rather than synthesis-selected pipeline placement; neither models
analog VGA or clock jitter.

For Python image comparisons, `simulation.vga.VgaMonitor.sample(r, g, b, hs, vs)`
accepts one sample per pixel clock and returns a complete `Frame`. `Frame.rgb`
is a row-major RGB byte buffer; `Frame.pixel(x, y)` and `Frame.save(path)` provide
pixel access and dependency-free PNG export.

### Historical UART font experiments

The standalone binary, antialiased and RFV2 UART-to-VGA board demos were retired on 2026-12-12. Their reusable font and UART components, simulation capture sources and historical engineering results remain available. The maintained hardware renderer is `raster-engine/runtime`; use the root `./fpga targets --check` to inspect supported targets.

For the legacy UART text simulation:

```sh
./fpgatool.sh sim examples/vga_uart_1920_1080_capture.py --no-open \
  --uart-file assets/anana-readme-example.txt --frames 3 \
  --screenshot build/vga_uart_readme_1080.png
```

See [font-v2 renderer notes](docs/font-v2-renderer.md) and [font-v2 module history](docs/font-v2-module.md) for the original experiments and qualification evidence. Historical board build commands are not supported entrypoints.

## Example structure

Top-level `examples/*.py` files are complete board-facing designs: they own `@MAIN` entry points and physical board interfaces. Reusable, board-agnostic hardware functions live under `../../hardware/python/hardware/` and contain neither `@MAIN` declarations nor `board.*` imports. The composed `kitchen-sink` target combines independently synthesized user I/O, UART and video components.

The kitchen-sink demo outputs 1920x1080 at 60 Hz using the same 148.5 MHz
MMCM chain as the standalone 1080p example. Video and PS/2 run in that pixel
domain; buttons, LEDs, seven-segment display, and UART remain at 100 MHz.
`make_ps2_mouse(clock_mhz, frame_width, frame_height)` scales the protocol
timeouts and mouse bounds, while `make_mouse_cursor(spec)` renders across the
full frame. The standalone mouse demo retains its 100 MHz, 640x480 defaults.
The cursor renderer has two pipeline stages that delay RGB and sync together;
debounced button levels are registered before driving the chaser logic.

All VGA test-bar examples use the same `hardware.vga_test_bars` factory:

```python
vga_timing = make_vga_timing(spec)
test_bars = make_vga_test_bars(spec)  # spec: VgaTimingSpec
```

Call `test_bars(sig)` on the timing generator's output. The factory derives
frame dimensions and constant bar thresholds from `spec`; every mode uses the
same corner markers, edge ticks, and center X spanning a square to reveal
aspect-ratio distortion. The seven bars differ in
width by at most one pixel, with blanking rendered black and sync passed through.

### 800x600 VGA test bars

```sh
./fpgatool.sh build examples/vga_800_600_test_bars.py
```

This example uses Pypeline's `VGA_800_600` timing preset: a 40 MHz pixel clock
and 1056x628 total pixels, giving approximately 60.32 Hz refresh. A single
`MmcmStage(8, 1, 20)` generates 40 MHz from the board's 100 MHz oscillator
with an 800 MHz VCO. The pixel domain waits for synchronized MMCM lock before
advancing its timing counters, using the same clock interface as the 1080p example.

### 1280x720 VGA test bars

```sh
./fpgatool.sh build examples/vga_1280_720_test_bars.py
```

This example uses Pypeline's `VGA_1280_720` timing preset: 1280x720 at
60 Hz, with 1650x750 total pixels and a 74.25 MHz pixel clock. Two integer
MMCM stages generate the pixel clock from the Basys 3's 100 MHz oscillator:
100 -> 135 -> 74.25 MHz, using `MmcmStage(27, 4, 5)` followed by
`MmcmStage(11, 2, 10)`. The rendering, clock-lock synchronization, and VGA
pin mapping are shared with the 1080p example.

### 1920x1080 VGA test bars

```sh
./fpgatool.sh build examples/vga_1920_1080_test_bars.py
```

This Pypeline design runs at 148.5 MHz for 1920x1080 at 60 Hz (2200x1125 total
pixels). `@MAIN(148.5)` declares a clock domain; it does not synthesize a clock
from the board oscillator. The example configures and calls its clock generator from
a 100 MHz MAIN and wires its output using Pypeline's `make_clock()` declaration:

```python
_pixel_clock_generator = make_mmcm_clock(100.0, MmcmStage(27, 4, 5), MmcmStage(11, 2, 5))
pixel_clock: Wire[uint1_t] = make_clock(_pixel_clock_generator.output_mhz)
pixel_locked: AsyncWire[uint1_t]

@MAIN(100.0)
def vga_pixel_clock():
    signals = _pixel_clock_generator(0)
    pixel_clock = signals.clock
    pixel_locked = signals.locked
```

The pixel MAIN calls `synchronize_clock_lock(pixel_locked)` before advancing
its timing counters. `AsyncWire` explicitly permits the asynchronous connection;
the synchronizer provides asynchronous clear and a two-edge release in the pixel
domain. `AsyncWire` itself inserts no synchronization.

`../../hardware/python/hardware/xilinx7_clock.py` provides the reusable `make_mmcm_clock()`
factory and `MmcmStage` configuration. The example supplies the
hardware-verified integer chain: 100 MHz × 27 / 4 / 5 = 135 MHz, then 135 MHz ×
11 / 2 / 5 = 148.5 MHz. The VCOs run at 675 and 742.5 MHz, and the second MMCM
waits for the first to lock. Configuration checks target Artix-7 -1 limits;
fractional counters and analog clock/lock simulation are not provided. The
input frequency supplied to the factory must match its calling MAIN's clock.
The ratios follow the [7-series clocking guide](https://www.amd.com/content/dam/xilinx/support/documents/user_guides/ug472_7Series_Clocking.pdf).

Vendor HDL is confined to ordinary `vhdl()` hardware functions. The design no
longer rewrites generated VHDL or changes the compiler's pin-constraint setting.
A small compiler compatibility patch exposes PipelineC's existing asynchronous
wire support as `AsyncWire` and accepts clock primitives that have no interior
timing paths. The build applies it to disposable module copies, leaving the
pinned checkout unchanged. Existing nextpnr MMCM patches are unchanged.

The build also applies `pipelinec-timing-snapshot-memory.patch` to its disposable
`AUTO_PIPELINE.py` copy. It makes Python deep copies use `TimingParams`' existing
copy method, so timing snapshots retain independent pipeline choices while
sharing the compiled logic graph. This avoids duplicating that large graph
after a successful timing check, which can exhaust an 8 GiB build VM.

The resulting bitstream is `build/basys3/vga_1920_1080_test_bars/vga_1920_1080_test_bars.bit`.
Both the original final-hook implementation (saved in commit `d0739af`) and the
native clock abstraction have been hardware-verified on Basys 3. Building does
not program the board.

## Basys 3 peripheral coverage

The Basys 3 support is intentionally built out as small, composable Pypeline modules so
examples can double as reference designs for individual board features.

| Feature | Status / notes |
| --- | --- |
| 100 MHz oscillator | Supported; most examples use it directly. The 1920x1080 VGA example derives a 148.5 MHz pixel clock using two MMCMs. |
| 16 slide switches | Supported. |
| 16 user LEDs | Supported. |
| 5 pushbuttons | Supported. |
| 4-digit seven-segment display | Supported, including multiplexed scanning in `examples/led_chaser.py`. |
| 12-bit VGA output | Supported; `examples/vga_test_bars.py` provides the hardware-verified 640x480 bars/geometry diagnostic, while `examples/mouse_demo.py` exercises the PS/2 mouse cursor independently. |
| USB-UART bridge | Supported at 115200 baud by the reusable UART transport example. |
| USB HID mouse through the PIC24 PS/2 bridge | Supported, including three buttons and IntelliMouse wheel negotiation. |
| USB HID keyboard through the PIC24 PS/2 bridge | Deferred. The bridge recognized tested keyboards at attach time but did not forward keypress scan codes; see the investigation note below. |
| 32-Mbit QSPI configuration flash | SPI, dual-output SPI, and QSPI transports live in `../../hardware/python/hardware/SPI.py`, `DSPI.py`, and `QSPI.py`, with shared protocol constants in `flash.py`. The example matrix makes the bus-width progression explicit: `flash_spi_read.py` and `flash_spi_write.py` use ordinary 1-1-1 SPI, `flash_dspi_read.py` uses 1-1-2 Dual Output Read, and `flash_qspi_read.py` plus `flash_qspi_write.py` use 1-1-4 reads and quad page program. Quad reads/writes and persistence are hardware-verified on Basys 3. |
| Digital Pmod connectors | Planned; deliberately left out of the built-in-peripheral pass. |

### Flash examples

The flash examples intentionally keep the application behavior parallel so the transport differences are easy to compare:

- `examples/flash_spi_read.py` — single-bit SPI reads.
- `examples/flash_spi_write.py` — single-bit SPI read/erase/program persistence.
- `examples/flash_dspi_read.py` — Dual Output Read (`0x3B`): command/address remain serial and payload data arrives two bits per clock. Program operations on this transport remain ordinary serial SPI, so there is no redundant `flash_dspi_write.py` demo.
- `examples/flash_qspi_read.py` — Quad Output Read (`0x6B`), four payload bits per clock.
- `examples/flash_qspi_write.py` — quad reads plus Quad Page Program (`0x32`).

The three read demos consume the same raw text directly from the reserved flash sector. The first erased `0xFF` byte marks end-of-text; no image header or preprocessing utility is required. ASCII lower-case is rendered as upper-case on the seven-segment display, while tabs/newlines render as spaces.

### Flash persistent-number demo

Build either persistent-number demo without accessing the physical board:

```sh
./fpgatool.sh build examples/flash_spi_write.py
./fpgatool.sh build examples/flash_qspi_write.py
```

Building and software testing do not program physical flash. Both demos use the shared seven-segment glyph decoder, digit scanner, and Basys 3 display driver; the digits remain disabled until the initial record read completes.

Physical qualification is a separate, explicitly authorized operation. Persistent programming replaces the configuration image, and pressing BTNC erases the entire final 64 KiB sector (`0x3f0000`–`0x3fffff`) before writing the four-byte record. Preserve any existing data there first and do not exercise either write-capable firmware without authorization covering its effects. QSPI initialization may also update the flash configuration register to enable quad access.

After the board boots, BTNU increments the four-digit decimal value, BTND decrements it, and BTNC saves it to the final 64 KiB flash block (not reserved by MFS1; audit and explicit authorization required). The buttons use the shared synchronized/debounced `../../hardware/python/hardware/buttons.py` input block. LD15 means QUAD mode is enabled, LD12 proves a four-lane read payload has occurred, LD10 proves a four-lane page-program payload has occurred, LD14 means a valid checked record is present, LD13 reports a save/readback error, and LD11 is flash busy.

Persistence was previously hardware-verified on Basys 3. For a separately authorized physical qualification of the refactored demos, choose a recognizable number, press BTNC, wait for LD11 to turn off, check that LD13 is off and LD14 is on, and then power-cycle the board without running `fpgatool program` again. The same number should be restored at boot. Cold-boot recovery and QSPI transactions are centralized in `../../hardware/python/hardware/QSPI.py`; the demo keeps only its small application-specific record state machine.

### Flash read demos

The SPI, DSPI, and QSPI read demos all display four characters at a time from raw text stored at flash offset `0x3e0000`. Program an ordinary text file directly; `program-data` erases the touched 64 KiB flash block, so the erased `0xFF` byte immediately after the file naturally terminates the document:

```sh
./fpgatool.sh program-data book.txt --offset 0x3e0000
```

Then build/load any of `examples/flash_spi_read.py`, `examples/flash_dspi_read.py`, or `examples/flash_qspi_read.py` to compare 1-bit, 2-bit, and 4-bit payload reads over the same content. Text may be at most 65,535 bytes so one erased terminator byte remains in the reserved sector.
| XADC / analog Pmod connector | Planned. |
| JTAG user logic | Optional future infrastructure. The physical JTAG port is primarily for configuration/debug, but 7-series `BSCANE2` can expose USER scan chains to fabric for a private host<->FPGA control/debug channel. |
| USB thumb-drive programming | Board configuration facility handled by the PIC24, not a normal user-fabric mass-storage peripheral. |

### Keyboard investigation (deferred)

The Basys 3 USB-HID connector is mediated by the board's PIC24, which translates supported USB mice/keyboards into PS/2-style `PS2Clk`/`PS2Data` signals for the FPGA. Keyboard support was investigated in September 2026 and deliberately tabled after the bridge failed to forward keypress traffic from the keyboards available for testing.

What was verified:

- The existing mouse path remains hardware-proven, including buttons and IntelliMouse wheel negotiation.
- A ZSA Moonlander produced idle-high PS/2 clock/data but no FPGA-visible traffic when keys were pressed.
- A Microsoft USB keyboard produced a valid `0xAA` PS/2 BAT/self-test byte on reconnect, proving that the PIC24 recognized the device and that the FPGA receiver could decode a real keyboard frame. However, pressing keys produced **zero PS/2 clock edges and zero PS/2 data transitions** at the FPGA pins.
- Sending PS/2 `F4` (Enable Scanning) to that Microsoft keyboard received the expected `0xFA` acknowledgement, but still produced no subsequent keypress scan codes.
- Digilent's official Basys 3 Keyboard Demo (Vivado 2018.2 release `v2018.2-3`) was loaded as an independent A/B test. It also produced no keyboard output with the same Microsoft keyboard. Digilent's reference receiver is passive and expects the PIC24 bridge to emit scan codes directly.

The practical conclusion is that this was not shown to be a Pypeline/fpgatool receiver bug. Future keyboard work should start with a known-compatible, simple USB HID boot keyboard and the passive receive model used by Digilent's reference design, rather than restoring the abandoned dynamic mouse/keyboard detector experiment.

Suggested remaining Basys 3 work, in order:

1. Add dual- and quad-SPI data paths to the generic flash controller and measure the throughput improvement over the currently hardware-proven single-SPI path.
2. Pmod helpers and representative common Pmod peripherals.
3. XADC support.
4. Optional `BSCANE2` JTAG-user bridge for a low-speed debug/control channel that leaves UART free for the application.

With the generic flash API now in place, the next flash-specific goal is dual/quad transfer support; the remaining board work is mostly expansion/debug I/O. Keyboard support is tabled pending a known-compatible USB HID keyboard or a better understanding of the PIC24 bridge's compatibility limits.

## Boundaries

- `fpgatool.py`: host orchestration only; Python standard library.
- `../../hardware/boards/basys3/board.nix`: authoritative typed board/backend/programmer facts; the host CLI evaluates the pinned Nix module locally and read-only.
- `../../toolchains/fpgatool/toolchain/flake.nix`: reproducible synthesis dependencies.
- `../../nix/packages/`: authoritative staged implementation graph; the host adapters execute and verify its artifacts.
- `openFPGALoader`: native host programmer; never runs in the container.

PipelineC and OpenXC7 are pinned independently. See `../../toolchains/fpgatool/toolchain.lock.toml`.

This intentionally starts with one proven implementation per boundary rather than
pretending untested boards and synthesis backends are supported. More board
profiles and programmers can be added without changing the one-command UX.

## Maintained hardware targets

The explicit registry in `../../nix/targets/default.nix` is authoritative; see the [current target catalog](../../docs/targets.md). See the [versioned target recipe contract](docs/target-recipes.md) for the schema, preparation trust boundary, acceptance gates and physical test requirements.

From the workspace root, build the production 1080p60 raster-engine for Basys 3:

```sh
./fpga build --target raster-engine
```

The target owns its implementation recipe, including seed 4, the corrected timing database and audited BRAM input buffering. Each invocation creates a fresh attempt directory and retains its staged sources, implementation logs, netlists, timing reports and bitstream. Building does not program the board. Ordinary source-file builds remain supported.

### Named builds

Use `./fpga targets`, `./fpga describe raster-engine`, and
`./fpga build --target raster-engine` from the repository root. Named builds
write unique attempt directories and [machine-readable manifests](docs/build-attempts.md).
Registered source commands select the same named graph; unregistered sources require a typed development recipe.

### Named qualification

See [named target qualification](docs/qualification.md) for exact-artifact software/HDL checks, separately authorized physical tests, and target-local durable qualification records.
