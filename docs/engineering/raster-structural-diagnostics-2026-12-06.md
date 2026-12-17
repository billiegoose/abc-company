# Raster runtime structural diagnostics — 2026-12-06

Task 49. Advisory investigation only; no renderer changes, synthesis rerun, physical FPGA access or new qualification claim.

## Input and reproducibility

Analyzed main at `44060da` using the separate research analyzer at `6ff8b4254572cb1257b0111ae443d27086e5e870`. The input is the actual transformed route-input `pipelinec/top/top.json` from Task 48 attempt `raster_engine_runtime_20261205_195954_2b8f0fdd73cc408d9a09bcf44767a487`, in worktree `yardmaster-abc-company--a48e672f79e11efa`. Its manifest reports success. The 337 source identity entries were checked against this checkout (including hashing the font symlink target string); the only difference is `tools/fpgatool/toolchain/openxc7/transforms.py`, whose later change adds acceptance-only padding handoff validation. The runtime recipe and declared design inputs are unchanged. Reusing this existing mapped artifact avoids a redundant expensive build. The mapped netlist and timing report also have the same hashes as the canonical November 30 runtime-font reproduction; this is not an independent held-out validation case.

- Netlist SHA-256: `e0213f3c36422e3677907bbc0decbe47f2d17dd9c737630522c6513fa79f1e8d`.
- Timing report SHA-256: `2de3270ce0b9091d330f2b6c296b1567e9a275d2ba3ba53dca44b7bf8992eb3d`.
- Current workspace equivalent: `./fpga analyze /path/to/attempt/pipelinec/top/top.json --text --limit 15` (integrated December 17). See [structural analyzer guide](../../platform/fpgatool/docs/netlist-structural-analysis.md).
- Original reproduction: `python3 /path/to/research/tools/fpgatool/netlist_analysis.py /path/to/attempt/pipelinec/top/top.json --text --limit 15`; use `netlist_corpus.evaluate` to correlate with the sibling `timing.json` only after computing structural rankings.
- Analysis and ranking summary: 6.973 seconds, excluding subsequent hashing and timing correlation. 19,415 endpoint pins, zero reported undriven bits; analysis completed without rejecting unsupported primitives or combinational cycles. Renderer: 18,649 endpoint pins / 7,566 distinct endpoint nets. Pixel: 511 endpoint pins / 305 distinct nets. The remaining endpoints include JTAG and external outputs.
- All 20 tests matching `test_netlist_*.py` passed in the research checkout (including existing compression tests).

## Structural hotspots

| Area | Structural evidence | Interpretation |
| --- | --- | --- |
| Font layout publication | 18 primitive stages, 60 cone cells, max upstream fanout 6; depth rank 1–4 of 7,566 | `fpga/scene_assets.py:151–156` nests two `layout_step_hw` calls before publication; witness into `fpga/font_ram_commit.py:69` contains 16 CARRY4 cells and two LUT2 cells. Candidate for separating arithmetic stages if future changes require it, not an established timing defect. Dedicated carry propagation is not equivalent to a general routed LUT stage. |
| Vertical geometry / overlap | Largest cone 564 cells, depth 13, upstream fanout 698; cone rank 1–3 of 7,566 | `fpga/demand_y.py:624–627` output/fault selection, span resolution (`fpga/demand_span.py:144–148`), and streaming overlap (`fpga/demand_y.py:104` and `377–378`) dominate several rankings. Some represent shared control rather than distinct problems. |
| Frontier and fixed-bank controls | Non-clock fanouts 623, 509 and 508 in endpoint-frontier and queued-write logic; maximum design non-clock fanout 698 | Investigate localized enables in `firmware/fpga/endpoint_frontier.py:77–100` and `firmware/fpga/demand_fixed_banks.py:250–261` if physical congestion or future timing failures justify it. A high fanout rank alone is weak evidence: 762 distinct renderer endpoint nets share the maximum upstream-fanout score. |
| Pixel packet consumption | Maximum depth 8 (rank 1–10 of 305), largest cone 30, highest pressure at mask register enable | `firmware/fpga/demand_pixels.py:170–199`, FIFO read control near line 89, scanout fault aggregation. Preserve the already separated packet-length/color update logic and exact pixel timing. |
| Fault capture and JTAG | First-fault capture CE is renderer pressure rank 2; JTAG domains are shallow or have small endpoint populations | Not a reason to remove conspicuous fault reporting or optimize the slow JTAG domains. |

The highest renderer pressure score (61.522385) is on a span-group register reset path, not the deepest arithmetic path. The scores are dimensionless, and ranks compare endpoints within their destination domain. No arbitrary score threshold is treated as a warning or failure.

## Correlation with existing routed evidence

All four required clocks pass and the retained acceptance reports zero modeled hold violations. The narrow USER1 CDC exception remains separately documented in Task 48.

| Domain | Required MHz | Achieved MHz | Approx. setup headroom (ns) | Critical delay (ns) | Routing portion |
| --- | ---: | ---: | ---: | ---: | ---: |
| Renderer | 74.25 | 84.580902 | 1.64 | 11.823 | 9.580 ns (81.0%) |
| Pixel | 148.5 | 183.722214 | 1.29 | 5.443 | 4.218 ns (77.5%) |
| JTAG DRCK | 12 | 318.979279 | 80.20 | 3.135 | 2.535 ns |
| JTAG UPDATE | 12 | 1043.841309 | 82.38 | 0.958 | 0.358 ns |

The renderer critical path starts at a register shared by scene/font commit logic, crosses row priming and render/paint enables, and ends at the font BRAM `ENARDEN` input (`firmware/fpga/rounded_top.py:205–215`). The largest single routing segment is 2.190 ns. The pixel critical path starts at the frame scheduler's `timing[wanted][0]` and ends at a scanout RGB register clock-enable, through six LUTs. The latter belongs to the same general neighborhood as the structural pixel findings, but is not their highest-ranked endpoint.

Worst end of tied unique-net rank, as a percentage of the destination domain (lower is more extreme):

| Routed critical endpoint | Depth | Cone size | Fanout | Pressure | Match |
| --- | ---: | ---: | ---: | ---: | --- |
| Renderer font RAM enable | 4.243% | 6.503% | 22.284% | 20.182% | Cell + exact net alias |
| Pixel RGB register CE | 6.230% | 7.869% | 27.541% | 10.492% | Direct port only |
| JTAG DRCK status CE | 36.792% | 36.792% | 30.189% | 30.189% | Direct port + net |
| JTAG UPDATE request D | 50.000% | 50.000% | 50.000% | 50.000% | Direct port + net |

At a hypothetical top-5% union cutoff the renderer endpoint is selected by depth, but the pixel endpoint is missed. Both are within top 10% by depth. These are passing paths, not examples of actual timing violations. The report lists critical paths rather than the complete slack distribution, so the false-positive rate cannot be measured from this comparison. Rankings do not model routing distances, dedicated carry delays, clock relationships, sensitization or hold checks. Cross-domain paths were not used to judge prediction performance.

## Recommendation

Leave the passing implementation alone. If more margin is needed, start with the routed font-RAM enable path, then pixel scheduling. Consider registering or localizing producer/read enables only with a revised latency contract and exact behavioral comparisons. The deep font publication arithmetic and wide frontier controls are secondary research candidates, not mandatory optimizations. Improve the analyzer's presentation by grouping shared cones and related register bits, respecting carry-chain structure and clock targets, and keeping routing-dominated paths clearly distinguished when routed data exists. Validate warning precision on independent future builds with endpoint slack data before imposing thresholds or using the tool as an acceptance gate.

See `raster-unified-openxc7-2026-12-05.md` for the original implementation and acceptance evidence. No generated netlist was copied or modified; this report is the retained task result.
