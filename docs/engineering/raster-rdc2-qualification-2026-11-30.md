# RDC2 renderer qualification — 2026-11-30

## Status

Production scene-independent RDC2 firmware passes cold-load and distinct-scene live-replacement compiled HDL simulations. All five board checkpoints below pass synthesis, mapped memory audits, routing, setup and zero reported hold violations. All five checkpoints now pass physical qualification by user visual confirmation. RDC2 live firmware is running on Basys 3, with Amber Components active following a successful production HTTP upload. RDC2 is now the default editor/backend export format; the standalone backend retains explicit RDC1 compatibility.

## Format and geometry

- RDC2 uses 128-row profiles, four-bit deltas bounded by eight, 16 profile pairs and a 12-entry pending frontier.
- Curves: 4096 bytes at 0x1500; Unicode starts at 0x2500. Square profile pair occupies the first 256 zero bytes.
- Decoder mode is selected by firmware, not by file contents. Existing RD03 and RDC1 paths retain their original formats.
- Paint fixture changes only the viewport dimensions to 1920x1080; no shape scaling or radius clamping. Its maximum radius is 42, peak frontier nine, and geometry cost 240 clocks/row.

## Verification

- 12 host regression tests passed, including byte-exact original RDC1 export.
- 17 native memory/curve-verifier tests passed.
- Eight byte decoder tests and two real-arbiter file client tests passed.
- Static, writable boot, filesystem-backed curves and scene-independent cold-load Paint each matched 2,073,600 pixels in compiled HDL.
- Distinct-scene simulation: Paint and Amber Components, unchanged-digest control and four actual replacements, 24,414 exact ordered asset writes, 18 exact admitted frames, five black frames including initial startup, 47,692,800 checked active pixels, no faults.

## Preserved board checkpoints

All paths are relative to tools/fpgatool/build/basys3. Physical qualification results are recorded below.

### rdc2_paint_static_v1

- Bitstream: `rdc2_paint_static_v1/amber-components-scene-radii-1080p60-basys3.bit`
- SHA-256: `529423ecdd24728e6cefe6366b8cb091be77e950d62ebca746533835c0bc95e5`
- Resources: `{"dsp": 0, "flip_flops": 3096, "luts": 4422, "ramb18": 0, "ramb36": 9}`
- Clock timing: `{"clk_148p5": {"achieved": 181.9505157470703, "constraint": 148.50013732910156}, "clk_74p25": {"achieved": 85.71183776855469, "constraint": 74.25006866455078}}`

### rdc2_paint_boot_v1

- Bitstream: `rdc2_paint_boot_v1/amber-components-scene-radii-1080p60-basys3.bit`
- SHA-256: `94d17725254d1237313344636fe64c34362a31c4fc8f9d913f045bd479799a52`
- Resources: `{"dsp": 0, "flip_flops": 3177, "luts": 4476, "ramb18": 2, "ramb36": 9}`
- Clock timing: `{"clk_148p5": {"achieved": 196.7342071533203, "constraint": 148.50013732910156}, "clk_74p25": {"achieved": 82.46742248535156, "constraint": 74.25006866455078}}`

### rdc2_paint_flash_v1

- Bitstream: `rdc2_paint_flash_v1/amber-components-scene-radii-1080p60-basys3.bit`
- SHA-256: `6a25fb8f4777b9e3b8b167b11b43caca5fe64494697c6be2bb1a54adddad0618`
- Resources: `{"dsp": 0, "flip_flops": 5019, "luts": 6117, "ramb18": 1, "ramb36": 9}`
- Clock timing: `{"clk_148p5": {"achieved": 164.20361328125, "constraint": 148.50013732910156}, "clk_74p25": {"achieved": 91.44947052001953, "constraint": 74.25006866455078}}`

### rounded_rdc2_cold_v1

- Bitstream: `rounded_rdc2_cold_v1/raster-rounded-1080p60-basys3.bit`
- SHA-256: `dc2a35a7e0c0cb137dea2f07d93ed41a254b2cf6a66097641858529c004e416b`
- Resources: `{"dsp": 0, "flip_flops": 6898, "luts": 7443, "ramb18": 2, "ramb36": 12}`
- Clock timing: `{"clk_148p5": {"achieved": 159.9744110107422, "constraint": 148.50013732910156}, "clk_74p25": {"achieved": 98.38646697998047, "constraint": 74.25006866455078}, "fpga_rounded_top_service_scene_0clk_aeaa3141.fpgatool_board_basys3_live_flash_proxy_rounded_top_py_l148_c11_ec85.fpgatool_board_basys3_jtag_flash_live_command_live_flash_py_l42_c14_ec39.drck": {"achieved": 398.88311767578125, "constraint": 12}, "fpga_rounded_top_service_scene_0clk_aeaa3141.fpgatool_board_basys3_live_flash_proxy_rounded_top_py_l148_c11_ec85.fpgatool_board_basys3_jtag_flash_live_command_live_flash_py_l42_c14_ec39.update": {"achieved": 924.2144165039062, "constraint": 12}}`

### rounded_rdc2_live_v1

- Bitstream: `rounded_rdc2_live_v1/raster-rounded-1080p60-basys3.bit`
- SHA-256: `053682b9d876d045c761af0c9f0c26b335a0be99be6516c3bfbbabae1b2b89d1`
- Resources: `{"dsp": 0, "flip_flops": 6898, "luts": 7467, "ramb18": 2, "ramb36": 12}`
- Clock timing: `{"clk_148p5": {"achieved": 210.88148498535156, "constraint": 148.50013732910156}, "clk_74p25": {"achieved": 92.68699645996094, "constraint": 74.25006866455078}, "fpga_rounded_top_service_scene_0clk_aeaa3141.fpgatool_board_basys3_live_flash_proxy_rounded_top_py_l148_c11_ec85.fpgatool_board_basys3_jtag_flash_live_command_live_flash_py_l42_c14_ec39.drck": {"achieved": 351.2469482421875, "constraint": 12}, "fpga_rounded_top_service_scene_0clk_aeaa3141.fpgatool_board_basys3_live_flash_proxy_rounded_top_py_l148_c11_ec85.fpgatool_board_basys3_jtag_flash_live_command_live_flash_py_l42_c14_ec39.update": {"achieved": 1043.84130859375, "constraint": 12}}`
- Zero reported hold violations; physical qualification passed.

## Reproduction

From projects/raster-engine:

```sh
python3 -u experiments/amber-components/build.py simulate-file --rdc2 --scene paint --cold-only --output rounded_rdc2_paint_cold_recheck
python3 -u experiments/amber-components/build.py simulate-file --rdc2 --scene paint --distinct-cycle --output rounded_rdc2_distinct_recheck
python3 -u experiments/amber-components/build.py firmware --rdc2 --output rounded_rdc2_live_recheck --seed 4 --buffer-bram-inputs
```

## Remaining work

1. Completed: unrestricted RDC2 live firmware synthesis/routing, mapped memory audit and bitstream identity.
2. Completed with explicit user authorization: all five physical FPGA checkpoints.
3. User confirmed genuine monitor output at each checkpoint. Recovery image and previous active RDC1 scene preserved. No new deliberate physical fault-injection test performed.
4. Completed: production GUI/export/upload defaults to RDC2; explicit RDC1 compatibility remains in the standalone backend.

The existing production recovery image is `rounded_production_live_v1/raster-rounded-1080p60-basys3.bit`, SHA-256 `2a38d05dedbf7a7c66688025d5ae3e73a4f645cd88c521af605602cfc6e45d71`.

## Physical qualification log

- Checkpoint 1, `rdc2_paint_static_v1`: SHA-256 verified, volatile programming successful, user confirmed correct monitor output. PASS. Flash unchanged.
- Checkpoint 2, `rdc2_paint_boot_v1`: SHA-256 verified, volatile programming successful, user confirmed correct monitor output after exhaustive startup curve RAM verification. PASS. Flash unchanged.
- Checkpoint 3, `rdc2_paint_flash_v1`: archived previous active RDC1 scene; uploaded 9472-byte RDC2 fixture and independently verified every flash byte; SHA-256 verified before volatile programming. User confirmed correct Paint output. PASS.
- Checkpoint 4, `rounded_rdc2_cold_v1`: SHA-256 verified, volatile programming successful, user confirmed correct Paint output with all five asset memories populated from physical QSPI flash. PASS.
- Checkpoint 5, `rounded_rdc2_live_v1`: SHA-256 verified, volatile programming successful, user confirmed correct Paint cold-start output. Live replacement qualification in progress.
- Checkpoint 5 live transition Paint → Amber Components: verified 10940-byte RDC2 upload, reload acknowledged without FPGA reset, user confirmed correct monitor output. PASS.

- Checkpoint 5 live transition Amber Components → Paint: verified 9472-byte RDC2 upload, reload acknowledged without FPGA reset, user confirmed correct monitor output. PASS. All five physical checkpoints qualified.

## Production editor migration

- Production HTTP upload: actual editor API exported Amber Components as RDC2, 10,940 bytes, SHA-256 `69f2d7383b1caeaa3d4c053e4c1587cdf4529b04dd5b5325d0cdb40031b8053e`, identical to the physically qualified fixture. Flash commit and reload acknowledged without FPGA reset. This API invocation was not separately visually confirmed; the identical scene was visually confirmed earlier.
- Final regression run: 23 JavaScript tests passed; Python invocation ran 48 tests (38 passed, 10 skipped without native Pypeline); separate native memory, decoder and asset-client run passed all 27 tests. Paint editor export matches the qualified binary byte for byte.
