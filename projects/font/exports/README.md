# Published font assets

These checked-in exports are the shared default font assets for ANANA consumers.

- `Anana-Regular-v2.bin`: RFV2 image, unchanged from the qualified raster-engine build.
- `Anana-Regular.ttf`, `Anana-Regular.woff2`: browser-preview variants with the private U+E000 missing-glyph alias.
- `supported-characters.txt`: public character repertoire, excluding the private alias.
- `anana-regular.css`: stylesheet with content-versioned font URLs.

The source artwork and generators live in the parent project. Standard generated font exports are in `../dist/`. The raster-engine `fonts/` path is a compatibility link to this directory, not another copy.

The maintained raster-engine firmware loads its RFV2 asset from the named-file filesystem at runtime. Anana remains the default; a different layout requires a matching scene and a cold start, not an independent live font replacement.

## Alternate font: ChiKareGo2 RFV2

- `ChiKareGo2-RFV2-v2.bin`: production packed-profile RFV2 image.
- `ChiKareGo2-RFV2.ttf`, `ChiKareGo2-RFV2.woff2`: matching browser outlines and advances, including the private U+E000 fallback alias.
- `chikarego2-rfv2.css`: alternate browser family and class.
- `chikarego2-supported-characters.txt`: exact public repertoire.

See [source attribution and usage](../sources/chikarego2/README.md). Regenerate offline with `python import_chikarego2.py` from the font project in its pinned dependency environment. The original Anana assets are not modified.
