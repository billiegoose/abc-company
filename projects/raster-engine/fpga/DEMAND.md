# Demand-driven single-line Raster: RD02 + RFV2

This is the replacement compositor. Select **Demand-driven text** in the editor.
Each text buffer is one unwrapped line. Newline and other control characters are
ignored; width clips the line horizontally. There is no line seeking, wrapping,
or vertical line advance. Y selects glyph row N directly. Rows N >= 32 contain
no ink until the declared END_TEXT removes the node.

```mermaid
flowchart LR
    S["RD02: bounds, raw Unicode, TEXT pointers"] --> Y["Y: lifetimes, span ownership, row N"]
    Y --> X["Mixed X: SOLID / TEXT(layer, pointer, N, width)"]
    X --> T["One RFV2 engine: single-line lookup, kerning, glyph rows"]
    F["Named RFV2 font RAM"] --> T
    T --> P["Clipped eight-pixel mask packets + row/epoch tags"]
    X --> P
    P --> B["Two scanline packet buffers"]
    B --> V["Palette lookup + 148.5 MHz VGA"]
```

Only the highest text span is evaluated at an X position. Spaces and transparent
bits reveal the highest solid background, never lower text. Solids at the same
or higher layer cover text. Equal-layer text ties use later program order.
Disjoint text spans work normally. The declared text lifetime still owns its
span on blank glyph rows; it does not expose lower text before END_TEXT.
Future shadows could reuse one text mask with buffering; SHADOW is not implemented.

Y walks X-sorted source endpoints, filters their vertical lifetimes and coalesces
adjacent spans with the same owner. TEXT retains the raw buffer range, clipping
offset, width and logical row N. X decodes the buffer on the FPGA; the host does
not expand glyphs. Partial glyphs and kerning overlap are preserved at the right
clip edge. Y reaching END_TEXT removes the node from the emitted X program.
The current endpoint walk is bounded, rather than an incremental active-node list.

Requests and glyph packets cross register boundaries. The glyph-reader's ready
signal comes from a registered mailbox, so cancellation cannot ripple through
multiple interpreters into font-RAM addresses. Clipping and scheduler end-position
arithmetic have separate packet registers, with row/epoch tags and flush control
kept together. RAM request/response latency remains one clock.

The packet buffers decouple variable-cost production from one-pixel-per-clock
scanout. Thirteen representative Amber rows take 1019–1614 clocks of the 2200
available; the full HDL frame also passes its pixel comparison. Capacity alone does not guarantee arbitrary-scene throughput; frequent
owner switches and fragmented visibility can cost more. Deadline, invalid-row
and underrun indicators remain part of qualification.

## Format and scene features

RD02 deliberately rejects the earlier experimental RD01 wrapping semantics and
legacy RY04. The stable named asset is `demand-scene.bin`; the font is
`RED2-Regular-v2.bin`. The scene contains 64 RGB444 palette entries, source
endpoints, text descriptors and Unicode scalar values. It contains no glyph
placements or rasterized text. UTF-8 snapshots retain their raw text, including
newline characters; the renderer ignores controls. Identical strings share storage.

The physical target is 1920 × 1080, with at most 255 visible source nodes,
64 text objects and 4095 stored codepoints. Text width is at most 1920; original
coordinates use signed 13-bit fields and logical row N is at most 4095. Only
glyph rows 0–31 require font evaluation. Rectangles are square and the initial
palette is fixed; rounded corners and scanline palette changes are unsupported.
The editor preview follows these same rules.

## Commands

Run these from `projects/raster-engine`:

```sh
python3 fpga/tool.py export --dynamic demand --scene scenes/amber-components.json
python3 fpga/tool.py sim --dynamic demand
python3 fpga/tool.py sim --dynamic demand --boot
python3 fpga/tool.py build --dynamic demand
```

The boot simulation starts with empty scene and font RAM and exercises both
hardware decoders. Simulation compares the full frame with an independent
reference reconstructed from the serialized scene. From the repository root,
`./fpga test --project raster-engine` runs the complete project suite.

Builds use the existing pinned compiler and isolated RFV2 timing profile. Before
loading, the command requires a qualified build manifest, matching bitstream
hash, passing frequency with no reported hold violations, safe RAM lane/cascade
mapping and zero DSPs. The isolated timing profile does not qualify DSP timing.
Detailed timing JSON and a routed netlist are retained for diagnosis.

Physical commands are separate and require the user's authorization:

```sh
python3 fpga/tool.py load --dynamic demand
```

`load` uses SRAM. `program` writes configuration flash and is not part of temporary
validation. The editor uploads a named RD02 scene through the live bridge.
Back up the entire original flash before scene writes: appending a named file
changes journal and blob sectors. For a temporary test, restore all changed
sectors, verify the complete flash and restart the original configuration.

LD12 indicates font and scene ready; LD13 indicates an asset/producer error;
LD14 indicates underrun; LD15 indicates a missed deadline. UART is idle on this
target; legacy RY04 counters do not describe it.

Qualification evidence and remaining gates are recorded in
[the implementation plan](../../../docs/plans/2026-11-12-demand-driven-raster-text.md).

### Shared Unicode page scan

The demand reader selects the shared RFV2 reader's two-comparator mode. It
checks eight page slots in four registered pairs, accepts a lookup every five
clocks, and calculates only the selected page's map address. Earlier synchronous
codepoint prefetch overlaps this scan with the existing five-clock glyph
schedule. This changes row startup latency, not the font ABI, supported page
count, or steady glyph interval. All 38 font and 14 focused Raster checks pass, as does the full-frame HDL
comparison. Synthesis saves 39 estimated logic cells and 17 carry blocks,
with 95 more registers and unchanged RAM use. Integrated route 6 still fails
at 109.45 MHz versus 148.5 MHz, with the worst path in the flash controller
and one endpoint RAM hold violation. It is not qualified for a board load.
