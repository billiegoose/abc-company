# GPU timing: local control and registered memory requests

Implement all four changes against route 8 (108.11 MHz GPU, target 148.5 MHz;
106.12 MHz computer, target 100 MHz). Its worst GPU path is 1.65 ns logic and
7.60 ns routing. Preserve existing RFV2/RD02 formats and RAM geometry.

1. Register enabled/ready independently at the producer, scheduler and scanout
   boundaries. The VGA-position decoder must not reach distant datapath enables
   through a same-cycle scheduler decision. Register publication commands.
2. Invalidate pipeline slots on cancellation rather than clearing payloads.
   Preserve epoch rejection and drain accesses before acknowledging RAM release.
3. Register GPU font requests at their source. Move issue preparation one phase
   earlier and prefetch codepoints earlier, retaining the five-clock glyph
   initiation interval. Keep registered RAM responses and align palette/sync
   tags; do not blindly add latency to a feedback interface. Endpoint/descriptor
   requests and palette selection already have source registers; audit these.
4. Split scanline decisions into decode, availability/claim preparation, and
   scheduler commit. Delay the beam and render tags equally. Budget the extra
   clocks in blanking before packet scanout begins; never publish a same-cycle
   final write or accept stale row tags.

Validate the changed scheduler/engine, font request schedule and scanout with
focused native checks. Skip broad suites/full-frame repeats per user request.
Archive route 8 before rebuilding. Run one complete implementation with the
existing isolated timing database and compiler pins. Compare GPU/computer
frequencies, critical paths, RAM count and holds; inspect shared-RAM paths in
both owner modes separately. A build completing is not timing signoff. Do not
load hardware until qualified and request physical display validation then.

## Implementation

- `demand_engine.py`: scheduler enable and producer readiness have separate
  sequential boundaries. Packet validity is gated by the registered job rather
  than a fresh scheduler start/cancel decision. Existing registered scanout load,
  packet and beam boundaries are retained.
- `pingpong.py`: a dedicated pipelined scheduler registers row availability
  before handoff. Publication already has a separate commit clock. Claim still
  happens at the original beam position, using availability from the preceding
  clock, so no extra beam delay is needed. The legacy scheduler remains for
  older callers. The conservative claim requires availability one clock earlier.
- `demand_text.py`: cancellation invalidates the glyph slot and state without
  clearing its 64-bit pixel window; start initializes it before reuse. Existing
  command/mask/geometry slots already invalidate without clearing payloads.
- `demand_y.py`: endpoint and descriptor addresses/enables have source registers;
  response valid controls capture. Each access adds one request clock, which
  must fit the representative row budget. Palette selection already has a source
  register and the synchronous RAM response stays aligned with video tags.
- `font_v2/renderer.py`: serial-page mode exports old address registers, not
  same-call forwarded assignments. The repeating phases remain 3,4,5,7,6.
  Prepare crop/pattern requests in 6 for RAM access in 3; map and older kerning
  in 3 for access in 4; previous kerning in 4 for access in 5; metadata and row
  in 5 for access in 7. Advance text prefetch to 7 and page lookup launch to 3.
  Warmup seeds the first map separately. The ordinary parallel reader is retained.

Focused font validation: nine tests passed, including all reference glyphs,
Unicode fallback, kerning, stalls, stop/restart, and the explicit five-clock
initiation-interval assertion. Log: `/tmp/gpu-font-request-tests.log`.

The older-kerning response has a capture-valid bit: after the first phase-5
capture, mailbox stalls retain that amount even though the registered request
has advanced to the previous-kerning word. A targeted stalled-kerning test covers
this interface change. Build 9 was stopped before synthesis to include this fix;
9b is the first complete timing candidate for this source.

The revised representative Amber producer check passes all 13 sampled rows.
Worst-case sampled production is 1,874/2,200 clocks (rows 170 and 172), versus
1,644 in the earlier implementation. The additional registered scene accesses
trade 230 clocks of sampled worst-case budget for shorter request paths; font
throughput remains five clocks/glyph. These samples do not prove all possible
scene budgets. Font validation after the stall fix: all ten focused tests pass.

## Result

All four changes are implemented in `72fd0de`. Ten font and eleven focused
Raster tests pass. Route 9b improves the ordinary GPU maximum only from
108.11 to 109.12 MHz; the target is 148.5 MHz. Request timing improves, but
font response timing regresses. This is not board-qualified. See the
[complete measured analysis](../engineering/raster-gpu-pipeline-2026-11-13.md)
for path details, resource counts, row-budget costs and next targets.
