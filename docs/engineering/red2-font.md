# RED2 Font in the ANANA workspace

Run these commands from the workspace root:

```sh
./setup red2-font
(cd libs/red2-font && .venv/bin/python -m unittest discover -s tests -v)
libs/red2-font/.venv/bin/python libs/red2-font/generate_font.py \
  --export woff2,ttf,bram,v2 --output-dir out/red2-font
```

Setup uses a separate Python 3.14 environment and the dependency versions captured
from the validated source environment in `libs/red2-font/requirements.lock`.
It also works when the absolute setup path is invoked from another directory.
The FPGA tool's default `./setup` environment remains separate and unchanged.
Real artwork tests and font exports require `aseprite` on PATH; migration
validation used Aseprite 1.3.18.6-x64.

The export above uses the existing defaults: spacing 4, kerning slack 2, and
two-predecessor placement without pair widening. It does not update the checked
fixtures in fpgatool or any consumer's existing assets. Preserve each consumer's
own export recipe when deliberately regenerating those assets.

The font demo generators now discover `libs/red2-font` automatically, while
retaining `--font-dir` and the standalone sibling-checkout fallback. For example,
from `tools/fpgatool` a deliberate ROM regeneration uses:

```sh
../../libs/red2-font/.venv/bin/python scripts/generate_uart_font.py
```

The font generator's `v2-reference` command can instead create disposable RFV2
fixtures from existing ROM constants without changing checked-in assets. See
[the font manual](../../libs/red2-font/README.md) and
[the import manifest](../migrations/red2-font.md).
