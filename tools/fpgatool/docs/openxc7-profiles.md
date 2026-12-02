# Named OpenXC7 implementation profiles

`fpgatool-openxc7` uses the pinned default chip database. The generic adapter
keeps the normal PipelineC board hooks and automatic throughput sweep; a narrow
checked integration at the pinned compiler's final-top execution boundary
retains the generated Yosys script without running its combined final build.
The adapter invokes independent map, route, acceptance, and pack stages. The
recipe's route seed applies to final implementation; compiler characterization
uses seed 1. Explicit-registers mode selects the compiler's `--comb` path.
The original legacy direct-source command remains available for development.

`raster-openxc7` retains the physically qualified explicit-registers mapping
flow and the existing memory pin, BRAM logical projection/retention, resource
and package-equivalence gates. RFV2-corrected chip database selection is explicit
in its recipe and rejected by the generic profile. The RFV2 correction is not
a general DSP timing model; named raster builds reject nonzero DSP usage.

## Timing acceptance scope

The locked OpenXC7 toolchain-nix revision `9ab9e2d7f549e6665ccd2a3a94f75f1dafacf29f`
selects nextpnr `93b4a52731d006e1504fd6a455a5d820820e080f`. In that source,
`common/kernel/timing.cc` runs final timing analysis with `setup_only = false`
and clock skew enabled; `build_crit_path_reports` computes minimum-delay
violations for modeled register endpoints on same/related clocks.
`common/kernel/timing_log.cc` reports violations, while `common/kernel/report.cc`
does not serialize their count into the JSON report. Accordingly the named
acceptance gate requires a completed final-route transcript, matching final
clock frequencies and structured register-to-register critical-path evidence,
nonempty detailed endpoint evidence for every reported clock domain, and no
hold diagnostics. Cross-domain detail records between reported clocks are valid
coverage evidence, but asynchronous-only and unrelated-only records are not. An absent violation string
alone is not sufficient evidence. Detailed per-net arrival delays are not hold
slack and cannot independently prove hold coverage.

This is acceptance against the pinned timing model, not Vivado timing signoff,
complete CDC analysis, or proof that every primitive has a valid timing arc.
Unrelated-clock crossings and externally constrained I/O require separate
engineering review. The gate inventories all nonconstant mapped sequential clock inputs using
primitive-specific port contracts, including both BRAM/FIFO ports, distributed
RAM writes, SRLs, DSPs, and I/O registers. Reported clocks must resolve to actual
consumers by mapped aliases and transparent buffers. Unclassified primitives or
uncovered active domains fail closed. Clock-generating primitives are not
fabric register consumers; their dynamic configuration clock inputs are audited.

The sole profile-specific exception is raster's existing USER1 SPI CDC capture
bridge: a BSCANE2 USER1 DRCK drives a BUFG and exactly two FDCE consumers, one
capturing BSCAN TDI and one capturing a constant one, with common enable/clear
and no combinational feedback from either capture Q. The final transcript must
explicitly report no interior paths, and the report must show crossings in both
directions to modeled domains. This is not an interior hold pass. The manifest
records the two consumer identities and exception separately; generic builds
receive no such exception. Additional unreported domains fail.

Clock-free classification requires a conservative mapped combinational allowlist.
Clock-free designs report hold/setup not applicable rather than zero violations.

## Validation

The task 9 software-only blink attempt on December 1, 2026 (local time),
`fpgatool_blink_20261202_023407_a79596e44a4c474bbcf9ce57281ae924`, completed
all stages in a dirty development worktree. Routed clock 247.096619 MHz against
100 MHz required; modeled hold violations zero; XC7A35T device identity passed.
Bitstream SHA-256:
`70e9585451415544d26c151cd1fdfea343d687774757e3820da817733a1ba861`.
The 50,700,288-byte allocated attempt is retained in its original worktree.
The outer tool timed out after the build had finalized successfully; the
manifest, hash and process/container absence were subsequently verified.
The capacity lease was reconciled and released with 27,595,530,240 bytes free.
No board interaction occurred. The blink design exercised the automatic-sweep
path, but did not require additional pipeline stages.

The shared acceptance gate also passed the existing retained raster report
`raster_engine_20261130_234213_8a5aff77`, including all four required clocks.
This is a read-only compatibility check, not a fresh raster implementation or
physical qualification. Full new raster and remaining generic target builds
are deferred to subsequent qualification work.

Both profiles also audit mapped LUT, register, BRAM and DSP counts against
XC7A35T limits. Distributed RAM and SRL instances consume both general LUT
capacity (20,800) and memory-capable LUT capacity (6,400), using conservative
physical LUT costs per primitive (AMD UG474, distributed RAM configurations;
XC7A35T has 1,600 SLICEM slices). No sharing between independently mapped
instances is assumed. Unknown primitives fail rather than receiving zero cost.
The checks operate independently of the larger underlying routing database's
reported capacity. These are primitive-count gates, not a complete physical
packing or resource-mode equivalence proof. The final resource-count gate was
checked against the retained blink and raster netlists after the fresh blink
attempt; the immutable original attempt was not rewritten.

## Review round 1

The tightened clock-domain reconciliation and detailed endpoint checks pass the
retained blink and raster reports. Raster has four modeled domains and one
explicit USER1 capture exception, not a fifth hold-qualified clock. The revised
raster LUT count includes 116 memory-capable LUTs from 25 RAM64M and four RAM32M
instances, for 9,243 total conservatively counted LUTs. Regression tests reject
additional unreported sequential clocks, incomplete and unrelated-only endpoint
records, broadened USER1 exceptions, and distributed memory/SRL resource
exhaustion. No original attempt manifest or bitstream was changed.

## Review round 2

Detailed timing evidence must resolve against the actual packed/routed netlist,
not the pre-packing mapped netlist. Every reported scalar net, driver cell and
output port, and endpoint cell and input port must exist and share the same
routed signal bit. The gate records the verified net-record and endpoint counts
in `implementation_acceptance.detailed_timing_connectivity`. Clock-free
classification rejects any clocked detail event even when `fmax` is empty.

Read-only validation passed for all 7,967 detailed raster net records (20,660
endpoints) and all 34 blink records (65 endpoints). Regressions cover nonexistent
identities, disconnected ports, incorrect port direction, and contradictory
clock-free reports. The pinned final timing transcript remains the hold-verdict
authority; connectivity validation does not turn arrival delays into hold slack.
No fresh implementation or physical qualification was performed in this round.
