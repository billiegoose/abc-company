# Demand-driven Raster with wrapped RFV2 text

> Historical architecture: standalone board build/load commands in this document describe the pre-#89 implementation and are no longer supported. Maintained hardware uses `./fpga build-prod --target raster-engine/runtime` from the workspace root. Simulation and source-level findings remain useful.

The scene compiler lays out each text box at its declared width using the
selected RFV2 font. It starts a fresh line after a newline or before the next
whole glyph would extend past the box. Placement considers both preceding
glyphs and preserves spaces. The text box height clips the final line.

```mermaid
flowchart LR
    S["RD03 visual lines and shared Unicode"] --> Y["Y resolves visible spans"]
    Y --> X["X issues text ahead of ordered paint"]
    X --> F["Queued six-read RFV2 glyph pipeline"]
    F --> X
    X --> P["Clipped pixel packets"]
    P --> V["148.5 MHz VGA scanout"]
```

Each visual line records its origin, actual width, vertical lifetime, layer,
and exclusive Unicode range. Identical source snapshots share buffer storage.
Y selects the highest text line at each X position. Spaces and transparent
pixels reveal the highest solid background. Equal-layer text ties use later
program order. Solid occlusion clips paint against the compiled line and leaves
its Unicode range intact.

X gives text a 192-pixel issue lead and retains the original coordinate for
paint. A four-command buffer lets the issue cursor pass pending solid paint.
The font pipeline switches its codepoint cursor after issuing the last
codepoint of a span. In-flight tags carry each span's glyph row and origin,
and kerning history restarts at the span boundary. The reader issues one glyph
every three clocks while unstalled. X holds a 21-pixel glyph window and stalls
the row producer when the next visible text pixels are pending. VGA retains
its fixed cadence through the existing scanline packet handoff.

## Format and reload

The named files remain `demand-scene.bin` and `Anana-Regular-v2.bin`. RD03 scene
exports contain 64 RGB444 colors, a maximum of 255 rectangle and visual-line
records, at most 64 visual lines, and up to 4095 stored Unicode codepoints.
Existing RD02 scenes need a new export. RD03 targets 1920 × 1080 rectangular
geometry with fixed palette entries.

The font file remains 32-bit RFV2. The loader repacks it into the single
writable 1024 × 36 font BRAM before publishing it. RD03 records a fingerprint
of glyph widths, kerning classes and values, Unicode mappings, and spacing.
Pixel and vertical-crop edits, and table relocation, preserve that fingerprint.
A font whose layout fingerprint differs from the scene requires a scene export
with the matching font before text can resume.

## Commands

Run these from `projects/raster-engine`:

```sh
python3 compiler/tool.py export --dynamic demand --scene scenes/amber-components.json
python3 compiler/tool.py sim --dynamic demand
python3 compiler/tool.py sim --dynamic demand --boot
python3 compiler/tool.py build --dynamic demand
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
python3 compiler/tool.py load --dynamic demand
```

`load` uses SRAM. `program` writes configuration flash and is not part of temporary
validation. The editor uploads a named RD03 scene through the live bridge.
Back up the entire original flash before scene writes: appending a named file
changes journal and blob sectors. For a temporary test, restore all changed
sectors, verify the complete flash and restart the original configuration.

LD12 indicates font and scene ready; LD13 indicates an asset/producer error;
LD14 indicates underrun; LD15 indicates a missed deadline. UART is idle on this
target; legacy RY04 counters do not describe it.

Qualification evidence and remaining gates are recorded in
[the implementation plan](../../../docs/plans/2026-11-12-demand-driven-raster-text.md).
