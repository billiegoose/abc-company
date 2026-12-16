# Entrant BRAM physical reproducer

This standalone experiment isolates the 512 x 56-bit writable entrant memory used by the raster engine. It runs at the Basys 3 native 100 MHz clock, without filesystem, scene decoder, MMCM, rasterizer, or clock-domain crossing. The probe writes every address, verifies every address, then repeats with complemented data. No failure is silently retried.

Run `python3 projects/raster-engine/experiments/entrant-bram-probe/build.py --variant wide --output <unique_directory> --seed 1` from the repository root. The variants are `wide`, `bytes`, and `split`. Every build must pass the mapping, setup, hold, and device checks before volatile programming.

## Physical observations (2026-11-29)

| Variant | Physical mapping | Result | Bitstream SHA-256 |
|---|---|---|---|
| wide | 1 RAMB36E1 SDP x72 | B000, first-address data mismatch | b6c4c6028c6ce793ba811876fd6aabd54e67e4d1b70525b701b20d1a28c3da87 |
| bytes | 1 RAMB36E1 SDP x72 | E0AA, byte-zero mismatch | b147a6f2ea75e0951ead257698739b621f29f6fa67c58d02b6d44a908323f9e4 |
| split | 2 RAMB18E1 SDP x36 | 600D, both full-depth passes | e2c73ade775dde2178048b51679e23392b7fb7ef9ec92b486a1c3eee9e7d3a85 |

The split topology uses a 32-bit low bank and 24-bit high bank, no parity payload, and the same total block-memory capacity. The evidence isolates a failure of the tested wide writable implementation, not necessarily defective physical SRAM cells. The underlying configuration or datapath defect remains unknown. The byte diagnostic reports the first mismatching byte and actual value, not its address.

Display codes: 600D is success; Bxxx is a data mismatch (including pass and address); Cxxx is response-valid mismatch; Dxxx is response-address mismatch; Exxx in the byte variant identifies the byte and observed value.

## Stage 8 qualified renderer

The production RDC1 loader populated the split entrant banks and verified every physical slot against an independent baked reference before admitting rendering. All 19 native tests passed; compiled HDL matched all 2,073,600 RGB444 pixels. Both banks mapped to zero-initialized RAMB18E1 primitives. Total utilization was 6815 LUTs, 6459 FF, 10 RAMB36 and 4 RAMB18.

Routing seed 4 with `--tmg-ripup` added to the generated route script passed at 182.748535 MHz pixel Fmax and 75.551529 MHz renderer Fmax, with zero hold violations. The identical mapped netlist SHA-256 was `ad096498a31c96f5324b386759eb3fecece2a9689ff223d8b4666f55e96dfeeb`. The route used the pinned nextpnr revision 93b4a52731d006e1504fd6a455a5d820820e080f. The packed bitstream is `platform/fpgatool/build/basys3/amber_flash_entrants_split_v1_seed4_ripup/amber-components-scene-radii-1080p60-basys3.bit`, SHA-256 `6999d9de7c24b2ce5a1189f7b80bc7f8cc241388648e55656c7b5ece7b8edc9b`. The physical fault display remained blank and the operator confirmed correct monitor rendering. Combined loading and live reload remain separate qualification stages.
