# UART font renderer qualification

> Historical engineering record. All four standalone board targets are retired; the commands, timing results and physical protocols below describe the original experiments, not supported current target IDs. Maintained font hardware is `raster-engine/runtime`.

Four independent Basys 3 candidate targets preserve the 1920×1080 UART renderer variants. All use explicit registers and a 148.5 MHz pixel/rendering clock; the separate 74.25 MHz raster-engine producer is not part of these demos.

| Target | Font layout | Timing database | Route seed |
| --- | --- | --- | --- |
| `fpgatool/uart-font-binary` | Embedded legacy binary row dictionary | Pinned default | 1 |
| `fpgatool/uart-font-aa` | Embedded legacy four-level antialiased rows | Pinned default | 1 |
| `fpgatool/uart-font-rfv2` | Indexed RFV2 fixture, 1024 × 32 logical font RAM | RFV2 corrected | 1 |
| `fpgatool/uart-font-rfv2-packed` | Same RFV2 fixture, repacked into 1024 × 36 logical font RAM | RFV2 corrected | 2 |

The RFV2 corrected timing database and audit are retained per attempt. The mapping gate distinguishes standard and packed logical data widths and requires one physical 36-bit font BRAM, including connected parity lanes for the packed variant. No raster-engine BRAM input buffering transform is implied. Setup and zero modeled hold violations are required, not vendor timing signoff. See [font-v2-renderer.md](font-v2-renderer.md) for the historical timing-model corrections and seed evidence.

Run `./fpga describe TARGET` and `./fpga qualify --target TARGET --capacity-owner-sha256 DIGEST` from the workspace root under the shared build capacity procedure. Each recipe selects a reviewed native suite with explicit expected test identities. A successful software qualification does not authorize hardware or imply physical qualification.

The checked-in 45-byte `assets/uart-font-qualification.txt` contains ASCII digits, backspace editing, lowercase letters, triangles and an unsupported square. Send it once following authorized volatile configuration at 115200 baud, 8-N-1. Host transmission and lack of unexpected response are automated checks, not proof of device reception. RFV2 additionally requires READY and exact readback of the latest indexed `Anana-Regular-v2.bin` font fixture (4256 bytes), with temporary USER1 ownership released without reload. This preflight uses only flash read transactions and volatile BEGIN/RELEASE commands. RFV2 boot may conditionally set the quad-enable configuration bit and requires its own explicit register authorization; no asset writes or erases are authorized.

The human operator must inspect the actual monitor and seven-segment display (2D0A, decimal point off), confirming the recipe-specific glyph appearance, edits, stable resolution and no visible underflow. RFV2 additionally requires ready/error LED observations. Never substitute a historical screenshot or a different bitstream for this observation. Record discrepancies rather than silently accepting them. Qualify and promote exact clean-source attempts; protect their complete implementation, behavioral and physical evidence under the shared retention policy.

Exploratory evidence on 2026-12-02: legacy binary seed 1 reproduced 158.679779 MHz with zero modeled hold violations, 1064 LUTs, 746 FFs, three RAMB36 and no DSPs; all 29 native checks passed. This dirty-source attempt is diagnostic only and is not a physical baseline.

Standard RFV2 seed recovery (2026-12-02): the historical seed 2 missed the final pixel-clock constraint at 135.48 MHz in the current pinned split flow. All 51 native tests passed. A diagnostic reroute of the identical mapped netlist (SHA-256 `276308b7b975cacbaa0ac11bf8873f17b095c8c587a9dfdd6a2f9195cd5a067d`) with seed 1 passed full route acceptance at 151.837234 MHz, including zero modeled hold violations, both 12 MHz JTAG constraints, sequential clock coverage and the expected 32-bit logical font RAM mapping. The regenerated corrected timing database matched the historical SHA-256 `dd034a9146c3721b5db2c9487566bf3dba36337282f15491974c3b1a8d8be937`. Select seed 1 explicitly for standard RFV2; retain seed 2 independently for packed RFV2. The diagnostic reroute itself is not a qualified bitstream.

The exact exported Anana Regular RFV2 fixture (SHA-256 `5e3dc345ca95d66afc41e7dd3926359390842d6821d07fbedb11b7c09d7fd446`) maps lowercase a, b, c to glyphs 66, 67, 68; U+25A1 is absent and uses glyph 0. Both runtime RFV2 variants displayed this coverage. The embedded 85-glyph reference and legacy ROMs are distinct from this 88-glyph runtime asset. See the [physical closeout](../../../docs/engineering/uart-font-qualification-2026-12-02.md).
