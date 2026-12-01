# ChiKareGo2 RFV2 adaptation

Original font: **ChiKareGo2 by Giles Booth**, published in the
[BitFontMaker2 gallery (entry 3780)](https://www.pentacom.jp/pentacom/bitfontmaker2/gallery/?id=3780).
The gallery identifies its license as **Creative Commons Attribution**; it does
not specify a license version. This adaptation retains that attribution and
identifies the changes below. `bitmap.json` is the complete original 175-glyph
bitmap dictionary extracted from the entry's `onload` call to `loadData` on
2026-12-01, not the gallery's generic sample font. Its canonical JSON SHA-256
(sorted string keys, compact separators, no trailing newline) is
`226f67b2782d053ba78fae1ba1c6eecaa799342affe3c66158f5c936871b4280`.

## Adaptation

The original 16×16 bitmaps are kept at native pixel size, removing the two
origin columns used by the gallery and centering the artwork vertically in the
raster-engine's 32-row cell. Advance is ink's right edge plus two pixels;
space advances five pixels. No pair kerning is used. At 32 CSS pixels the web
font uses the same ink and advance as the hardware, with a 36-pixel line pitch.
The RFV2 compiler rounds crop bounds outward to even rows without changing ink.

The current packed renderer only accepts an overlaid U+00xx page and a narrow
U+25xx page. Accordingly, the published web and hardware assets contain all
173 source glyphs in U+00xx plus a space and an added U+25A1 white square.
The square also serves as `.notdef` (and as the browser's private U+E000 alias).
The original U+0152 (Œ) and U+20AC (€) are retained in the source but are not
mapped by these exports. They use the missing-glyph box in hardware. A 2×
adaptation would require sacrificing much of the repertoire under the current
BRAM/crop limits; this port favors fidelity and coverage.

The RFV2 file is 4,256 bytes including its header; 3,920 of 4,096 payload bytes
are used. The packed layout signature is `0x5afe51b5`. The current Anana font
has a different layout signature.

## Reproduction and integration

From `projects/font`, after the normal font setup:

```sh
.venv/bin/python import_chikarego2.py
.venv/bin/python -m unittest tests.test_chikarego2 -v
```

The generator is offline and the five outputs in `exports/` are reproducible
with the pinned dependencies. The existing `fonts/` symlink exposes these
assets to the raster-engine. Its HTTP server serves the alternate stylesheet,
TTF, WOFF2 and coverage list. Use `font-family: "ChiKareGo2 RFV2"` or the
`.chikarego2-rfv2` class after loading `/fonts/chikarego2-rfv2.css`. A caller
using the font for scene text must also use this font's coverage manifest and
substitute U+E000 for unsupported characters; the default editor currently
remains configured for Anana. This task does not implement a font selector.

To export a matching RDC2 scene without accessing hardware, run from
`projects/raster-engine`:

```sh
bun -e 'import {compileScene} from "./scene-model.js"; console.log(JSON.stringify({scene:compileScene(await Bun.file("scenes/amber-components.json").json())}));' | python3 fpga/backend.py export --font fonts/ChiKareGo2-RFV2-v2.bin
```

The JSON response includes the exported binary path. The firmware expects the
font under the existing filesystem name `Anana-Regular-v2.bin` (type `font`)
and the matching scene under `rounded-scene.bin` (type `scene`). The local
artifact names do not change those firmware bindings. A layout-changing
replacement cannot be performed as an independent live reload: the existing
firmware rejects it, and the filesystem binding may already have changed
before rejection. Do not use the live `program-font` command to switch layouts.
A separately authorized provisioning/cold-start procedure must install both
matching assets before boot; no such physical programming or coordinated
layout-changing transaction was attempted here.

The port is host-validated against the production RFV2 decoder, packed profile,
RDC2 compiler and browser rasterizer. It is not independently qualified on the
physical FPGA.
