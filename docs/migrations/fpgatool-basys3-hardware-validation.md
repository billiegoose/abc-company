# fpgatool Basys 3 hardware validation checklist

Recovered on 2026-11-01 from the prior PGC conversation and its
[shared checklist](https://chatgpt.com/library/share/libfile_ce8dd33a9fdc8191b3bf48f38ec19325?account_id=personal).
The observations below are the prior agent's report, not new physical tests.
Build notes have been updated after the source fixes; physical checkboxes are unchanged.
See [the build investigation](fpgatool-demo-build-investigation.md) for compiler
causes, timing limitations, and the scope of independent verification.

Based on the prior agent's November 1, 2026 testing of the Digilent Basys 3.

- [x] = Physically tested, with expected behavior observed.
- [ ] = Not yet functionally validated.

**Summary:** 25 demos and diagnostic programs; 15 bitstreams physically loaded; **11 functionally validated**.

## LEDs and peripherals

- [x] `examples/blink.py` — LED visibly cycled off → on → off.
- [x] `examples/led_chaser.py` — LED movement and seven-segment changes observed.
- [x] `examples/uart_echo.py` — Successfully echoed `ANANA!` byte-for-byte.
- [x] `examples/mouse_demo.py` — Cursor movement and click-color changes confirmed.
- [x] `examples/kitchen_sink_demo.py` — 1080p display working; UART echo verified.

## VGA test patterns

- [x] `examples/vga_test_bars.py` — 640×480; stable monitor output.
- [x] `examples/vga_800_600_test_bars.py` — 800×600; stable monitor output.
- [x] `examples/vga_1280_720_test_bars.py` — 1280×720; stable monitor output.
- [x] `examples/vga_1920_1080_test_bars.py` — 1920×1080; all seven expected colors visible.

Note: The lower-resolution patterns were overexposed in the camera images, so their exact color accuracy wasn't fully verified.

## VGA UART and fonts

- [x] `examples/vga_uart_1920_1080_demo.py` — UART text visibly rendered on monitor.
- [x] `examples/vga_uart_1920_1080_aa_demo.py` — Antialiased text visibly rendered.
- [ ] `examples/vga_uart_1920_1080_font_v2_demo.py` — Parser fixed; rebuilt with the existing corrected-timing recipe, final route passing at 155.01 MHz against 148.5 MHz. Not loaded.
- [ ] `examples/font_v2_file_reader_probe.py` — Rebuilt with `--comb`; final route passes at 191.98 MHz against 170.01 MHz. Not physically retested.

### Simulation capture harnesses

These are intended for simulation rather than direct hardware validation.

- [ ] `examples/vga_uart_1920_1080_capture.py`
- [ ] `examples/vga_uart_1920_1080_aa_capture.py`
- [ ] `examples/vga_uart_1920_1080_font_v2_capture.py`

## Flash memory

### Physically loaded, functional verification incomplete

- [ ] `examples/flash_spi_read.py` — Loaded; seven-segment activity observed, but actual read data not verified.
- [ ] `examples/flash_dspi_read.py` — Loaded; seven-segment activity observed, but actual read data not verified.
- [ ] `examples/flash_spi_write.py` — Loaded; initial display observed, but no write/persistence test performed.

### Not loaded

- [ ] `examples/flash_qspi_read.py` — Reset-argument regression fixed; rebuilt with final timing passing at 139.20 MHz against 100 MHz. Not physically tested.
- [ ] `examples/flash_qspi_write.py` — Reset-argument regression fixed; rebuilt with final timing passing at 149.57 MHz against 100 MHz. Not physically tested.

## Filesystem and diagnostic probes

- [ ] `examples/mini_filesystem_demo.py` — Record-validation path pipelined; rebuilt with final timing passing at 116.47 MHz against 100 MHz. Not physically tested.
- [ ] `examples/mini_filesystem_spi_probe.py` — Builds successfully; not physically tested.
- [ ] `examples/mini_filesystem_spi_engine_probe.py` — Builds successfully; not physically tested.
- [ ] `examples/file_bus_probe.py` — Loaded; status LED activity observed, but file operations not verified. *(Untracked in the original sibling checkout; tracked in this monorepo.)*

---

## Validation totals

| Status | Count |
|---|---:|
|  Physically validated | 11 |
| Loaded, behavior unverified | 4 |
| Not physically loaded | 7 |
| Simulation capture harnesses | 3 |
| **Total** | **25** |

The next physical checks are the SPI/DSPI readers (verify the exact displayed bytes), followed by the rebuilt QSPI and font examples. All five formerly blocked demos now build with passing final routed timing; these software results do not change their physical checkboxes.

**Important:** All five flash examples remain unchecked for full functional validation. We haven't performed a destructive flash write or erase during this validation session.
