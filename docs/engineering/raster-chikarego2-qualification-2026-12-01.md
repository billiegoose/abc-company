# ChiKareGo2 scene font qualification — task 32

**Result: PASS.** Physical Basys 3 VGA specimen confirmed by the operator on December 1, 2026 (local time).

The operator authorized physical verification and subsequently instructed us to leave the ChiKareGo2 specimen running. No restoration writes were performed. The exclusive board lease covered inspection, publication, volatile restart, visual confirmation and final readback. No camera, sector erase or persistent configuration programming was used.

## Exact specimen and runtime

- Scene: `projects/raster-engine/scenes/chikarego2-specimen.json`.
- Device: XC7A35T, IDCODE `0x0362d093`.
- Bitstream: `/Users/billie/code/billiegoose/abc-company/tools/fpgatool/build/basys3/raster_engine_20261130_234213_8a5aff77/raster-rounded-1080p60-basys3.bit`.
- Full bitstream SHA-256: `e1169b1b8af2c5043f336c51baf77381eaaf78f7ed97074381bebe7db0fff687`.
- Original layout: `0x89e0a996`; specimen layout: `0x5afe51b5`.
- Original mailbox: `0x503f1`; cold boot: `0x10001`; final: `0x103f1`.
- Journal next slot: 57 initially, 59 finally. Exactly the planned two named-file updates were verified across the full 65,536-byte index.

| Evidence | Bytes | SHA-256 |
| --- | ---: | --- |
| `expected-restored-index.bin` | 65536 | `c4044b628a2190ddde3dbd73e40dd6b0d382def71f1333d83b7b9db7d6ad0bae` |
| `expected-specimen-index.bin` | 65536 | `73bfce8b50bc5b29622eb53c3782b44bee4ac6c83a34b814c7ceaad8b437b81a` |
| `original-font.bin` | 4256 | `5e3dc345ca95d66afc41e7dd3926359390842d6821d07fbedb11b7c09d7fd446` |
| `original-index.bin` | 65536 | `55a7a86d67623743bc2ca49360c6fc79dad221208b61d139320e9aa39d92a2b7` |
| `original-scene.bin` | 10940 | `69f2d7383b1caeaa3d4c053e4c1587cdf4529b04dd5b5325d0cdb40031b8053e` |
| `specimen-font.bin` | 4256 | `ee1970210ac41372f9c7411a7a51ae73551ec985f44f7680f0c389e4b1947d0b` |
| `specimen-scene.bin` | 11220 | `771eccde9cfb163b3867a54f67f6c9c65a055c148afacdc8c4943ae2f10f197b` |

The final index matched `expected-specimen-index.bin` byte-for-byte. Both selected named assets matched their compiled source bytes. Original named-file bytes and the planned restoration index are retained in the evidence directory below; the restoration index is a plan, not an observed final state.

## Operator observation

After successful programming and readback, the operator visually confirmed the displayed specimen: “neato! it looks great.” The operator then said “its fine to leave it running”. This is human visual acceptance, not an instrumented exact-pixel or seamless-transition claim.

## Final state and retained evidence

The qualified runtime is running in volatile SRAM with ChiKareGo2 and the specimen scene persisted in MFS1 under `Anana-Regular-v2.bin` and `rounded-scene.bin`. The mailbox is ready with generation 1, no busy/grant/error, and no recovery marker. Any future restoration requires a new authorized board lease.

Evidence directory (retain original snapshots, programming logs and manifests): `/Users/billie/.t3/worktrees/abc-company/yardmaster-abc-company--3977a17c2991c2bf/projects/raster-engine/fpga/build/task32-physical-20261202T032317Z`.

Software regression before physical qualification: 143 JavaScript and 96 Python tests passed. The physical detection check exposed OpenFPGALoader omission of a leading zero in IDCODE output; fixed in `b4d227f` and all 11 targeted publication tests reran successfully.
