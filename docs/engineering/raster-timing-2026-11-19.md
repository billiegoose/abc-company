# Raster timing closure experiments

> Historical record recovered on 2026-12-01 from the task 1 verified archive and immutable stash. The original body below is preserved verbatim; original SHA-256: `44a861508ce315205b571620363ca0cbdca0d72bac96207a54694efa7e7a7623`. All resume instructions, board state, prior authorizations, current-source descriptions and artifact-retention assertions are historical, not current authorization or recovery instructions. The RDC2 and runtime RFV2 qualification records supersede this investigation. See `raster-runtime-assets-closeout-2026-12-01.md` for current evidence and retention limits.

Route 11 improved the full pixel-clock producer from 109.12 to 127.91 MHz.
The result still misses the 148.5 MHz clock for 1080p60. A streaming endpoint
prefilter then reduced the sampled row workload enough to move the producer
onto the computer's 100 MHz clock and keep VGA scanout at 148.5 MHz.
The split meets setup on both clocks. A reported font-write hold violation
keeps the build out of board validation.

| Routed measurement | Route 9b | Route 11 |
|---|---:|---:|
| GPU maximum | 109.12 MHz | 127.91 MHz |
| Computer maximum | 124.02 MHz | 120.60 MHz |
| GPU to selected RAM setup path | 5.02 ns | 4.62 ns |
| Selected RAM to GPU setup path | 9.45 ns | 7.68 ns |
| Computer to selected RAM setup path | 5.27 ns | 5.18 ns |
| RAMB36 / RAMB18 | 7 / 6 | 7 / 6 |

Route 11 restored the crop response register by rescheduling font port B,
registered asset publication and Y retirement, and separated X command capture
from validation. Its final limiting GPU path runs from glyph warmup control
through the serial Unicode directory selector. The limiting RAM response runs
from the font map response into the registered metadata request address. The
CPU RAM phase moved to 270 degrees, and the FASM encodes seven VCO cycles plus
four eighths at a 1 GHz VCO. The switched RAM paths remain separate clock
pairs in the pinned flow. Their reported setup delays do not establish
mode-aware hold coverage. The build was rejected by the timing check.

The exact staged source and routed evidence are preserved in
`out/validation/raster-timing-2026-11-19/route-11`. The source there predates a
subsequent X capture-enable cleanup and the streaming Y reader.

## Row production costs

The previous Y interpreter checked every endpoint serially while evaluating a
row. The streaming reader issues registered RAM addresses continuously while
it has credit. It captures the raw response, checks its Y lifetime, and keeps
only active 25-bit endpoint records in a four-entry register queue. In-flight
reads reserve queue credits. Starting or cancelling a row clears the queue and
its in-flight tokens. This preserves X order and removes repeated waits on
inactive endpoints.

| Amber workload, 13 sampled rows | Worst clocks |
|---|---:|
| Route 9b timing experiment | 1,874 |
| Route 11 command stages | 1,922 |
| One-record lookahead experiment | 1,666 |
| Streaming prefilter | 1,137 |
| Available at 100 MHz over one 2,200-pixel VGA line | 1,481 |

The 344-clock sampled margin leaves room for row handoff latency. The sampled
rows are workload evidence and give no worst-case bound on every valid scene.
The font reader still initiates a glyph every five producer clocks. At 100 MHz
that lowers sustained glyph throughput to 20 million per second. A full-width
span of repeated `,<` using the shipped font produced the correct 1,920 pixels
in 1,865 clocks at glyph row 13, which misses the 1,481-clock line budget. The
100 MHz split is a candidate for Amber and similar measured workloads. It does
not retain the full-rate producer's dense-text capacity.

## Split-clock candidate

The CPU domain loads persistent assets and runs Y and X. Font and scene RAM
accesses use the CPU clock. The existing three packet banks use a dedicated CPU
write port and VGA read port, and the palette uses the same arrangement. VGA
posts a row number with a synchronized request toggle. The producer holds its
result until the completed toggle reaches VGA, after the last packet write.
The row number and success flag are bundled data that remain stable across the
request or completion. Bank parity gives the producer and scanout different
addresses during a line. An unavailable bank at the handoff deadline blanks
the frame and retries during vertical blank. Palette reload waits until the
VGA read port has drained. Asset publication and its live reload acknowledgement
occur during vertical blank.

Focused tests passed for font decoding and five-clock issue, X cancellation,
Y filtering, exact sampled Amber pixels, restart across 132 offsets, and the
row writer/claim protocol. A generated-HDL simulation also passed concurrent
CPU writes and VGA reads of distinct RAM addresses.

The first complete split route (split-5) preserved the expected RAM geometry
and correctly connected font and codepoint responses. It reported 116.02 MHz
on the CPU clock and 124.35 MHz on VGA. The 8.04 ns VGA path added the packet
length to a running pixel total and used the terminal comparison to update
scanout controls. CPU writes to a codepoint and an endpoint BRAM also had two
reported hold misses, with the worst about 0.05 ns. The staged sources and
reports are in `out/validation/raster-timing-2026-11-19/split-5`.

The next revision encodes packet length minus one in three bits and uses the
fourth bit to mark the final packet. The producer computes that marker on the
CPU clock. The VGA side can stop prefetch from the marker and uses the saved
length immediately for its pixel countdown. The 24-bit storage width and
RD02/RFV2 files are the same. Five focused tests passed, including 1,920 exact
pixel and palette comparisons in the terminal packet format. The revised route
will check setup and hold again.

The first end-marker route (split-6) passes setup at 162.50 MHz for VGA and
106.92 MHz for the computer. The former 8.04 ns scanout path is gone. The
route has one remaining reported hold miss, about 0.03 ns from a computer
register to font BRAM DIADI6. Its bitstream is retained as unqualified
experimental evidence. The archived report gives CPU-to-VGA and VGA-to-CPU
path maxima of 2.58 and 2.03 ns, respectively. The two row handoff bundles hold
their data across the synchronized request or completion.

A second seed using the identical synthesized netlist achieved 145.58 MHz on
VGA and 126.50 MHz on the computer. It reported hold misses as well. An attempt
to fix the font input by relocating its launch register on the setup-passing
layout ran into `std::out_of_range` in the pinned nextpnr. Both the packed
checkpoint and the original netlist with physical placement constraints
triggered the abort. These attempts preserved the logical connections, clock
targets, compiler pin and timing profile.

The timing reports, exact staged source for split-6, and experimental routing
logs are under `out/validation/raster-timing-2026-11-19/`. The default demand
target still selects the combined clock design. No split candidate has passed
both setup and hold. Physical validation has not started.
