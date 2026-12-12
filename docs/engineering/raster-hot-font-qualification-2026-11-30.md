# Layout-compatible runtime RFV2 hot replacement

Physically qualified on Basys 3 at 1920×1080, 60 Hz, November 30, 2026.

## Build and recovery

- Build at revision `6190ab6`: `./fpga build --target raster-engine-hot-font` (seed 4).
- Original qualified bitstream: `tools/fpgatool/build/basys3/runtime_font_hot_seed4_1796077707/raster-rounded-1080p60-basys3.bit`.
- Original file SHA-256: `fe7ffd97a150e25850027291e5ac90970ae3ea44c2d4757274da50c413225a4f`.
- Qualified configuration payload SHA-256: `3ebe78d464d2bee92c7a658eb55d7eafdef1f7455efbe4187265898476657dec`.
- Route input SHA-256: `e0213f3c36422e3677907bbc0decbe47f2d17dd9c737630522c6513fa79f1e8d`.
- Seed 1 failed pixel setup. Seed 4 on the identical netlist passed at 183.722 MHz pixel and 84.581 MHz renderer, zero hold violations. Final packing and XC7A35T IDCODE checks passed.
- Resources: 9127 LUTs, 8931 FFs, 21 RAMB36, 2 RAMB18, zero DSPs.

## Architecture

The candidate RFV2 font is loaded, validated and packed in isolated staging BRAM. An independent publication controller maintains active configuration and layout, rejects incompatible candidates, withdraws the shared frame lease at the retirement window, and copies all 1024 words into active font BRAM under exclusive ownership. Configuration is published after the final write. Invalid replay responses fail closed. Unchanged file contents require no font replay.

## Verification

- Four isolated publication-controller tests passed, including incompatible layout rejection, wrong response address and missing response.
- Cold boot HDL: `runtime_font_hot_cold_hdl_1796073474`, all 2073600 pixels exact.
- Hot reload HDL: `runtime_font_hot_reload_hdl_1796074432`, 39398400 verified pixels, 17 exact admitted frames, two startup black frames, no interruption after initial admission. Three publications and 3072 exact ordered packed writes including boot. Two unchanged controls generated zero writes and zero lease withdrawals. Both actual replacements used one exclusive lease cycle each. Unchanged scene memories were not rewritten.
- HDL uses synthetic file sources instead of the physical flash transport and arbiter.
- Physical: qualified bitstream loaded into volatile SRAM. Temporary RFV2 artwork with layout signature 0x89e0a996 uploaded live under Anana-Regular-v2.bin. User confirmed all text became vertical stripes. Original font uploaded through the same interface, and user confirmed normal text restored. Both reloads acknowledged without FPGA reset.
- Original RFV2 SHA-256: `5e3dc345ca95d66afc41e7dd3926359390842d6821d07fbedb11b7c09d7fd446`.
- Test RFV2 SHA-256: `cc6a52ac1db7058b85983d52cba8fd2b4f8441174578d4fc8f3d42ddccfdbd5f`.

## Remaining scope

Physical observation confirms both font changes, but does not independently measure every intervening frame; uninterrupted pixel-exact transitions are established by HDL simulation. Layout-changing hot replacement requires coordinated scene/font publication and is not qualified by this checkpoint.

## Canonical target consolidation

The maintained command is now `./fpga build --target raster-engine`. The intermediate named targets have been retired. The flattened production source reproduces the physically qualified mapped netlist, FASM, frames and configuration payload exactly.

For the original image, verify the original file SHA-256. For a rebuilt image, verify the qualified configuration payload SHA-256 using the [payload hash procedure](raster-runtime-font-qualification-2026-11-30.md#build-and-recovery). The production consolidation at revision `0d9643c` recorded an exact payload match. The original generated outputs are eligible for coordinated retirement under the [FPGA storage policy](../../tools/fpgatool/docs/storage-retention.md).

See the [December 1 qualification closeout](raster-runtime-assets-closeout-2026-12-01.md) for the independent artifact identity checks, retained evidence, and subsequent combined-architecture qualification.
