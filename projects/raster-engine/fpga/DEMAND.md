# Demand-driven Raster: RD01 + RFV2

This is the replacement compositor. Select **Demand-driven text** in the editor.
The browser preview, exported scene and hardware agree on span ownership. The
baked engine and legacy RY04 path remain available for comparison.

```mermaid
flowchart LR
    S["RD01: bounds, raw Unicode, TEXT pointers"] --> Y["Y: lifetimes and span ownership"]
    Y --> X["Mixed X: SOLID / TEXT(layer, pointer, N, width)"]
    X --> T["One RFV2 text engine: wrap, seek line, fetch glyph rows"]
    F["Named RFV2 font RAM"] --> T
    T --> P["Eight-pixel mask packets: foreground + background"]
    X --> P
    P --> B["Two scanline packet buffers"]
    B --> V["Palette lookup + 148.5 MHz VGA"]
```

Only the highest text span is evaluated at an X position. Spaces and transparent
bits reveal the highest solid background, not lower text. Solids at the same or
higher layer cover text. Equal-layer text ties use later program order. Disjoint
text spans work normally. Future shadows could reuse one text mask with buffering;
SHADOW is not implemented.

Y walks X-sorted source endpoints, filters their vertical lifetimes and coalesces
adjacent spans with the same owner. TEXT retains its original buffer range,
width, clipping offset and logical row N. X performs wrapping and line selection
on the FPGA; the host does not expand glyphs. Y reaching END_TEXT removes the
node from the emitted X program. The current static endpoint walk is bounded,
but is not yet an incremental linked active-node list.

The packet buffers decouple variable-cost text production from one-pixel-per-clock
scanout. Amber's thirteen representative rows take 1018–1601 clocks of the 2200
available. This measurement is not an arbitrary-scene throughput guarantee:
frequent owner switches, long wrapped strings and fragmented visibility can cost
more. Deadline, invalid-row and underrun indicators remain required.

## Format and supported scene features

RD01 is a distinct format, never a reinterpretation of RY04. The stable named
asset is `demand-scene.bin`; the font is `RED2-Regular-v2.bin`. The scene contains
64 RGB444 palette entries, source endpoints, text descriptors and Unicode scalar
values. It contains no glyph placements or rasterized text. UTF-8 buffer snapshots
are decoded by the exporter; identical strings share codepoint storage.

The current physical target is 1920 × 1080, with at most 255 visible source nodes,
64 text objects and 4095 stored codepoints. Text width is at most 1920; original
text coordinates use signed 13-bit fields and logical row N is at most 4095.
Text line advance is 36 pixels. Rectangles are square and palette colors are
fixed for a frame; rounded corners and scanline palette changes are not part of
this target. The editor preview uses these same square and fixed-palette rules.

## Commands

Run these from `projects/raster-engine`:

```sh
python3 fpga/tool.py export --dynamic demand --scene scenes/amber-components.json
python3 fpga/tool.py sim --dynamic demand
python3 fpga/tool.py sim --dynamic demand --boot
python3 fpga/tool.py build --dynamic demand
```

The boot simulation starts with empty scene and font RAM and exercises both
hardware decoders. Both simulation modes compare the full frame against an
independent reference reconstructed from the serialized scene.

From the repository root, `./fpga test --project raster-engine` runs the project
suite. Building uses the existing pinned compiler and isolated RFV2 timing
profile. Before loading, the demand command requires a qualified build manifest,
matching bitstream hash, passing frequency with no reported hold violations,
safe RAM lane/cascade mapping and zero
DSPs (the isolated timing profile does not qualify DSP timing).

Physical commands are separate and require the user's authorization:

```sh
python3 fpga/tool.py load --dynamic demand
```

`load` uses SRAM. `program` writes the configuration to flash; it is not part of
the temporary validation procedure. The editor uploads a named RD01 scene through
the resident live bridge. Preserve the entire original flash before scene writes:
appending a named file changes both journal and blob sectors. Restore all changed
sectors and verify the complete flash afterward when testing temporarily.

LD12 indicates font and scene ready; LD13 indicates an asset/producer error;
LD14 indicates underrun; LD15 indicates a missed deadline. UART is currently idle
on this target: legacy RY04 UART counters do not describe the new compositor.

Qualification evidence and remaining gates are recorded in
[the implementation plan](../../../docs/plans/2026-11-12-demand-driven-raster-text.md).
