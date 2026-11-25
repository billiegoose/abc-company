# Current Raster RFV2 FPGA architecture

Inspected 2026-11-12. This documents the implementation being brought up,
not the intended replacement. The user has authorized a demand-driven
replacement with a single winning text stream; see
[the accepted decision](../plans/2026-11-12-demand-driven-raster-text.md).
Further timing builds of this superseded architecture are stopped. Board flash is backed up and unchanged; no RFV2 test build was loaded.

```mermaid
flowchart TD
    H["Host: layout, wrapping, kerning, glyph IDs, lane allocation"]
    H --> S["scene.bin / RY04: palette, Y pointers, RECT and glyph events"]
    F["Anana-Regular-v2.bin / RFV2"]
    S --> FS["QSPI flash + MFS1 named-file service"]
    F --> FS
    FS --> SL["Scene loader"]
    FS --> FL["RFV2 loader"]
    SL --> SM["Scene BRAM: Y pointers and events"]
    SL --> P["64-entry RGB444 palette"]
    FL --> FM["Shared 1024 x 32-bit font RAM + header configuration"]
    SM --> Y["Y interpreter: process this row's events"]
    Y --> D["64 descriptor slots: active RECTs / positioned glyphs"]
    D --> R["Refresh all 64 slots: one request every 3 clocks"]
    FM --> R
    R --> L["64 parallel compositor lanes: left/right counters, layer, solid flag, glyph-row shift register"]
    L --> C["Sweep X = 0..1919: evaluate all 64 lanes every clock"]
    C --> T["Registered 64-way highest-layer priority tree"]
    T --> E["Encode color transitions as end-X / layer runs"]
    E --> B["Two X-program buffers: 2048 run records each"]
    B --> X["X interpreter + prefetch FIFO"]
    X --> P
    P --> V["VGA output"]
    SCH["Pixel clock / scanline scheduler: produce row n+1 while displaying row n"]
    SCH -.-> Y
    SCH -.-> B
    SCH -.-> X
```

The font lookup is time-multiplexed; there are not 64 font memories/readers.
The current adapter fetches a row for each descriptor slot, including slots
whose ink is unused (solid rectangles or inactive lanes). It decodes crop,
mirroring, row IDs and row-pattern data using shared RFV2 modules. Text layout
and kerning happen on the host. This is not the standalone streaming text
reader/layout FSM.

Once each lane has its glyph row or solid coverage, all 64 lane circuits run
in parallel for the entire 1920-pixel row. They resolve visibility and layer
priority pixel by pixel, then convert the winning layer back into runs for the
existing X-program interpreter. It is a pixel-sweep compositor feeding an RLE
encoder, rather than an event-driven span merger. No full-frame framebuffer
is present. Glyph pixels are expanded on the FPGA, and the resulting X program
contains resolved runs rather than glyph commands.

At 148.5 MHz each 1080p line has 2200 clocks. The sweep consumes 1920 clocks and
refreshing 64 lanes at a three-clock initiation interval consumes roughly 192.
That leaves about 88 clocks for event processing, pipeline tails and handoff
on ordinary rows. Row zero has a larger vertical-blank preparation window.
The two buffers overlap generation of one row with display of another; they
do not remove this producer deadline.

The current scene supports 64 simultaneous descriptor slots, 4096 events,
64 fixed RGB444 palette entries and square rectangles. The amber test uses
55 peak active slots and 46 distinct glyphs.

## Current validation and experiments

- Original boot HDL capture: all 2,073,600 pixels matched the software reference.
- First route: 131.73 MHz against 148.5 MHz; critical path was row-address
  arithmetic into font BRAM (2.24 ns logic, 5.35 ns routing).
- Commit `8043608` adds a font-address register and aligns lane tags, preserving
  a three-clock initiation interval and increasing response latency to nine.
  All 32 native tests pass without skips, as do the two focused font tests.
  The revised full-frame boot capture is byte-identical to the original capture.
- Second route: 121.68 MHz against 148.5 MHz. Critical path is now shared
  job/sweep control into compositor lane registers (0.85 ns logic, 7.37 ns
  routing). This is evidence of a distributed-control/fanout problem; it does
  not establish that the first register alone improved overall timing.
- A further registered compositor-interface experiment was archived locally as
  `.migration-backups/rfv2-compositor-interface-draft.patch` and removed from
  the working source. It was not built or validated.
- Both failed builds were stopped after routed timing analysis and were never
  loaded. The next build has not started.

The user clarified that X programs must retain executable text instructions,
Y advances their row state and removes nodes at END_TEXT, and lower text does
not show through upper text holes. The linked decision governs the replacement;
this diagram records the superseded implementation only.

Source: `projects/raster-engine/fpga/{scene_compile,scene_assets,scene_font,
scene_memory,scene_y,compositor,pingpong,scanout,scene_dynamic,scene_top}.py`.
Local results: `out/validation/raster-rfv2-2026-11-12/`.
