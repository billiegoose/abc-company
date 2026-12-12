# Runtime RFV2 font: cold-load qualification

2026-11-30 — Basys 3, 1920×1080 at 60 Hz. This checkpoint is physically qualified. Hot font replacement is not implemented by this checkpoint.

## Build and recovery

- Build at revision `5174e17`: `./fpga build --target raster-engine-runtime-font` (seed 1). The existing embedded-font `raster-engine` target retains seed 4.
- Original qualified bitstream: `tools/fpgatool/build/basys3/runtime_font_cold_seed1_1796071141/raster-rounded-1080p60-basys3.bit`.
- Original file SHA-256: `87c21590dcdca65b1cf0bc3de6ce86e19afc11aa00b7ceaf8d2bfd4e1973ab40`.
- Qualified configuration payload SHA-256: `d988385989e71c3b38d0a9748fd2faefc71217cab3c5f2c0407def04b1352a8b`.
- Device: XC7A35T, IDCODE 0x0362D093; 2,192,118 bytes.
- Mapped route input SHA-256: `fb8b27ecd7b5bb5a66be486479c974b65f81b53b68e75a45a8fd3f925400056b`.
For the original file, verify the original file SHA-256. The cold-only target
was retired in the production consolidation. For a rebuild, use the command
at the revision above and compare its configuration payload SHA-256 with the
qualified payload digest. Hash from the configuration sync word
(`AA 99 55 66`, inclusive) through the end of the file to exclude the
packaging timestamp.

```sh
python3 - PATH_TO_BITSTREAM <<'PYTHON'
from hashlib import sha256
from pathlib import Path
import sys

data = Path(sys.argv[1]).read_bytes()
payload = data[data.index(bytes.fromhex("aa995566")):]
print(sha256(payload).hexdigest())
PYTHON
```

Keep the original image until a fresh rebuild matches and the result is
recorded under the [FPGA storage policy](../../tools/fpgatool/docs/storage-retention.md).
After the applicable hash check, use `./fpga load <bitstream> --board basys3`
for volatile configuration.

## Implementation and verification

The runtime build omits embedded scene and font contents. The RFV2 file is loaded through the named-file arbiter, validated, and converted into a single writable packed font RAM. Scene admission requires a ready font and a compatible layout for text-bearing scenes. Once online, the font is retained across scene reloads; a changed font file is not hot-activated by this cold-only implementation.

- Native runtime-font tests: initial loading, relocated tables and changed font data, invalid candidate protection, no-op loading. Run `cd projects/raster-engine && python3 scripts/test.py --hardware --native-test fpga.test_runtime_font.RuntimeFontTests`.
- Full HDL simulation: `tools/fpgatool/build/basys3/runtime_font_cold_hdl_1796068104/verified-frame.png`. All 2,073,600 RGB444 pixels matched. Both real asset loader FSMs and packed font RAM were simulated; physical flash transport and arbitration were replaced by synthetic file sources.
- Mapping audit: 9,014 LUTs including 112 identity hold-repair LUTs, 8,682 flip-flops, 20 RAMB36, 2 RAMB18, zero DSP. Font RAM is a zero-initialized 1024×36 RAMB36E1, one write port, two read ports, four active extra write lanes, seven used extra output lanes, no cascade. Other BRAM restrictions remain unchanged.
- Seed 4 failed renderer setup at 71.23 MHz; no hold violations. Seed 1 on the identical mapped netlist passed at 178.41 MHz pixel and 80.40 MHz renderer, against 148.5/74.25 MHz requirements, with zero hold violations. Final packing acceptance passed.
- Physical verification: volatile configuration loaded successfully after SHA-256 verification. User confirmed correct Breakout scene on cold boot and correct Amber Components scene after live scene upload.

## Next checkpoint

Stage candidate fonts in a separate packed BRAM. Preserve the active font during validation/conversion. Allow compatible replacement only during exclusive vertical-blank replay, and publish the new font configuration after the last write. Reject invalid candidates without interrupting the active scene. Incompatible layout changes require a coordinated scene/font transaction and are not covered by the cold checkpoint.
