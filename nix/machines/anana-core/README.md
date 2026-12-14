# ANANA core development recipe

The machine source, fault registry, generator and tests live in
[`projects/anana-i`](../../../projects/anana-i/README.md).

`default.nix` declares `design.entry` and imports the generated `_inputs.nix`.
Build through the canonical development graph:

```sh
./fpga build projects/anana-i/anana_core.py --recipe nix/machines/anana-core/default.nix --comb
```

The adjacent `qualification.yaml` records the exact earlier bitstream and
operator observations. It is historical evidence, not qualification of a
new artifact built after relocation or the merged OpenXC7 upgrade.
