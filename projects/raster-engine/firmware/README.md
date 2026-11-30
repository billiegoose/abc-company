# Production raster-engine firmware

The hardware source overlay in `fpga/` is the qualified 1080p60 implementation. It is applied after staging the common raster-engine Python sources, preserving the elaborated `fpga.*` module identities. `stage_vbi_commit.py` specializes the shared top for staged RDC2 replacement during vertical blank.

Build from the workspace root with `./fpga build --target raster-engine`. The implementation profile is owned by `tools/fpgatool/toolchain/raster-engine/`. The historical experiment driver also consumes these sources; it does not own the production firmware.

The current firmware loads scenes at runtime but embeds the default RFV2 font during elaboration. Runtime font loading is the next hardware milestone.
