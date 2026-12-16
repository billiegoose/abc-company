# Font project organization (#110)

The foundry owns editable artwork under `projects/font/sources`, publication
commands under `scripts`, published assets under `exports`, and retained design
references and previews under `references` and `previews`. Generated `dist`
outputs remain disposable. Legacy artwork paths are symlinks, and the original
publication commands remain compatibility entry points.

The glyph primitives no longer depend on generation or web-font export.
`src.font` retains the rendering and glyph API; preparation and web encoding
import the lower-level `src.glyphs` module instead. A regression test checks
all relative imports in `src` for cycles and verifies the compatibility APIs.

Raster migration #109 independently retains the `fonts` symlink and the
legacy generator imports. Flash Atlas continues to resolve its WOFF2 to the
canonical export. No published asset bytes, FPGA input manifests, hardware
modules or compiler pins were changed.

## Software verification

- Existing font suite: 93 tests passed; four additional architecture and
  compatibility tests passed.
- Legacy and canonical artwork paths: all 88 loaded glyphs, dimensions,
  bitmap bytes and fixed advances agree.
- FPGA font-source discovery: three tests passed; both UART generator CLI
  entry points resolve.
- Flash Atlas: 12 tests passed.
- Raster JavaScript: 146 passed, one failed; Raster Python: 104 tests ran,
  with five failures and five errors. An isolated archive of baseline
  `70798446` reproduced exactly the same failing cases. These concern
  existing Amber scene expectations and rounded-format regressions, not
  the font relocation. No new failing cases were observed.
- No physical board operations or bitstream qualification were performed.

The root test launcher initially required its separate fpgatool environment;
font tests were therefore executed directly in the pinned environment created
by `./setup font`, using the same unittest discovery command as the launcher.
