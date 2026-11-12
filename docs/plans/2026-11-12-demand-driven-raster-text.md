# Demand-driven Raster text and composition

Decision: 2026-11-12. Implementation authorized by the user. This replaces the
64-slot per-glyph pixel-sweep compositor as the intended Raster architecture.
The previous RFV2 route attempts remain evidence for the superseded design.

## X and Y responsibilities

X programs retain executable SOLID and TEXT instructions. A TEXT instruction
contains its palette layer (both color and z-order), text-buffer pointer and
bounds, text row N, and span width. X uses RFV2 to decode and render text when
needed; the host must not replace text instructions with positioned glyphs or
pre-rendered pixels. Y maintains the persistent X program as rows advance:
it advances N and removes the text node at END_TEXT. Palette layers are not
a requirement to instantiate 64 physical text renderers.

## Accepted text-overlap restriction

Only the highest-layer text span covering an X position may be evaluated.
Ownership is selected using the clipped declared span, independently of glyph
ink. An upper text span suppresses lower text across its whole span, including
spaces, inter-glyph gaps and zero glyph bits. Its zero bits reveal the highest
applicable non-text background, never another text object. Higher solid layers
can cover text normally. Disjoint text spans on a scanline remain supported.

Thus overlapping text is not composited: logical text boxes may overlap, but
only the winning text is rendered there. Rendering all text masks and selecting
afterward would violate the demand-driven work constraint. Equal-layer text ties use later program order; solids occlude text on the
same layer. No tie enables a second text stream.

Example: text at layer 8 over text at layer 5 over a solid at layer 2 renders
layer 8 ink and layer 2 through its holes; layer 5 contributes no pixels in
the layer-8 span. Outside that span, layer 5 can be selected normally.

## Future shadows

SHADOW is a possible future instruction, not part of this implementation.
An offset copy of the same text could reuse one decoded mask stream plus
buffering, rather than a second independent font renderer. Vertical offsets
require retained mask rows; buffer size and scheduling depend on offset and
span width. No shadow memory budget or instruction encoding is committed yet.

## Implementation and gates

1. Specify and test executable mixed X programs and Y node lifetime against an
   independent software reference. Exercise transparent upper text over lower
   text, solid occlusion, clipping, disjoint texts and END_TEXT deletion.
2. Reuse the RFV2 streaming glyph reader with caller-owned text/font RAM and one
   text-rendering context. Keep raw text references in X instructions. Establish
   prefetch, backpressure and worst-case switching/throughput limits explicitly.
3. Replace per-glyph 64-lane composition with span-level ownership and a shared
   text pixel stream. Register block interfaces and carry tags/clear together.
   Preserve the original implementation as an explicit comparison path until
   the replacement is validated; do not silently reinterpret RY04 blobs.
4. Connect Y updates and the mixed X interpreter; preserve named-asset loading,
   font reload safety, palette-layer meaning, and scanout fault reporting.
5. Run focused native tests and full-frame HDL comparisons, then synthesize and
   route with unchanged compiler pins and the isolated RFV2 timing profile.
   Require 148.5 MHz timing and memory audits before a physical test.
6. Back up flash before board writes, request display validation, restore and
   verify original contents afterward unless the user requests otherwise.

Logic reduction is expected from eliminating per-pixel evaluation of 64 glyph
slots, but resource and throughput improvements must be measured. A single
text engine still needs a bounded memory/prefetch schedule; the overlap rule
alone does not guarantee one output pixel per clock for arbitrary workloads.

## Implementation checkpoint

- `fpga/demand.py`: independent executable-X reference and Y node-lifetime
  model; nine behavioral tests pass.
- `fpga/demand_compile.py`: distinct RD01 asset with sorted source endpoints,
  raw Unicode snapshots and TEXT descriptors. Six format tests pass. It does
  not expand text into glyph events.
- `fpga/demand_text.py`: one shared RFV2 pixel-packet execution unit. Five
  native tests pass, including discard-only line seeking through mixed X.
- `fpga/demand_x.py`: mixed SOLID/TEXT execution, FPGA wrapping/line seeking,
  clipping and packet backpressure. Six native tests passed.
- `fpga/demand_y.py`: bounds-level ownership, same-layer solid counts, text
  priority and adjacent-command coalescing. Four native tests pass.
- `fpga/demand_producer.py`: integrated Y/X pixels match the independent
  reference. Thirteen representative Amber rows take 744–1371 clocks against
  the 2200-clock budget; occlusion/lifetime tests also pass under backpressure.
- `fpga/demand_pixels.py` and `demand_engine.py`: packet prefetch, palette
  alignment and two real scheduler/scanline handoffs pass native checks.
- Node and codepoint RAMs use byte banks; the RFV2 ROM retains its separately
  audited 32-bit mapping. Six combined bank/scanout native tests pass.
- `fpga/demand_loader.py` and `demand_assets.py`: three decoder tests and one
  shared-file boot/reload test pass, including failed-preflight preservation.
- `fpga/demand_top.py` connects the replacement to named flash assets, the
  existing MMCM/pins/live bridge, and ready/fault LEDs. It is not yet qualified.
- Full-frame HDL capture is in progress. Native coverage is not board or routed
  qualification. No RFV2 design has been physically loaded. The superseded
  timing experiment was archived.

The initial Y implementation walks statically X-sorted persistent endpoint
records and tests their Y lifetimes. Inactive endpoints are skipped; reaching
END_TEXT removes that node from the emitted X program. It computes N from
current Y minus the node's original top, equivalent to advancing it each row.
This bounded scan avoids per-pixel glyph slots, but still needs measured cycle
budgets; a linked active-node list can later reduce inactive-node traversal.
The X interpreter emits small pixel groups into bounded lookahead storage,
without re-encoding their color transitions into RLE.

## Qualification status

The replacement's reference/format suite passes 15 host tests. Its individual
native component runs cover 24 tests: text (5), mixed X (6), Y (4), integrated
producer (2), packet scanout (2), scheduler/scanout integration (1), RD01 parser
(3), and shared-file reload (1). These were development runs across successive
changes; run the complete project suite again after integration is stable.
HDL translation exposed and corrected fixed-width shift arguments in the new
code; compiler pins were preserved. Full-frame simulation and physical-target
routing remain required. The RY04 architecture's timing failures do not qualify
or disqualify this new target.
