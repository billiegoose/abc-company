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
valid detailed timing data, and no hold diagnostics. An absent violation string
alone is not sufficient evidence. Detailed per-net arrival delays are not hold
slack and cannot independently prove hold coverage.

This is acceptance against the pinned timing model, not Vivado timing signoff,
complete CDC analysis, or proof that every primitive has a valid timing arc.
Unrelated-clock crossings and externally constrained I/O require separate
engineering review. Missing clock paths fail unless explicitly classified as
clock-free and verified against a conservative mapped combinational allowlist.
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
XC7A35T limits, independently of the larger underlying routing database's
reported capacity. These are primitive-count gates, not a complete physical
packing or resource-mode equivalence proof. The final resource-count gate was
checked against the retained blink and raster netlists after the fresh blink
attempt; the immutable original attempt was not rewritten.
