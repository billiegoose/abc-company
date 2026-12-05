# Multiple fonts in one raster scene

2026-12-05 · Yardmaster #33 · source baseline `64a0839`. Engineering assessment, not a new firmware qualification.

## Recommendation

Keep one packed RFV2 glyph reader and give each resident font its own 1024 × 36 true-dual-port BRAM and configuration. Select a font per text object/visual line. Start with a natural reader-drain barrier between different fonts; retain the existing queued, overlapping execution between spans of the same font. If the resulting admission limit proves restrictive, pipeline the font ID alongside each glyph and independently select the two memory ports. There is no intrinsic requirement to reload the font or duplicate the renderer when changing fonts within a scene.

**Measured switching cost: 15 additional renderer clocks (30 pixel clocks, ~202 ns) for the drained-reader experiment.** A fully tagged reader could have zero additional initiation bubbles, but that alternative has not been implemented or measured. A registered bank mux/configuration path may increase latency; its cost must be accounted for after implementation.

## Current constraints and capacity

The maintained RDC2 firmware renders at 74.25 MHz and scans out at 148.5 MHz. A renderer clock is two pixel clocks (~13.47 ns). Each ordinary scanline has 2200 pixel clocks / 1100 renderer clocks; the compiler's composition candidate limit is 1080 renderer clocks, reserving 20 for handoff. Geometry preparation runs concurrently and has its own deadline. The RFV2 reader issues one glyph every three renderer clocks (six pixel clocks) when unstalled; the pipeline overlaps map, metadata, kerning, row-index and pattern reads from different glyphs. X issues text up to 192 pixels ahead of paint through its four command slots and merges glyphs in a 21-pixel window. Text and solids are still painted in order.

`rounded_top.py` instantiates one active font BRAM and one staging font BRAM. Both are 1024 × 36; the stage receives/validates/repacks the raw file, and the publication controller copies 1024 words under an exclusive frame lease. Both ports of the active BRAM are used for rendering. This is not a two-font cache: using the stage as a second active font would remove its present publication role.

Measured with the existing `pack_font` adapter, using the canonical exports and registered line heights:

| Font | Native line height | Glyphs incl. fallback | Packed words | Unused words | Layout signature |
|---|---:|---:|---:|---:|---|
| Anana Regular | 32 | 88 | 852 | 172 | `89e0a996` |
| Anana Regular Small | 21 | 88 | 724 | 300 | `671f0fe2` |
| ChiKareGo2 | 16 | 176 | 968 | 56 | `5afe51b5` |

Each disk file is 4256 bytes (160-byte header and 4096-byte payload). In packed RAM the three use 1576 words (Regular + Small), 1820 (Regular + ChiKareGo2), 1692 (Small + ChiKareGo2), or 2544 (all three). No pair fits an unchanged single 1024-word bank; each font fits separately. These are actual packed table lengths, not raw-file sizes or a synthesis estimate.

XC7A35T has 50 RAMB36-equivalent tiles, 20,800 LUTs and 41,600 FFs. The [qualified runtime checkpoint](raster-runtime-assets-closeout-2026-12-01.md) uses 21 RAMB36 + 2 RAMB18, 9127 LUTs, 8931 FFs and no DSPs. The [December 3 reproducible OpenXC7 benchmark](raster-backend-benchmark-2026-12-03.md) conservatively counts 9243 LUTs (including distributed RAM accounting) with the same 44 RAMB18-equivalents and FF count. Use the latter LUT count for planning. This leaves 28 BRAM-equivalent tiles by capacity accounting (not a guarantee about individual physical sites), 11,557 LUTs and 32,669 FFs. Qualified renderer Fmax was 84.581 MHz; additional fanout/muxes can still threaten the required 74.25 MHz despite ample capacity.

| Resident fonts | Shared staging | Total design RAMB36 / RAMB18 | Tile-equivalent usage | Delta from runtime |
|---:|---:|---:|---:|---:|
| 1 | 1 | 21 / 2 | 22 / 50 | baseline |
| 2 | 1 | 22 / 2 | 23 / 50 | +1 RAMB36 |
| 3 | 1 | 23 / 2 | 24 / 50 | +2 RAMB36 |
| 3 | 3 (one per font) | 25 / 2 | 26 / 50 | +4 RAMB36 |

These are architectural storage projections, assuming one block per bank and unchanged non-font memories. No new mapping was performed. Retaining a single stage supports serial preparation and independent compatible replacement. Multiple stages are only necessary if the publication contract requires multiple pending candidates simultaneously (or a different staging/allocation scheme).

## Switching latency: measured vs. proposed

The reproducible [native experiment](../../projects/raster-engine/experiments/measure_font_switch.py) drives the existing `read_queued_glyph_row` without modifying the hardware function. It supplies one-cycle modeled codepoint and font RAM responses, retaining font outputs when reads are disabled. The driver waits for the last glyph of the first span to be **accepted**, then selects the next font's configuration and bank and offers its request on the next cycle. No reset, cancellation or RAM write is used. All output source indices, origins, widths, row bits, span IDs and terminal flags are compared with the independent RFV2 decoder and two-predecessor layout computation.

For two six-glyph `AVATAR` spans (row 13, origins 7 and 100), with take always asserted:

| Event (renderer clock index) | Same-font queued | Drained resident switch |
|---|---:|---:|
| First request accepted | 0 | 0 |
| Second request accepted | 1 | 35 |
| First glyph output | 19 | 19 |
| Last glyph of first span | 34 | 34 |
| First glyph of second span | 37 | 52 |
| Last glyph of second span | 52 | 67 |
| Boundary output gap | 3 | 18 |
| Extra clocks relative to continuous execution | 0 | 15 |

Thus the boundary gap is 6 versus 36 pixel clocks; the additional cost is 30 pixel clocks. Request-to-first-output clock-index difference is 19 on initial activation and 17 after this drained handoff. Do not confuse the three-clock initiation interval, end-to-end glyph latency and the incremental transition cost. The reader is naturally parked after the terminal glyph if the next request has not been queued; kerning history resets at each span boundary. The drain rule prevents the global config from changing while it can still affect any valid old glyph.

The experiment passed 84 cases: three same-font continuous baselines, nine drained ordered pairs, and 72 additional drained cases across single glyphs, normal text, direct-page/fallback characters, rows 0/13/20/31 and randomized take. All unstalled drained cases had an 18-clock boundary gap. Stalled cases check correctness, not a finite service bound under arbitrary backpressure. This measurement isolates the reader; the bank mux, config register selection, X scheduling, actual RAM inference and physical route are not part of the experiment. A real implementation may overlap some of the gap with solid paint or add registered selection delays.

The existing full font publication is fundamentally different: copying 1024 words takes at least 1024 renderer clocks (2048 pixel clocks, ~13.79 us), plus pipeline/ownership/publication overhead, and excludes flash loading, validation and repacking. That is almost an entire 2200-pixel-clock line even before overhead. Waiting for the VBI lease can add frame-scale latency. It is unsuitable as an arbitrary intra-line font-switch mechanism. An inactive bank can be loaded ahead of time; once admitted, a scene must not depend on flash fetches to meet a row deadline.

## Architecture comparison

| Approach | Extra resident BRAM for two / three fonts (retaining one stage) | Incremental boundary cost | Principal trade-off |
|---|---|---|---|
| One reader, bank select after drain | +1 / +2 | +30 pixel clocks measured at reader; integration TBD | Smallest change to reader; predictable additional service work |
| One reader, independently tagged ports and configs | +1 / +2 | Target 0 additional bubbles | More pipeline/control proof and timing work; same two logical reads/cycle |
| Two or three independent font readers | +1 / +2, plus possible private codepoint RAM | Potentially hidden by parallel issue; otherwise restart/fill | Duplicates lookup, kerning and pipeline state; requires ordered retirement/arbitration |
| Superset / compressed shared font | Depends on format and actual merged packing | Target 0 additional bubbles if already resident and mapping is pipelined | Format, mapping, kerning and compression redesign; not a drop-in RFV2 file |
| Replace active RAM from stage at every switch | +0 | At least 2048 pixel clocks for copy alone | Violates practical intra-line scheduling; stage publication is frame-boundary only |

### 1. Drain and switch: recommended first implementation

Maintain a small immutable font directory, with a 66-bit packed config (five 10-bit bases, 8-bit direct-page first ID, 3-bit fallback crop and 5-bit spacing) and per-font layout/identity metadata. Two or three fonts require 132 or 198 config bits in total, excluding publication metadata and any duplicated timing registers. A selected config mux and a 72-bit aggregate read-data mux (two 36-bit ports) are the primary incremental datapath logic. A two-bank read mux is roughly 72 one-bit 2:1 selections, potentially ~72 LUTs if independently mapped; a two-bank 66-bit config mux similarly represents up to 66 one-bit selections. These are illustrative logic-width estimates, not guaranteed mapped LUT counts. Add bank enables, state, config storage, font ID plumbing, and any needed registers. No DSPs are intrinsically required. Avoid putting a large late mux into an already critical BRAM-to-address path. Register selection at the correct request/response boundary, hold it through stalls, and measure any extra cycle cost.

A logical 2048 × 36 or 3072 × 36 memory is equivalent in capacity to two or three depth banks. Use the existing local 10-bit address plus bank bits instead of widening the arithmetic in `row_address.py` or merging bases into global addresses. Explicit banks retain the qualified local address and parity/data lane arrangement and make ownership visible. If using inferred depth expansion, inspect the physical mapping, output muxes, response alignment and cascade use; the old 1024-word audit does not automatically qualify it. Do not treat the two ports as independent font engines: the current reader consumes both simultaneously and sometimes needs two words from the same font.

### 2. Pipelined font tags: preferred optimization if needed

A global config change at the last issued codepoint is unsafe. The next phase can read the new glyph's Unicode map on A while reading a previous glyph's metadata on B; later phases can similarly combine different glyphs' row-index/pattern reads. In `packed_renderer.py`, the phase-2 map address uses the source request, metadata address uses `mapped_tag`, row/kerning bases and spacing use `desc_tag`, and phase-0 pattern address uses the earlier row-ID/read tag. Carry font identity through all relevant source/pending/token, metadata, row, pattern and kerning stages, select config fields for the owning glyph, and register the bank alongside **each** issued A/B address. Route each synchronous response using the corresponding delayed bank selector and hold it whenever the RAM read is disabled. A bank can service both reads when the selectors agree, or the two banks can service one each when they differ. Protect each span's kerning history and fallback semantics even when adjacent fonts have different metrics; prove history reset at the terminal-token boundary. Do not rely on a single shared bank selector or current command pointer to recover ownership of older responses.

This needs no additional logical memory reads or extra glyph issue slot in principle. With a two-bit font tag and unchanged three-phase schedule, target a 3-renderer-clock / 6-pixel-clock output gap across a queued switch. This is a design target, not an observed result. Register configuration selection early and validate stalls, bubbles, back-to-back one-glyph spans and bank-response hold behavior. A new register inserted in a dependent memory feedback path may require rescheduling phases rather than merely adding startup latency.

### 3. Multiple font engines

Each independent engine owns both read ports of its own bank and has its own 3-clock glyph initiation interval. Two or three concurrently fed engines have ideal aggregate rates of two or three glyphs per three renderer clocks, not necessarily the same increase in composed output: X currently has one ordered glyph window, one codepoint read address and one output packet path. Parallel readers need codepoint bandwidth (additional read ports or replicated storage), separate pending mailboxes, bounded reorder/retirement storage, and ownership/flow control. Duplicating only the glyph reader adds its entire pipeline state, address/kerning logic and output arbitration per extra font; duplicating full X costs much more and is unnecessary for font selection. There is no independently mapped production-reader resource figure in this assessment: do not attribute the whole standalone UART demo's LUT/FF counts to the reader. Obtain incremental post-map counts on the same pinned backend before choosing this for throughput. It offers no intrinsic memory savings versus a banked shared reader.

### 4. Superset font / deduplicated dictionary

An unchanged RFV2 image allows up to 256 glyph IDs, a 2048-byte row pool, 512 row patterns in two 256-entry banks, 32 crop classes, 32×32 kerning classes, one spacing value and one mapping per Unicode codepoint. The production packed adapter is narrower still: two pages (overlaid U+00xx and a U+25xx direct page of at most 15 local glyph IDs), with 256 mandatory overlay pattern slots. Two fonts mapping the same codepoint differently require an extra font namespace. The independent source fonts already differ in spacing (4/3/2) and kerning tables; Regular uses 32 left classes and 31 right classes. ChiKareGo2 has zero nonzero kerning entries, but that does not make its Unicode/spacing semantics equivalent to the others.

Actual table inventory, with row-pattern union computed from the lower 21 bits of every packed dictionary word (including padding patterns):

| Pair | Glyph records before dedup | Shared / union distinct patterns | Row-pool words (sum) | Overlapping mapped codepoints |
|---|---:|---:|---:|---:|
| Regular + Small | 176 | 55 / 343 | 484 | 87 |
| Regular + ChiKareGo2 | 264 | 33 / 363 | 640 | 72 |
| Small + ChiKareGo2 | 264 | 41 / 205 | 532 | 72 |

All three have 352 glyph records, 828 summed row-pool words and 418 union patterns. Simply concatenating glyph IDs exceeds 256 for either ChiKareGo2 pair and all three (before any proven identical-glyph deduplication). The Regular/Small pair's 1934 source row bytes fit the original row-pool limit, but the ChiKareGo2 pairs' 2559/2125 bytes do not before compression. A hypothetical shared dictionary plus existing glyph records and unchanged row pools costs 1003, 1267 or 1001 words respectively, before kerning/maps. Even the two smallest totals leave only 21/23 words in one bank, insufficient for the existing 128-word kerning table. These are partial storage estimates, not lower bounds for arbitrary compression or valid merged RFV2 images: dictionary bank constraints, overlay mapping, fallback semantics, crop metadata, and remapping row IDs can increase the cost; deduplicating glyphs/row streams or redesigning tables could decrease it. A scene-specific subset could reduce storage further, but would couple font artwork to scene content, complicate independent replacement, and require explicit restrictions on dynamic text.

The small fonts' many padded patterns suggest opportunities for a redesigned shared dictionary, but there is little reason to pay that engineering cost today just to save one or two plentiful BRAMs. Revisit if resident font count or other hardware subsystems create actual BRAM pressure. Host-precomputed positioned glyph IDs are another possible redesign (remove runtime mapping/kerning reads) but would give up the present raw-Unicode executable scene contract; not recommended solely for switching fonts.

## Scene format, admission and publication

- The current 9-byte text descriptor has fields through bit 66; bits 67–71 are reserved and rejected if nonzero. A two-bit font ID fits in bits 67–68 without growing the 64-entry descriptor memory. Introduce a versioned scene ABI (old RDC2 remains valid with default font 0), propagate the ID from compiler through loader, Y span resolution, X command queues and reader requests, and validate against the resident directory. The existing coalescing style includes source descriptor and background, so per-descriptor immutable font choice need not add a new coalescing key; verify all paths. The scope is font per object/visual line, not arbitrary mixed fonts inside one wrapped line. Rich text could later split runs and explicitly define cross-font baseline/kerning semantics.
- Compile each text object's wrap, width and vertical lifetime using its selected font, preserving native heights 32/21/16. The current hardware row check is against the 32-row storage envelope; the compiler must enforce the font-specific lifetime, and the loader/admission contract must reject incompatible descriptors. Include font IDs, layouts, line heights and ordered slot mapping in a versioned scene binding (the existing single 32-bit layout field does not distinguish a set). Current layout signature excludes line height and artwork; line height is external metadata, so bind it explicitly. Keep each config and bank immutable for the full admitted frame. Reject nonresident IDs and incompatible replacements before activation.
- Current `CompositionWork` charges `64 + endpoints + 3*(commands+1) + 6*unicode_tokens + 40*text_commands + packet_bound` for text rows. The implementation itself labels this a candidate, not a formally established production admission certificate. The font-switch bound must count changes between issued TEXT commands (not between visual objects; occlusion can split/reissue a descriptor, and intervening solids do not necessarily drain the reader). A conservative starting candidate is existing cost + 15×switch_count renderer clocks, plus explicitly budgeted selection/control overhead; prove that the extra cost composes with existing service/backpressure accounting before using it as a guarantee. It is not yet proved that 15 is a complete integrated worst-case increment. With no further overhead and a hypothetical pre-switch cost of 900, 12 changes consume the remaining 180 clocks of the 1080 candidate budget; 20 changes cost 300 clocks (600 pixel clocks). Do not consume the 20-clock handoff reserve. The existing 40-clock per-TEXT allowance might already absorb some drain work, but no credit should be claimed without proof. Keep same-font queued behavior; no font penalty for solid-only rows. Do not assume every scanline can admit all 64 text lines.
- Preserve a common staging BRAM for serial font preparation, validate candidate per slot, and publish only under the existing exclusive frame lease. The raw copy of one 1024-word candidate fits the existing nominal two-line copy window (2200 renderer clocks), but total service/lease overhead must be checked; two or three copies cannot be assumed to fit alongside scene replay/other service or existing timeouts. A pointer-swap directory with N+1 interchangeable banks could instead publish a staged replacement by changing the active slot mapping at quiescence, avoiding destructive replay; requires separate loader/repack ownership, physical mapping and atomic directory/scene proof. Layout-changing replacements require a coordinated scene/font transaction; do not silently combine incompatible generations. Keep flash writes, frame leases and physical validation subject to existing authorization.

## Validation and next step

Implement a two/three-bank reader adapter and drained-switch issue rule first, with no changes to single-font RFV2 payload packing. Test alternating one-glyph spans, all font pairs, same-font no-bubble behavior, missing/direct-map characters, kerning across span boundaries, clipping, stalls, and native heights. Assert exact per-bank addresses/response ownership and zero writes to resident banks while leased. Verify mixed-font scenes against independent RGB444 reference frames; prove composition and geometry deadlines at admission including adversarial alternating spans. Then compare incremental mapped LUT/FF/BRAM and setup/hold results on the maintained OpenXC7 recipe, with data-lane/enable/cascade audits. Only then consider authorized physical qualification, including compatible updates while other fonts remain resident. Optimize to tagged overlap only if the measured integrated admission cost justifies it.

Source locations: `projects/raster-engine/firmware/fpga/rounded_top.py`, `fpga/{demand_packed_x,demand_span,demand_compile,demand_loader,composition_cost,font_ram_commit,demand_font36_image}.py` under raster-engine, and `tools/fpgatool/examples/hardware/font_v2/{packed_renderer,types,memory,row_address}.py`. Historical standalone UART resource counts include unrelated logic; no fresh synthesis or board access was needed for this assessment.

Reproduction (prepared native Pypeline environment, from repository root):

```sh
cd projects/raster-engine
# Set PYTHONPATH to the prepared Pypeline runtime as necessary, plus
# this checkout's raster root and tools/fpgatool/examples.
python experiments/measure_font_switch.py
python -m unittest fpga.test_demand_font36 fpga.test_font_line_height -v
```

Actual execution used the primary checkout's existing fpgatool `.venv/bin/python` and this worktree's `PYTHONPATH=$PWD:$PWD/../../tools/fpgatool/examples`. The experiment passed 84 cases and the focused suite passed 9 tests. An earlier broader direct-host invocation also included font-commit tests: those and imported legacy hardware tests failed during setup because the primary Python 3.12 environment lacks `distutils` required by PipelineC's `SYN` import; the nine relevant reader/line-height tests passed in that invocation as well. No production source was changed; this is a host-environment limitation, not evidence of a font-commit logic regression. The full pinned project suite, new HDL, synthesis, routing and physical tests were not run for this documentation task.
