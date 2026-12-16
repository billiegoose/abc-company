# FPGA build entrypoint inventory

Historical inventory as of 2026-11-29. The standalone filesystem SPI, file-bus, shared-RAM and four UART font board experiments listed below were retired on 2026-12-12. Use `./fpga targets --check` for the maintained registry. The RFV2 file-reader source remains a compiler regression fixture. This is a source inventory, not a claim of current timing closure or hardware qualification. All paths in the tables are relative to `platform/fpgatool/`.

## Board build entrypoints (25)

All target the Basys 3. Each is a top-level Python source containing one or more `@MAIN` declarations. The source stem is the proposed initial target name; implementation recipes and qualification status will be established separately.

### Basic peripherals (6)

| Source | Purpose |
| --- | --- |
| `examples/blink.py` | LED blink |
| `examples/led_chaser.py` | LEDs and seven-segment display |
| `examples/uart_echo.py` | UART loopback |
| `examples/mouse_demo.py` | PS/2 mouse and cursor |
| `--target kitchen-sink` | Composed peripheral and VGA demo |
| `examples/fault_reporter_demo.py` | Sticky fault reporting and seven-segment diagnostics |

### VGA test patterns (4)

| Source | Purpose |
| --- | --- |
| `examples/vga_test_bars.py` | 640 x 480 test pattern; `examples/vga-480p-bars` |
| `examples/vga_800_600_test_bars.py` | 800 x 600 test pattern; `examples/vga-600p-bars` |
| `examples/vga_1280_720_test_bars.py` | 1280 x 720 test pattern; `examples/vga-720p-bars` |
| `examples/vga_1920_1080_test_bars.py` | 1920 x 1080 test pattern; `examples/vga-1080p-bars` |

### UART text rendering (4)

| Source | Purpose |
| --- | --- |
| `examples/vga_uart_1920_1080_demo.py` | Legacy binary font renderer |
| `examples/vga_uart_1920_1080_aa_demo.py` | Legacy anti-aliased font renderer |
| `examples/vga_uart_1920_1080_font_v2_demo.py` | RFV2 font renderer |
| `examples/vga_uart_1920_1080_font_v2_packed.py` | Packed RFV2 font renderer |

### Flash memory (5)

| Source | Purpose |
| --- | --- |
| `examples/flash_spi_read.py` | SPI flash reading |
| `examples/flash_spi_write.py` | SPI flash programming |
| `examples/flash_dspi_read.py` | Dual-output flash reading |
| `examples/flash_qspi_read.py` | Quad-output flash reading |
| `examples/flash_qspi_write.py` | Quad flash reading and programming |

There is no separate DSPI write demo: the DSPI transport uses ordinary serial SPI for program operations. Building these targets does not program or modify physical flash. Hardware execution and destructive tests require separate explicit authorization.

### Filesystem and diagnostic probes (6)

| Source | Purpose |
| --- | --- |
| `examples/mini_filesystem_demo.py` (retired) | Historical named flash filesystem and UART shell |
| `examples/mini_filesystem_spi_probe.py` | Filesystem SPI diagnostic |
| `examples/mini_filesystem_spi_engine_probe.py` | Filesystem SPI engine diagnostic |
| `examples/file_bus_probe.py` | Shared file-bus reader/arbiter |
| `examples/font_v2_file_reader_probe.py` | RFV2 file reader |
| `examples/shared_ram_clock_probe.py` | Shared RAM clock-domain diagnostic |

## Simulation-only entrypoints (3)

These contain `@MAIN` declarations but supply simulation-specific clock or input behavior. Register them as simulation harnesses, not as board bitstream targets.

| Source | Corresponding design |
| --- | --- |
| `examples/vga_uart_1920_1080_capture.py` | Legacy binary UART renderer |
| `examples/vga_uart_1920_1080_aa_capture.py` | Legacy anti-aliased UART renderer |
| `examples/vga_uart_1920_1080_font_v2_capture.py` | RFV2 UART renderer |

## Inventory boundary

- Include every top-level `examples/*.py` file containing `@MAIN` exactly once in the inventory.
- Exclude nested reusable modules in `../../hardware/python/hardware/` and `../../hardware/boards/basys3/python/fpgatool_board/`, non-Python assets, generated sources and ignored build trees.
- `fault_reporter_demo.py` is currently untracked in the working tree. It is included as a candidate; it must be checked in before becoming a reproducible target. Several flash examples also have existing uncommitted changes. This inventory does not change those files.
- The older [hardware validation checklist](../../../docs/migrations/fpgatool-basys3-hardware-validation.md) lists 25 programs total (22 board designs and three simulation harnesses). The current inventory adds the packed RFV2 renderer, shared RAM clock probe and fault reporter demo.
- Separate project-specific entrypoints exist in Raster Engine (`projects/raster-engine/compiler/tool.py`, `compiler/demand_tool.py`, `experiments/amber-components/build.py`, `experiments/entrant-bram-probe/build.py`) and Asgard (`projects/asgard/scripts/boards/red2_basys3/prepare.py`, `red2_standalone/prepare.py`, and experimental builders). These are outside this initial standalone example matrix and will need separate inventories of their configurations.

## Next step

For each board entrypoint, recover the intended synthesis mode, timing model, placement/routing settings and qualification requirements. Record the resulting recipe in the future target registry. Unknown parameters remain unknown until established by source, historical evidence or fresh qualification; do not declare an untested default qualified.

See the [reproducible build proposal](../../../docs/plans/2026-11-29-reproducible-fpga-builds.md).
