# Published font assets

These checked-in exports are the shared default font assets for ANANA consumers.

- `Anana-Regular-v2.bin`: RFV2 image, unchanged from the qualified raster-engine build.
- `Anana-Regular.ttf`, `Anana-Regular.woff2`: browser-preview variants with the private U+E000 missing-glyph alias.
- `supported-characters.txt`: public character repertoire, excluding the private alias.
- `anana-regular.css`: stylesheet with content-versioned font URLs.

The source artwork and generators live in the parent project. Standard generated font exports are in `../dist/`. The raster-engine `fonts/` path is a compatibility link to this directory, not another copy.

The current raster-engine FPGA build embeds the RFV2 asset during elaboration. Runtime font loading is a separate hardware milestone; the renderer's intended interface is RFV2, not a particular typeface.
