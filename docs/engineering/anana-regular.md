# Anana Regular in the ANANA workspace

Run these commands from the workspace root:

```sh
./setup anana-regular
(cd libs/anana-regular && .venv/bin/python -m unittest discover -s tests -v)
libs/anana-regular/.venv/bin/python libs/anana-regular/generate_font.py \
  --export woff2,ttf,bram,v2 --output-dir out/anana-regular
```

Setup uses a separate Python 3.14 environment and the dependency versions captured
from the validated source environment in `libs/anana-regular/requirements.lock`.
It also works when the absolute setup path is invoked from another directory.
The FPGA tool's default `./setup` environment remains separate and unchanged.
Real artwork tests and font exports require `aseprite` on PATH; migration
validation used Aseprite 1.3.18.6-x64.

The export above uses the existing defaults: spacing 4, kerning slack 2, and
two-predecessor placement without pair widening. It does not update the checked
fixtures in fpgatool or any consumer's existing assets. Preserve each consumer's
own export recipe when deliberately regenerating those assets.

The font demo generators now discover `libs/anana-regular` automatically, while
retaining `--font-dir` and the standalone sibling-checkout fallback. For example,
from `tools/fpgatool` a deliberate ROM regeneration uses:

```sh
../../libs/anana-regular/.venv/bin/python scripts/generate_uart_font.py
```

The font generator's `v2-reference` command can instead create disposable RFV2
fixtures from existing ROM constants without changing checked-in assets. See
[the font manual](../../libs/anana-regular/README.md) and
[the import manifest](../migrations/anana-regular.md).

## Existing FPGA flash installations

The RFV2 payload format and checked-in font bytes are unchanged by the rename.
New builds look up `Anana-Regular-v2.bin` instead of `RED2-Regular-v2.bin`.
Existing flash indexes are not automatically modified by a source rename.
When deliberately deploying a new build, register the matching font payload
under the new name using the ordinary `program-file` workflow; identical
indexed content can be reused without rewriting the blob. Do not format the
filesystem merely to rename this asset.

```sh
./fpga program-file projects/raster-engine/fonts/Anana-Regular-v2.bin \
  --name Anana-Regular-v2.bin --type font
```

Historical import evidence, archived source refs and frozen oracle fixtures
retain their original identities.
