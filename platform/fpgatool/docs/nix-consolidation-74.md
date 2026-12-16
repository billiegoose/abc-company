# Task #74 — consolidation checkpoint and qualification evidence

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
No destructive flash operation, baseline promotion, compiler pin change,
timing-model change or Nix store garbage collection was performed.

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

### Realized implementation and supervised qualification

After operator-authorized cache cleanup (9,638,428,672 bytes reclaimed from
npm and uv), the existing rootless Podman machine was started. The existing
Nix store was retained. The guest hard quota was increased with operator
authorization to 39,968,030,720 bytes; the 20 GB host reserve was unchanged.
Missing NARs were verified by size and hash on import. A mapped UART register
name collision was corrected without weakening the register audit.

| Realization | Result |
| --- | --- |
| UART mapped ABI and video HDL checks | Passed |
| User-I/O check | Passed |
| OpenXC7 Blink | Packed successfully |
| Composed bars and black | Routed, accepted and packed |
| Composed behavioral proof | Passed |
| Raster runtime | Cold implementation and warm canonical export passed |
| Raster native font and scene tests | 12 passed |
| Raster exact HDL replay | Incomplete: simulator compilation exceeded the 1800 s command timeout |
| Fresh private Vivado representative build | Not performed; existing 2024.2 image confirmed present |

The composed bars bitstream `1bedfdc8543768b1e82ecbca94bae87f5d64237dfd2c1ca12463f08f8037f539`
was built at `4f7fe1b6a5ea988df758b2b194336d72f7f87b20` and its software
qualification independently replayed. Modeled system/pixel clocks were
202.388/191.388 MHz, with zero hold violations, 682 LUTs and 598 FFs.
The black configuration was separately accepted and packed; full bitstream
SHA-256 `bff3ce297d57eedc500747ea493c80683c6a03de0f99e075a9ab67dda3922eec`.
These are modeled OpenXC7 results, not vendor signoff.

Under APPLEPIE authorization the exact bars bitstream was loaded into
volatile SRAM, device and DONE verified, and the UART returned the exact
six stimulus bytes (`414e414e4121`) at 115200 baud, 8-N-1. The operator
confirmed all nine manual observations covering switches, LEDs, display,
buttons, video, mouse motion and clicks. All three physical test groups
passed. This is a separate supervised record, not a fabricated interactive
CLI qualification receipt. Original production raster SHA-256
`de4af5aec4acc95be1b27c010c3532db666c79c3bbbf102c78301ecc566fd1c2`
was restored, DONE verified. The operator reported a blank display both before
and after the test. Raster display functionality and quad-enable register
state were not independently verified. No asset writes or erases were
performed; check-in was requested with no unresolved operation.

The raster runtime artifact SHA-256
`bb13510274b1db747a23a21d26d683cf2d15269746abda98d48970c5b7edcec0`
was reproduced across cold implementation and canonical warm export.
Compared with the protected #61 artifact, the mapped and routed netlists,
FASM, packed frames and configuration digest
`b8669dedf7e3bc46c0b68fe098f860e2e6f821501eff8c7e3a3e0c17cfc7ac75`
are identical. Exactly five header bytes differ; all 2,191,960 configuration
bytes agree. Modeled pixel/renderer clocks 171.438/76.505 MHz, zero hold
violations, 9144 LUTs, 8932 FFs, 44 BRAM18 equivalents, zero DSPs.
This establishes configuration reproducibility, not a new behavioral or
physical pass. Both diagnostic packet-specific native tests also passed.

Protected roots below `$HOME/.local/share/abc-company/fpga/evidence/`:

| Root | Files | Inventory SHA-256 |
| --- | ---: | --- |
| kitchen-sink-composed-74-4f7fe1b | 64 | `ad4b587d17c48b17d35a8fd213c3b31aaf461fd3d1501aa99d25670b2873543e` |
| kitchen-sink-composed-74-physical-4f7fe1b | 7 | `9bb330e8ad60bc77fc70fb2908385df58cc0f6e43023bcb057bea1b39032e001` |
| raster-runtime-74-2327966 | 1060 | `ffdba74af28c116da5db061a220538ac052f79c0cb8c07f9b93be593eda7f862` |

Supervised physical record SHA-256:
`4d66f8e65b42e869cca6cf46f45cb45cef491f2f646c69979544b20a7832fa09`.
Composed software qualification SHA-256:
`326c97afe19becb3af9d279705c7492d389573fd05dcd91a1325a733b9df38aa`.
The standalone shared user-I/O binding experiment was evaluated but never
realized or cut over. Commit `2327966` was explicitly reverted by `171f832`,
restoring the exact physically qualified source tree before this documentation
update. The raster evidence retains its actual build revision, not a rewritten
identity. No new standalone target or parallel binding implementation remains.

Remaining host free space measured 22,522,621,952 bytes after evidence
protection, only 2,522,621,952 bytes above reserve. The current guest quota
and measured cold writer bounds are incompatible with another cold build.
Do not bypass admission, delete protected evidence, or infer physical passes
from an unchanged implementation. No definitive baseline promotion, complete
cold/warm/replacement timing benchmark, or fresh private Vivado pass is claimed.

## Remaining duplication and retirement conditions

| Area | Remaining implementation | Retirement gate |
| --- | --- | --- |
| UART | Historical UART for the frozen comparison; registered transport and queued policy have intentionally distinct handoff contracts | Complete raster exact HDL replay; inventory remaining historical consumers, retain frozen T25 oracle; do not erase distinct protocols |
| User I/O | Pypeline button/chaser/scan and Verilog button/chaser/scan; Pypeline pressed/released/repeat has additional behavior used by flash and raster consumers | Preserve all distinct event contracts, compare actual generated cycles and mapped CDC, then qualify shared source; retain independent test oracle |
| VGA/mouse | Legacy board wrappers, shared generator/cursor functions, and platform wrapper; separate video-machine integration adapter | Preserve alternate modes, lock release, pixel enable, open-drain PS/2 and frame alignment; qualify mapped and routed outputs before deleting wrappers |
| Build | Legacy execution for most named targets, generic Nix stages, private Vivado adapter, component linker and specialized video/kitchen-sink integration | Route each remaining target through equivalent stage ABI and verify acceptance, parity, destructive flash boundaries, CLI and simulation behavior before retiring old execution |
| Historical data | TOML/JSON recipe references and monolithic T25 comparison | Frozen evidence only; do not modify or remove while required to interpret protected attempts |

The retained old code and new shared mechanisms mean that total source lines
need not decrease yet. This checkpoint does not meet the complete retirement
objective. Asgard and unrelated workflows are not modified. Strict additive
physical preservation is not claimed.

## Resume and rollback

Resume with a new measured capacity admission. The existing Podman machine
and private Vivado image can be reused. First complete exact raster HDL replay,
then representative private Vivado realization and the remaining actual source
retirement gates. The current composed physical observations are scoped to the
exact recorded artifact. Re-run affected checks after each integration change;
require fresh physical authorization for changed configuration or any flash
asset replacement. Preserve the current and historical evidence and keep the
20 GB host reserve. Compare component receipts for reuse and measure bounded
cold/warm/replacement cases before claiming a performance improvement.
Rollback by selecting the recorded source revision and protected bitstream
under the normal authorization procedure; no in-place evidence rewrite.

## Measured source inventory

Tracked files under `nix`, `platform/fpgatool`, and `projects/raster-engine`;
physical lines including comments and blanks. The inventory excludes ignored
build artifacts. Net tracked source change includes the retained historical
implementations; no net reduction or complete retirement is claimed.


Measured against merged main `46cb708`, at task commit `25043ea` (before
this documentation update), using `git diff --no-renames --numstat`:

| Category | Changed files | Added lines | Removed lines | Net |
|---|---:|---:|---:|---:|
| Hardware implementation | 9 | 310 | 194 | +116 |
| Tooling/configuration | 39 | 373 | 234 | +139 |
| Tests/checks | 10 | 123 | 35 | +88 |
| Documentation | 2 | 185 | 6 | +179 |
| Total | 60 | 991 | 469 | +522 |

The only deleted tracked file in this scope is
`nix/packages/video-mouse-component.py`. Against the original task baseline
`029480487026775b754a8379cc1861f0427135ae`, the net increases are 116 hardware,
1259 tooling, 375 tests and -60 documentation lines; that comparison also
includes intervening main-branch changes and is not attributed solely to #74.

### Standalone user-I/O consolidation after #76

The maintained `fpgatool/led-chaser` recipe now consumes the exact OOC user-I/O
component also linked into the kitchen sink. Both public engine selections
dispatch through the linked Nix machine adapter. The historical native entry
remains an explicit direct-source/reference path, not the named implementation.
All 27 registry entries match their historical fields plus enumerated migrations.
The standalone map, route, acceptance, pack and retained behavioral proof
passed end-to-end named software qualification at `9a0c8aa`. Modeled system
clock 205.4653778076172 MHz against 100 MHz, zero hold violations; 1536 reference
vectors and production debounce/pin checks bind to the shared component.
Exact standalone bitstream SHA-256:
`3b58b1b928f1d04d02b1cb2df7eeec5730a46475e7f86ef219d6f3bc60475343`.
Build manifest SHA-256:
`4f71ab0d1066b1fb5cb92d4b1b67961561ebf665ee4105e10b7b3d4b5c9ebde1`.
Software qualification SHA-256:
`66d7c4f0548e83b2f3de72d6f437206f7f74f2507906433b9cd462e30dedaa54`.
Physical observation of this standalone configuration remains pending.

The shared binding refactor rebuilt composed bars and its behavioral proof.
Mapped netlist, routed netlist, FASM and configuration frames are byte-identical
with the physically reviewed composed artifact. The full file SHA changes
from `1bedfdc8543768b1e82ecbca94bae87f5d64237dfd2c1ca12463f08f8037f539`
to `bd8576b2acc6cace3da055b96b4a185793671fa43709ddf1afb8ba456fe025ec`;
only the date/time header differs. All 2191964 bytes beginning with the sync
word match (SHA-256 `12c474b1a4f52af2523ef044f79ec1d0d44f0638eb28e6eb24804a60c3612e44`).
The previous physical receipt is not rewritten or reassigned to the new file.
Deterministic serialization is deferred to a separate task per operator.

Current host capacity is approximately 44.6 GB free. The raster profile is
still gated on enforced guest quota headroom; host space alone is insufficient.
Routine reclamation also holds on a historical fault-injection directory
without attempt.json. No quota guard was bypassed and no protected evidence
was removed. Fresh private Vivado, exact raster HDL qualification, and standalone
physical observation remain outstanding. The Blink camera host regression
requires Pillow, absent from the current Python environment.

### Authoritative peripheral libraries (superseding the earlier candidate evidence)

At `f24f950` Blink became a compile-time factory accepting clock frequency
and full period, rejecting fractional or zero half-period cycles. UART framing
is shared by the transport and queued-mailbox policies; the previous complete
UART implementation is retained only as a test oracle. The old import path
is a compatibility re-export. The queued policy still selects its historical
receive sampling phase; this is not evidence of identical CDC semantics to
the independently verified transport. Retiring that compatibility phase
requires explicit raster and monolithic behavior requalification.

At `d4aaaf9` the handwritten `button_debounce.v` was deleted. The user-I/O
machine consumes the elaborated Pypeline button component, with the existing
level-only consumer contract and independently verified two-stage CDC.
The generated full-event component also supports press, release and repeat.
Native button tests, all 1536 chaser/display HDL vectors, four-state power-up,
and mapped synchronizer/pin checks passed. The redundant full-duration HDL
simulation was abandoned after simulator/toolchain overhead; no passing
result is claimed for it. The native library suite passed all seven tests.

The following newly built artifacts passed implementation acceptance:

| Target | Full bitstream SHA-256 | Modeled clocks (MHz) |
|---|---|---|
| LED chaser | `92c950046d69515cd9ba20db82085986d22fa800307782974110bc3265ec073c` | sys 206.740 |
| Composed bars | `f83b6df2f4fd2b4d5a2c81c2c2e99f93d6150300ec5e50c5b25bd49267947093` | sys 189.143, pixel 195.427 |
| Blink | `bbdab44a9708a7e8f921a658a33cc5312fd614dde8057513a20e94165667e459` | sys 261.849 |

The composed behavior proof and UART component checks passed. Registry,
recipe and UART serial fixture host suites passed 36 tests. The parameterized
Blink reference is separate from the historical fixed implementation;
current ordered RTL identity, fixed-mode GHDL elaboration and native counter
checks passed. These new artifacts have not been physically qualified, and
prior physical receipts remain bound to their original artifacts. Raster
quota admission and the changed private Vivado receipt remain unresolved.

## Consolidated peripheral physical verification — 2026-12-09

The exact implementation artifacts built from the clean consolidation source at `758c145` were loaded into Basys 3 volatile SRAM (XC7A35T, IDCODE `0x0362d093`) under APPLEPIE admission. The operator confirmed each observation. No persistent flash or asset writes were performed. Kitchen sink remained running at check-in.

| Target | Programmed bitstream SHA-256 | Supervised result |
| --- | --- | --- |
| Blink | `bbdab44a9708a7e8f921a658a33cc5312fd614dde8057513a20e94165667e459` | PASS: steady 0.5 s on / 0.5 s off |
| LED chaser | `92c950046d69515cd9ba20db82085986d22fa800307782974110bc3265ec073c` | PASS: LED and segment motion, switch inversion, direction, speed, pause and resume |
| Composed kitchen sink (bars) | `f83b6df2f4fd2b4d5a2c81c2c2e99f93d6150300ec5e50c5b25bd49267947093` | PASS: stable 1080p bars and geometry, mouse movement and click colors, concurrent board controls; UART exact `414e414e4121` at 115200 8N1 |

Protected evidence: `$HOME/.local/share/abc-company/fpga/evidence/task74-consolidated-peripherals-758c145-physical`, 15 files, 6,584,373 bytes; inventory SHA-256 `cfb95f0d9e238e985757106997440db22bca271d7d3239404434d45833747ec3`. This includes the actual programmed bitstreams, detection and load transcripts, authorization records and operator observations. Supervised record digests in table order: `cfb58ca7f4a8ba6b6f4832cdcd8ad07e9187075341ec9e83f501a657a8c6c030`, `92bb6320e1e9bebd1e633b35a95e0f640785303101cc6f97c0d691a8a3d20517`, `f703ba9b632e75c4d90c16dd315f776badb7a5f2afcbea0dccf49a150363a929`.

Fresh named Nix builds passed implementation acceptance for all three targets. Named behavioral qualification passed for LED chaser (`8faa82fadf47c9674fbd549e2b1047c5501db563b67896f8573f5d6b6be54b2f`) and composed kitchen sink (`dff26f8fde53c30d5fea67a6706f850150c987c1bd96f2f3ee336a39b6f3d0c6`). Blink's named behavioral wrapper exited 127; the independent native and generated RTL checks passed earlier. This is supervised physical evidence, not a promoted standard qualification bundle; no camera-based Blink qualification or automatic promotion is claimed. Existing raster capacity and private Vivado enrollment blockers remain unchanged. The operator-approved deferral of the redundant production-duration button HDL replay remains recorded; the actual consolidated buttons passed physical testing in both machines.

## Raster reproduction after peripheral consolidation

Cold Nix realization at `f25af67`, attempt `a4ba286852a24a26a64268390f3355da`, passed with the Podman backing on `/Volumes/Extra Storage`. Both packed FASM (`49241bfb2137d900be89467205d59e3e176fed2d407e43492eecefba8509b6b6`) and configuration frames (`35dca22c472b174e4d7e0d58a63efffe92b7e3590fd843c08c186ab99af22297`) are byte-identical to the preserved pre-consolidation raster build. Independently parsing both Xilinx bitstream headers and comparing the entire payload established exact equality (payload SHA-256 `87d2d42e787300a3dc95b3b52237a4bfd668e9bf6f286bb9928a60229973effe`). Only the date and time fields changed. New bitstream SHA-256 `39db861adcfac6a6f5f58950a745577d0f1842e03acd5e8f89270f2297ef57ae`. Timing acceptance passed: pixel 171.438 MHz, renderer 76.505 MHz. This establishes hardware configuration equivalence; no fresh physical test is claimed or required solely on account of the library consolidation.

Evidence: `$HOME/.local/share/abc-company/fpga/evidence/raster-runtime-74-f25af67`, inventory SHA-256 `720809fd3f5e06f72ac4b0e8888a868dd48740e25957020841fd21eaebca61e4`. The original internal Podman disk is retained for rollback; the migrated external disk was verified byte-equal before starting the VM. The deterministic outer bitstream header remains separately deferred.
