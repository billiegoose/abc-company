# GPU pipeline timing experiment — 2026-11-13

Source: `72fd0de`, following the four changes in
[the plan](../plans/2026-11-13-gpu-timing-pipeline.md).
The implementation preserves rendering in focused tests, but does not close
1080p60 timing. Registering requests shortened their paths while moving too
much work into the font response path. This candidate is not board-qualified.

## Measured comparison

Both runs use the pinned tools, seed 1, unchanged clock targets and the existing
isolated RFV2 timing database. These are two complete-design placements; the
comparison cannot attribute each change to an individual optimization.

| Measurement | Route 8 baseline | Route 9b pipeline |
|---|---:|---:|
| GPU reported maximum, target 148.5 MHz | 108.11 MHz | 109.12 MHz |
| Computer reported maximum, target 100 MHz | 106.12 MHz | 124.02 MHz |
| Worst ordinary GPU path | 9.25 ns | 9.16 ns |
| Logic / routing on that path | 1.65 / 7.60 ns | 1.45 / 7.71 ns |
| GPU → selected RAM diagnostic maximum | 7.64 ns | 5.02 ns |
| Computer → selected RAM diagnostic maximum | 6.40 ns | 5.27 ns |
| Selected RAM → GPU diagnostic maximum | 5.86 ns | 9.45 ns |
| Physical RAMB36 / RAMB18 | 7 / 6 | 7 / 6 |
| DSPs | 0 | 0 |
| Sampled Amber maximum, budget 2,200 clocks | 1,644 | 1,874 |
| Font steady glyph initiation interval | 5 clocks | 5 clocks |

The 0.9% reported GPU frequency gain is small. Computer timing improved in
this placement, but the GPU remains far below its target. The diagnostic RAM
paths are separate clock groups in the pinned timing tool: the ordinary GPU
maximum does not include all active GPU-owner paths. They must not be dismissed
as asynchronous or hidden with false-path exceptions. The 5.27 ns computer
request path also exceeds the nominal 5 ns half-cycle available with the current
180-degree RAM clock, before additional margin. Neither ownership mode is signed
off. No hold violation was reported in the route log; that does not replace
mode-aware setup/hold qualification.

## What changed and what the result means

1. Local scheduler/producer control registers remove the direct global-enable
   chain. Existing registered scanout commands remain. The prior scheduler path
   is no longer the reported worst path, but another long control path remains.
2. Text cancellation now drops validity without clearing the 64-bit window.
   Command, glyph and mask pipeline slots already used validity. No additional
   RAM was needed. Payload is initialized on a new text start before use.
3. Font addresses now come from source registers; endpoint/descriptor requests
   also have registered address/enables and valid-qualified responses. The
   shorter request path is measurable. However, preparing the font requests
   earlier moved raw crop response decoding and row-address preparation into
   the RAM-to-GPU path, which now takes 9.45 ns. It is a timing regression even
   though cycle-accurate behavior and five-clock glyph throughput pass.
4. Row availability is registered before scheduler commit. Publication remains
   separate from the last write; handoff uses previous-clock availability.
   Beam/scanout timing stays aligned without adding a global beam delay.
   The new limiting ordinary GPU path is held-command comparison in
   `demand_y.py` (including text_end equality), through command coalescing and
   retirement into the frontier register's clock enable. It is 84% routing.

## Next targeted work

- Break Y command coalescing into registered comparison groups, a registered
  merge/retire decision, and a later frontier commit. Alternatively remove the
  optional adjacent-span coalescer if its packet-count cost fits the row budget.
  Avoid forwarding the fresh comparison into several payload-register enables.
- Restore an explicit register between font RAM crop data and row arithmetic.
  Then reschedule/overlap glyph contexts so additional latency does not increase
  the five-clock initiation interval. Moving combinational work earlier without
  this response boundary simply transfers the critical path.
- Recheck both memory ownership modes, including CPU half-cycle setup and hold,
  before interpreting any per-clock PASS as full timing closure.
- Consider block placement/local replication after these remaining chains have
  genuine register cuts. This experiment does not establish that extra pipeline
  stages alone can reach 148.5 MHz in the current placement flow.

These next changes have not been implemented in this experiment.

## Validation and evidence

- Ten focused font checks pass: reference glyphs, Unicode fallback, kerning,
  stalls, stop/restart and an explicit five-clock interval assertion.
- Eleven focused Raster checks pass: X rendering, representative row budgets,
  overlap/backpressure, two scanline handoffs, reload restart, packet/palette
  alignment and one-pixel scanout. Nine legacy scheduler checks also passed
  before their initial module-level runner was stopped after it included
  unrelated imported hardware tests; the replacement runner selected classes.
- Broad suites and full-frame repetitions were skipped as requested.
- Memory audit passes: one font BRAM, three packet banks, no scene parity
  payload and no native RAM cascades. The original font's three parity data
  bits remain unchanged.
- No physical hardware was loaded or programmed.

Logs: `.migration-backups/2026-11-13/raster-gpu-pipeline-build-9b.log`,
`.migration-backups/2026-11-13/gpu-pipeline-focused.log`,
`/tmp/gpu-font-request-tests-2.log`.
Baseline: `out/validation/shared-ram-clock-2026-11-13/route-8/top/`.
Final candidate artifacts are retained under the same validation directory's
`route-9b/` after report generation completes.
