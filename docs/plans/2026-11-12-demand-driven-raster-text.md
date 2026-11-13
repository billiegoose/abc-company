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
   Require 148.5 MHz timing, no reported hold violations, and memory audits
   before a physical test.
6. Back up flash before board writes, request display validation, restore and
   verify original contents afterward unless the user requests otherwise.

Logic reduction is expected from eliminating per-pixel evaluation of 64 glyph
slots, but resource and throughput improvements must be measured. A single
text engine still needs a bounded memory/prefetch schedule; the overlap rule
alone does not guarantee one output pixel per clock for arbitrary workloads.

## Active scope: single-line text

The user's later clarification supersedes the earlier wrapping/line-seeking
prototype: **ignore wrapping and newlines; render only one line**. Newline and
other controls are skipped without resetting kerning. Width clips rather than
wraps. Y passes N directly; glyph rows N >= 32 are blank until the declared
END_TEXT. There is no line counter, division by line height or text-line seeking.
The accepted one-winning-text-span rule and future-SHADOW trade-off remain.

The current asset version is **RD02**, deliberately rejecting experimental RD01
assets so their old wrapping semantics cannot be silently reinterpreted. It
still stores raw Unicode and buffer references, never expanded glyphs. The named
file remains `demand-scene.bin`; the font remains separately loaded RFV2.

The single-line implementation also registers the text request and adds a glyph
mailbox. Its ready signal depends on registered occupancy rather than the nested
cancel/start chain. This addresses the fourth RD01 route's control-to-font-address
path while leaving the shared upstream glyph renderer unchanged.

The current browser suite passes 128 tests and the host suite passes 70. All
24 demand hardware tests pass; the three producer/scanout tests were repeated
after registering job controls, including reload during an active row. The
cold-start HDL capture matches all 2,073,600 reference pixels. Thirteen sampled
Amber rows take 1019–1614 clocks of the 2200 available. Physical routing remains
open; require 148.5 MHz, no reported hold failures, full memory audit and zero
DSPs before board testing. Earlier RD01 results below are historical and do not
qualify RD02. No RFV2 target has been physically loaded.

See [the single-line evidence](../engineering/raster-single-line-validation-2026-11-12.json).

See [the current engineering guide](../../projects/raster-engine/fpga/DEMAND.md)
for the single-line architecture, semantics and commands.

## RD01 historical implementation checkpoint

- `fpga/demand.py`: independent executable-X reference and Y node-lifetime
  model; nine behavioral tests pass.
- `fpga/demand_compile.py`: distinct RD01 asset with sorted source endpoints,
  raw Unicode snapshots and TEXT descriptors. Seven format/export tests pass. It does
  not expand text into glyph events.
- `fpga/demand_text.py`: one shared RFV2 pixel-packet execution unit. Five
  native tests pass, including discard-only line seeking through mixed X.
- `fpga/demand_x.py`: mixed SOLID/TEXT execution, FPGA wrapping/line seeking,
  clipping and packet backpressure. Six native tests passed.
- `fpga/demand_y.py`: bounds-level ownership, same-layer solid counts, text
  priority and adjacent-command coalescing. Four native tests pass.
- `fpga/demand_producer.py`: integrated Y/X pixels match the independent
  reference. Thirteen representative Amber rows take 1018–1601 clocks against
  the 2200-clock budget; occlusion/lifetime tests also pass under backpressure.
- `fpga/demand_pixels.py` and `demand_engine.py`: packet prefetch, palette
  alignment and two real scheduler/scanline handoffs pass native checks.
- Node and codepoint RAMs use byte banks; the RFV2 ROM retains its separately
  audited 32-bit mapping. Six combined bank/scanout native tests pass.
- `fpga/demand_loader.py` and `demand_assets.py`: three decoder tests and one
  shared-file boot/reload test pass, including failed-preflight preservation.
- `fpga/demand_top.py` connects the replacement to named flash assets, the
  existing MMCM/pins/live bridge, and ready/fault LEDs. Its physical route is in progress.
- Both full-frame HDL captures pass: initialized source RAM and cold-start
  loading into empty source/font RAM. Each matches all 2,073,600 reference
  pixels. No RFV2 design has been physically loaded. The superseded timing
  experiment was archived.

The initial Y implementation walks statically X-sorted persistent endpoint
records and tests their Y lifetimes. Inactive endpoints are skipped; reaching
END_TEXT removes that node from the emitted X program. It computes N from
current Y minus the node's original top, equivalent to advancing it each row.
This bounded scan avoids per-pixel glyph slots, but still needs measured cycle
budgets; a linked active-node list can later reduce inactive-node traversal.
The X interpreter emits small pixel groups into bounded lookahead storage,
without re-encoding their color transitions into RLE.

## RD01 historical qualification status

The integrated browser suite passes 128 tests and the host Python suite passes
69 tests, including 16 new reference/format/export checks. An intermediate browser verification used a 15-second limit during concurrent
compilation, after an existing comparison exceeded the default five seconds.
The final default `bun test` rerun passes all 128 tests in 25.00 seconds, with
no timeout adjustment. A focused API rerun also passes.
The complete native regression passes all 56 tests with zero skips, including
24 new component tests. The repeated full native run took 2017.591 seconds at the Y-boundary
checkpoint (`45cc717`); the subsequent packet change repeats affected X,
producer and engine coverage separately.

Both HDL captures pass 2,073,600 pixel comparisons against the independent
reference reconstructed from serialized RD01. The cold-start capture begins
with empty scene/font RAM and exercises both hardware decoders. Its PNG is
byte-identical to the expected image (SHA256
`90f6de22530d1080b9cbe317eb42b5d6048603760061e15937aeab98693bca6c`).
Artifacts are retained under `out/validation/raster-demand-2026-11-12/`.

The updated synthesis estimates 3234 logic cells versus 5681 for the superseded design.
Block RAM use is seven RAMB36 plus six RAMB18 (10 RAMB36-equivalents), versus
11 plus eight (15 equivalents). The first route failed at 86.95 MHz against 148.5 MHz; its critical path is
scene-decoder validation feeding back into byte intake and wide write enables.
The failed target was not physically loaded. Its report, mapping and source
are preserved in the artifact directory under `route-1`. Validation feedback
now uses registered error/ready feedback for intake and write qualification;
I/O failure still blocks writes immediately. Preflight never writes RAM and
a failed copy is never published. All four parser/reload regression tests pass
after this change. The repeated empty-memory HDL boot also passes all
2,073,600 pixel comparisons. The second physical route failed at 90.61 MHz;
its critical path moved to endpoint RAM output through Y bounds/state logic
into the frontier register. Its report, mapping and source are archived under
`route-2`. A third build registers endpoint/descriptor reads before interpretation,
uses explicit prior-cycle boundary/descriptor values, and registers the decoder
result at the named-file client. All seven focused Y/producer/scanout tests and the named-client reload test
pass. The repeated cold-start HDL capture again matches all 2,073,600 pixels.
The mapped-memory audit passes, with zero DSPs and no native RAM cascades.
The third physical route failed at 90.19 MHz. Its path now runs from X
clipping/count calculation through scheduler end-position arithmetic. It is
archived under `route-3`. A fourth build adds a clipped-output slot in X,
precomputes the clipping bound at command acceptance, and registers each
pixel packet with its row/epoch before scheduler arithmetic. RAM requests
retain their existing one-clock path. Flush logic covers current and queued
start/cancel commands. All nine affected X/producer/engine tests pass, including a font reload
during an active row followed by a clean restart. The row budget remains
green (1018–1601 clocks of 2200). The new hold-failure load gate passes its
host regression. The repeated cold-start HDL comparison passed all 2,073,600 pixels at
`f800dad`. The mapped-memory audit passed with zero DSPs. The fourth route
failed at 89.08 MHz, with a control/ready chain into font RAM and two reported
write-input hold violations. Its detailed timing, routed netlist, source and
endpoint grouping are preserved under `route-4`. This wrapping prototype is
superseded by the single-line scope above. Future builds also
retain detailed timing JSON and a routed netlist; pins, tool versions and the
placement seed are unchanged. No failed route has been physically loaded.
The mapped-memory audit passes, including all scene banks and the isolated
font mapping; timing remains open. These estimates are not qualification.
Compiler pins and the isolated RFV2 timing-profile recipe are unchanged.

The editor now defaults to demand-driven text and exposes a matching preview
and mixed-X inspector. The CLI exposes `--dynamic demand` for export, simulation,
empty-RAM boot simulation and qualified builds. Legacy paths remain explicit.
See [the engineering guide](../../projects/raster-engine/fpga/DEMAND.md) for
architecture, format limits, commands and physical validation procedure.

## Two-comparator Unicode directory (2026-11-13)

Retain the RFV2 eight-page format. Demand rendering now opts into a shared
reader mode that scans two registered directory entries per clock across four
pairs. A lookup can start every five clocks; text RAM prefetch moves earlier
so this scan overlaps the existing five-clock glyph schedule. Only the selected
page needs map-address arithmetic. The original parallel reader remains the
default for previously qualified targets.

Direct lookup tests cover every slot, missing/disabled pages, held results and
consecutive five-clock requests. Reader checks preserve reference pixels,
kerning, restart and backpressure behavior and assert five clocks between
glyphs. The generated hardware contains two 16-bit prefix comparators and one
10-bit selected-map-address adder. Representative Amber rows take 1019–1644
clocks of 2200; longer row startup accounts for the increase from 1614.
Full-frame HDL and integrated routing/resource validation are tracked in
`docs/engineering/raster-unicode-page-scan-2026-11-13.json`; no physical load is
qualified by these software checks alone.

Validation of this source change passes all 38 font tests, 14 focused Raster
checks (text, X, producer and scheduler restart), and every pixel of the full
1920×1080 empty-memory boot HDL capture. The memory audit passes with unchanged
seven RAMB36 plus six RAMB18 blocks and zero DSPs. Synthesis changes estimated
logic cells from 3181 to 3142 and carry blocks from 242 to 225, with 95 more
registers. Route 6 still fails at 109.45 MHz against 148.5 MHz: the worst setup
path is now the QSPI/file-bus output path, and one endpoint RAM hold violation
remains (-0.04 ns). This is a functionally validated lookup optimization, not a
qualified physical build. No board load or flash operation was performed.
