# Task #74 — consolidation checkpoint (qualification blocked)

Baseline: merged dependency revision `029480487026775b754a8379cc1861f0427135ae`.
This is a partial implementation checkpoint, not definitive qualification or
a promotion of the current kitchen-sink or raster build.

## Completed source changes

- One authoritative live Nix target registry, 27 owner-local entrypoints; both
  named CLI engines use the evaluated projection and shared Python admission.
  Historical recipe data is retained unchanged. The migration-only historical
  scanner is no longer used for ordinary target discovery. All 27 targets
  compare exactly with the historical definitions except the enumerated UART
  echo source closure change (and the kitchen-sink alias already authorized in
  #73). Build/qualification identities use the canonical live projection digest.
- UART RX framing and TX transition are shared by the registered transport
  and queued-echo/mailbox policy. Standalone echo and mini-filesystem demo use
  that policy. Explicit receive phase selection preserves historical latency;
  the registered transport retains its separate sampled-request and ack ABI.
  The historical `hardware/uart.py` implementation is retained because the
  production raster and comparison machine still consume it.
- `nix/packages/video-mouse-component.py` (86 lines) removed;
  `video-component.py` now owns both synthesis profiles. The mouse-specific
  enable transform and `-nosrl` remain explicit. No video timing or pin
  contract is intentionally changed.

## Evidence and limitations

Host checks passed: 16 recipe, 12 Nix target, 9 manifest, 8 private Vivado,
36 qualification, 7 registry projection, and 13 targeted native hardware
tests. The UART historical comparison includes 145,813 production cycles
with zero mismatches, plus false starts, framing errors, contention, rollover
and the 1289-cycle pixel-clock mailbox divisor. Offline all-system flake
evaluation passed; that is not synthesis, route, packing or physical evidence.
No new physical access, destructive flash operation, baseline promotion,
compiler pin change, timing-model change or store cleanup was performed.

Verified without changing the retained artifacts: eight definitive bitstream
hashes, 1072 raster protected inventory files, 63 composed software files,
and seven composed physical evidence files. Protected inventories retain
SHA-256 identities `de1350a06df12835f5e256a83ab911926c7024bbebf0490298082948c0b102f1`,
`114c8bc75f7b0d03a6ee2b3327367abdcdbb52dd97bef0b0f18e10e830647367`, and
`15e5dca22dc6a7da24ee85ffca67f4684810ceda1f4ab5ed8c6b12fed0573357` respectively.
The earlier composed bitstream `c2f9a9e3d01cc9ca6725daa4a1d890821f304cbd30390fd9fbb95d03bac9a33a`
had passing software evidence and partial supervised physical evidence;
controls and video-and-mouse remain pending. Do not attach those observations
to a new artifact. Raster #61 candidate
`1c16123ea62971b18fa535c4007809181d9fe00f45d24d315c06e707347a6b72`
also remains physically pending; the original production bitstream is retained.

Fresh build admission failed before realization with `Podman API is not the
running rootless local machine`. Host available storage was approximately
25.2 GB, only 5.2 GB above the 20 GB reserve. The previously measured raster
cold realization requires approximately 11.92 GB growth, excluding any extra
headroom required by the current hard quota. No cold or warm timing/reuse
benchmark is claimed for this revision. Do not bypass the adapter, provision
a new VM, or delete protected evidence to fit the build.

## Remaining duplication and retirement conditions

| Area | Remaining implementation | Retirement gate |
| --- | --- | --- |
| UART | Historical UART, raster diagnostics and scene diagnostics; registered transport and queued policy have intentionally distinct handoff contracts | Migrate active raster diagnostic consumers with explicit divisor; native packet, generated HDL, timing, byte identity or authorized physical requalification; keep frozen T25 oracle |
| User I/O | Pypeline button/chaser/scan and Verilog button/chaser/scan; Pypeline pressed/released/repeat has additional behavior used by flash and raster consumers | Preserve all distinct event contracts, compare actual generated cycles and mapped CDC, then qualify shared source; retain independent test oracle |
| VGA/mouse | Legacy board wrappers, shared generator/cursor functions, and platform wrapper; separate video-machine integration adapter | Preserve alternate modes, lock release, pixel enable, open-drain PS/2 and frame alignment; qualify mapped and routed outputs before deleting wrappers |
| Build | Legacy execution for most named targets, generic Nix stages, private Vivado adapter, component linker and specialized video/kitchen-sink integration | Route each remaining target through equivalent stage ABI and verify acceptance, parity, destructive flash boundaries, CLI and simulation behavior before retiring old execution |
| Historical data | TOML/JSON recipe references and monolithic T25 comparison | Frozen evidence only; do not modify or remove while required to interpret protected attempts |

The retained old code and new shared mechanisms mean that total source lines
need not decrease yet. This checkpoint does not meet the complete retirement
objective. Asgard and unrelated workflows are not modified. Strict additive
physical preservation is not claimed.

## Resume and rollback

Establish the authorized running rootless Podman connection, measure the
complete host/guest inventory and enforce a matching capacity lease. Realize
UART mapped ABI and video HDL checks, current composed bars and black route/
accept/pack, representative OpenXC7 and private Vivado builds, then raster
production replay. Verify unchanged component identities and measure cold,
warm and replacement cases within the admitted quota. Acquire explicit
physical authorization and the board lease only after the exact candidate
passes its software gates. Record echo, controls, video/mouse, raster display
and separately authorized asset replacement as applicable; restore the
qualified board configuration, protect exact evidence and promote only after
all applicable requirements pass. Never infer success from older evidence.
Rollback by selecting the recorded source revision and protected bitstream
under the normal authorization procedure; no in-place evidence rewrite.

## Measured source inventory

Tracked files under `nix`, `tools/fpgatool`, and `projects/raster-engine`;
physical lines including blanks and comments. Hardware covers HDL/Pypeline and
machine contracts; tests are classified first; build counts include recipe data
and scripts but exclude raster experiments. Documentation includes this table.

| Category | Files before | Files after | Lines before | Lines after | Delta |
| --- | ---: | ---: | ---: | ---: | ---: |
| Build and supporting code/data | 270 | 290 | 48125 | 48125 | +0 |
| Documentation | 47 | 48 | 7535 | 7655 | +120 |
| Hardware | 228 | 230 | 34407 | 34509 | +102 |
| Tests | 178 | 179 | 22776 | 22865 | +89 |

The increase in hardware lines reflects the retained historical UART plus the
new shared mechanism. No net source reduction is claimed.
