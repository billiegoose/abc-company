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

## Anana Regular Small

Generated from `../sources/anana/Anana Regular Small.aseprite` using `.venv/bin/python export_small.py` in the font project. The RFV2 binary, TTF, WOFF2, CSS and coverage manifest preserve the native 21-pixel artwork cell. The compiler uses spacing 3, kerning slack 2 and widened pairs. The public character repertoire matches Anana Regular.

Scene text uses native line heights of 32, 21 and 16 pixels for Anana Regular, Anana Regular Small and ChiKareGo2 respectively, without extra leading. These host-side metrics do not alter the RFV2 wire format; decoded glyph storage still has 32 rows. Recompile scenes when changing fonts or their metrics. Previously compiled ChiKareGo2 scenes retain their old line placement even though their font layout signature is unchanged.
