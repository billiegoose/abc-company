# Production raster-engine firmware

The hardware source overlay in `fpga/` is the qualified Basys 3 1080p60 implementation. It is applied after staging the common raster-engine Python sources, preserving the elaborated `fpga.*` module identities.

Build from the workspace root with:

```sh
./fpga build --target raster-engine
```

This is the sole maintained raster-engine build target. It uses placement seed 4 and the implementation profile in `toolchains/fpgatool/toolchain/raster-engine/`.

Both RDC2 scenes and RFV2 fonts are loaded from the named-file filesystem at runtime. No scene or font content is embedded in the bitstream. Separate staging memories permit validated replacements during vertical blanking without interrupting visible frames. Hot font replacements must preserve the active layout signature; coordinated layout-changing scene/font transactions are not yet supported.

The production top is directly maintained in `fpga/rounded_top.py`. Historical Amber Components experiments retain their own legacy top and optional VBI transformation for regression comparisons; neither is used by the maintained build target.

See `docs/engineering/raster-hot-font-qualification-2026-11-30.md` in the workspace root for the physical qualification record.
