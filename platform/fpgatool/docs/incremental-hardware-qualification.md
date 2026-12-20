# Incremental mapped FPGA qualification and ticket authoring

This is the workspace-wide planning and implementation contract for substantial
FPGA changes. It extends the [design rules](../AGENTS.md), the existing pinned
[Nix stages](nix-developer.md), and [target qualification](qualification.md).
It does not establish a second build system or change the physical acceptance
contract. Simulation, mapped structural review, routed implementation acceptance,
and physical qualification are distinct claims.

## Applicability

Apply the gates below to new or materially changed synthesizable hardware,
including generated RTL: datapaths, state machines, arbitration/fabric,
capability or data stores, memory organization, buffering, replication,
pipelining, clocks, CDC/reset, and composition. A small source diff can change
large hardware structures; categorize by implementation risk, not line count.
Changes to compiler options, transforms, constraints, or resource inference that
materially affect the realized hardware also need the corresponding gates.

Documentation, host-only APIs/CLI, independent reference models, and test-only
changes that do not change hardware inputs need their relevant ordinary checks,
not new FPGA builds. Pure simulation harnesses without an intended hardware
implementation also do not acquire a board mapping requirement; testing an
actual hardware block in such a harness does not exempt that block. A genuinely
small hardware change may reuse existing mapped evidence only when exact
applicable hardware inputs and options still match, or narrow a fresh map and
analysis to its affected block. The ticket must explain why identity or limited
impact is established and what checks remain applicable. Changes to clocks,
memory inference, scaling, security/ownership boundaries or timing-critical
paths are not trivial merely because they are local. Use the manifest graph to identify affected targets.
Do not infer unchanged implementation from passing software tests.

An explicitly scoped feasibility/diagnostic ticket may finish with a measured
failure and a blocking follow-up if that is its stated deliverable. It must not
be represented as an implementation milestone passing the missing gate.
For a non-OpenXC7 backend that cannot produce a supported analyzer netlist
(e.g. private Vivado or Asgard's dedicated historical backend), state the
limitation at planning, preserve its existing pins, and specify comparable
mapped primitive, memory, connectivity, depth/cone/fanout and timing evidence
from that backend. Review any unavailable metric and its replacement explicitly;
do not switch compilers simply to obtain a report or claim that HDL synthesis
is technology mapping. Virtual-I/O or clock-free cuts can be map-only; they
cannot substitute for a routed clocked machine.

## Plan the implementation before coding

- Identify the eventual physical target (exact part, package, speed grade,
  backend/pins, constraints, all clocks and relationships), logical boundaries,
  registered interfaces, resets, CDC, ownership and intended integration points.
  Define independently mappable cuts of the **actual** implementation and a
  legal integrated configuration to route. State the wrapper overhead, shared
  dependencies and overlapping cuts; do not add overlapping totals.
- Record full supported capacities: table/queue depths and field widths, storage
  sizes, transaction/concurrency bounds, instances/lanes, and worst legal
  configuration. Characterize that configuration, not a tiny test specialization.
  A reduced prototype may inform feasibility but cannot qualify full capacity.
- Derive explicit cycle/throughput budgets from the clocks and contracts:
  admission, queueing, service, stalls, completion and reset/crossing bounds as
  applicable. Preserve worst-case guarantees as pipeline stages are added.
  For independently routed blocks aim for the existing approximately 10–20%
  timing margin; justify a different target in the ticket. Map-only scores do
  not measure that margin. For structural refactors, state the expected
  endpoint-specific depth/cone/fanout improvements or acceptable trade-offs
  against the measured baseline, and how they will be reviewed.
- Establish a numerical allocation for each affected block and the final
  machine: LUTs (including memory LUTs), FFs, BRAM18-equivalents, DSPs and other
  relevant scarce primitives (clocking, I/O, carry/mux and placement resources).
  Show device totals, baseline/other blocks, allocation for new work, and
  explicit unallocated integration headroom in each resource class. Account
  for duplicated/replicated resources and integration overhead; do not allocate
  the same capacity twice. A shared resource must have an explicit owner.
  Basys 3 OpenXC7's current physical capacity gates are 20,800 LUTs, including
  at most 6,400 SLICEM LUTs, 41,600 FFs, 100 BRAM18-equivalents (50 BRAM36),
  and 90 DSPs. See [mapped resource accounting](openxc7-profiles.md) and
  [the acceptance implementation](../../../toolchains/fpgatool/toolchain/openxc7/acceptance.py).
  The larger routing database is not permission to exceed the physical part.
- Default to inferred BRAM or appropriate distributed RAM for bulk payload,
  journal, capability/policy and row storage. Plan width/depth/port count,
  synchronous read latency, initialization, read/write collision semantics,
  arbitration and coherent snapshots. Prefer registered address/row access and
  a bounded scan/pipeline over wide whole-table muxes or register aggregates.
  Justify alternatives quantitatively (bits, access semantics, mapped cost,
  latency, capacity and headroom); verify the intended storage inferred, rather
  than assuming a source-level array is RAM. Include memory LUT and BRAM mode
  costs, not just payload bits or LUT primitive counts.
- Schedule mapping early, before the next dependent implementation milestone,
  and at each substantial hardware ticket/milestone before marking it complete.
  Schedule integrated routing at meaningful composition boundaries, before
  further substantial dependent growth, and again after material changes to
  clocks, interconnect, constraints or resource pressure. State the exact
  checkpoint/owner and target in the plan; if integration is not yet possible,
  identify the first real composition that will be routed and its dependency.

## Graduated gates

| Gate | Required result |
| --- | --- |
| 1. Behavior | Independent reference/contract assertions, native regression and emitted-HDL regression against identical stimuli and expected results (exact traces/outputs where applicable). Exercise full bounds, adversarial stalls, reset and crossings where applicable; report failures, skips and timeouts. RTL emission or GHDL synthesis alone is not sufficient. |
| 2. Technology mapping | Successfully map the full-capacity actual changed subsystem (or integrated machine when that is the affected boundary) to the planned device with the pinned toolchain and guarded stage graph. Bind the actual source closure, options, clocks and mapped artifact. |
| 3. Structural/budget review | Run `fpga analyze` on the actual OpenXC7 map/route-input netlist and review cell/resource counts, memory inference, undriven connectivity, top depth/cone/fanout/path-pressure endpoints per clock/external-output group, and before/after deltas. Meet the assigned resource/latency budget; explain outliers, correct unjustified structure and check integration headroom. |
| 4. Periodic integrated routing | Route the scheduled representative composition on its real device and clocks/pads, including the changed blocks, crossing paths and shared resources. Check setup, hold, clock coverage, resource/packing limits and integration effects. If it fails, investigate before admitting further dependent growth. A logical virtual-I/O cut is not a route candidate. |
| 5. Final implementation | Pass the maintained implementation acceptance on the exact final route/pack inputs: all required setup frequencies/slacks, zero modeled hold violations, all real clock nets and relationships, explicit CDC/reset structure and applicable bundle/max-delay/skew constraints, pad/electrical and device identity, resource/packing and required functional/structural checks. Inspect any backend modeling limitations; do not manufacture timing success with unconstrained paths or relaxed clocks. |
| 6. Physical qualification | If applicable, separately qualify the exact accepted bitstream with the existing authorized broker/interactive procedure. Record actual automated and human observations in the target-local qualification record. Mapping, route acceptance and simulation are not board tests. |

Gates 1–3 are required within each substantial implementation milestone, not
just the final integration ticket; earlier diagnostic maps are encouraged while
implementing. Repeat affected gates when inputs change. An isolated block can
complete its milestone without final machine closure if gates 1–3 pass and its
explicit gate 4 checkpoint is still ahead; it is then **mapped/structurally
reviewed**, not board- or timing-qualified. Standalone board targets retain all
existing applicable final implementation and physical qualification gates.
Reviewers verify the applicable evidence and its identities before approving;
no universal primitive-depth cutoff or heuristic score is timing signoff.

## Execute and record the map/analysis checkpoint

Use the existing [explicit development modules](nix-development-recipes.md)
for unregistered logical cuts (a thin wrapper exercising the production block,
with runtime inputs exposed and live outputs observable; no functional stubs or
constant pruning of supported behavior). Use existing named stage installables
for registered targets. Preserve full widths, instance counts and clock domains;
document intended specialization, virtual pins and any omitted surroundings.
Example commands from the repository root (choose actual recipe/source paths):

```sh
./fpga build .#packages.x86_64-linux.examples--blink--map --seconds 900
# For an unregistered explicit-register cut, substitute its real paths:
./fpga build PATH/TO/CUT.py --recipe PATH/TO/default.nix --comb \
  --stage map --seconds 1200 --profile raster
# Use the reported host export, not an arbitrary intermediate:
./fpga analyze PATH/TO/netlist.json --limit 10 > analysis.json
```

Follow the recipe's actual synthesis mode (omit `--comb` for automatic
pipelining). Include new inputs in the tracked Git snapshot and declare their
source closure. Ordinary `./fpga build` automatically uses the shared scratch
guard; do not pre-acquire a competing manual lock or run raw Nix/Yosys writers
outside it. Follow [shared resources](../../../docs/engineering/yardmaster-shared-resources.md)
and [storage retention](storage-retention.md): current 20 GB actual free-space
reserve, shutdown headroom, one disk-intensive operation, protected evidence,
separate explicit maintenance admission. Analysis of an existing netlist is
host-only. For a large analysis/copy, respect applicable shared capacity limits.
No software checkpoint authorizes hardware access, shared VM resizing or flash
writes. Do not change compiler pins or required device constraints as a shortcut
to obtain a pass.

Record a concise checked-in checkpoint (or extend the target's existing
validation record) with:

- Source commit or exact tracked snapshot/source digests, cut/module and full
  capacities, recipe and constraints, device, clocks, compiler/tool pins,
  synthesis options/transforms, evaluated derivation/store or equivalent
  identities, successful map stage manifest and netlist SHA-256, log/receipt
  identities, and analyzer source/version, invocation and report SHA-256.
  Verify the analyzer input digest matches the exported route-input netlist.
- Comparable before/after structural table: group/endpoint identities and
  maxima for depth, cone size, fanout and path pressure; cell types and device
  resource accounting including LUTRAM/SRL, RAMB18/RAMB36, FF, DSP, and
  undriven count/examples. List inferred memory instance modes/width/depth,
  relevant port/clock connectivity and cost against the numerical allocation.
  Explain wrapper/capacity differences and structural trade-offs rather than
  comparing incomparable cuts. For new work with no prior map, state that the
  first full-capacity map is the baseline; for a failed baseline, record the
  failure instead of inventing counts. Compare subsequent iterations.
- Explain unexpected long combinational chains, wide decode/selection cones,
  fanout, duplicated storage, memory inferred as FFs/muxes and any undriven
  bits. Resolve unsupported cells, loops, unintended undriven bits and budget
  violations before passing the gate. Analyzer exit zero does not prove that
  `undriven_bits` is zero or that an intended RAM actually inferred; inspect the
  evidence (including mapped primitive connectivity and mapping logs).
- Record independent test commands/results and exact native/HDL evidence,
  worst-case latency/throughput calculation and tests, resource headroom,
  unresolved risks and the next integrated route checkpoint. At a route
  checkpoint attach the exact route/accept report identities and actual clock,
  pad, CDC, timing and utilization review. Preserve reproducible inputs and
  concise durable evidence; retain active/protected artifacts according to the
  storage policy, not every generated netlist or cache indefinitely.

The [analyzer guide](netlist-structural-analysis.md) explains the metrics and
limitations. Depth is primitive levels, not ns; cone/fanout/pressure reveal
risks, not packed utilization, setup, hold, CDC or congestion. Resource
allocation must use conservative physical accounting in addition to raw cell
counts. A high-ranked endpoint is not automatically a failing timing path.

## Stop and block conditions

Stop advancement to dependent implementation milestones when a required gate
fails or lacks evidence: map OOM/timeout, unavailable pinned inputs or guard,
insufficient capacity, over-budget resource/latency, wrong inference, missing
clock/CDC constraints, failed behavioral/HDL tests or scheduled routed timing.
Record which gate failed, source/artifact/attempt identities, error/exit and logs,
actual host/guest RAM or disk evidence where relevant, and confirmed writer
cleanup. Distinguish busy/shared guard or disk pressure from compiler OOM;
coordinate maintenance/recovery under the existing guard and protected-evidence
rules. Do not continue retries/sweeps without a changed, bounded diagnosis;
reduce complexity by actual architectural cuts, not reduced functional capacity,
unchecked experiments, disabled tests, or relaxed timing/acceptance constraints.
Resource or latency reallocation requires a reviewed plan preserving the machine
headroom and external contract. Report a blocked gate in the ticket, with a
specific remedy/dependency; do not force-complete it as qualified. Pending human
permission/observations remain pending under the existing physical procedure,
not fabricated results or engineering failures.

## Yardmaster planning and review checklist

Keep this project-specific checklist additive to Yardmaster's global rules.
The external Yardmaster source inspected for #134 (commit `7904bc97`) uses
`apps/server/prompts/plan-rules.md` in both `planner.md` and `spec-plan.md`,
`plan-output.md` for `description`, `acceptanceCriteria`, `dependsOn`,
`touches`, and `milestone`, and `review.md` for acceptance/performance review.
`plan-refine.md` preserves task keys and prior rules. The planner reads code but
must not edit it; tasks are focused (roughly <400 changed lines), dependencies
reflect actual merged-code needs, and 1–4 milestones have verifiable outcomes.
Keep the external global templates/overrides generic: the repository's root
`AGENTS.md` is the rule entry point for ANANA. For a planner using board context
or extra guidance, reference this file explicitly and instantiate its checklist
in the task descriptions and acceptance criteria; do not assume a generic
"tests pass" accepts hardware. No new Yardmaster result fields are required.
Split large hardware work into focused cuts/tickets with measurable gate 1–3
outcomes; use dependency edges for their actual integration checkpoints. Parallel
source work does not permit concurrent expensive builds or concurrent board use.

Copy/adapt into each substantial hardware ticket (replace placeholders with
actual numbers, commands, paths and gate owners):

- [ ] Scope, real cut(s), wrapper limits, final target/part/pins/clocks/CDC and
  full logical capacities defined; planned memory architecture justified.
- [ ] Numerical admission/latency/throughput and LUT/FF/BRAM/DSP allocations,
  memory LUT/other scarce resources, other blocks and explicit headroom approved.
- [ ] Independent behavior/native + exact emitted-HDL checks pass at the
  required capacity, with identities and bounded completion.
- [ ] Pinned guarded actual subsystem map succeeds; exact manifest, netlist,
  tools/inputs, logs and analyzer identities recorded.
- [ ] Before/after depth/cone/fanout/pressure, physical resource counts, cells,
  memory inference and undriven connectivity reviewed against the budget;
  significant risks resolved or bounded with an explicit rationale.
- [ ] Named integrated route checkpoint and owner/dependency defined; run it
  if due in this ticket, review actual routed clock/CDC, setup/hold, pad/resource
  evidence. Final machine passes all applicable implementation and physical
  gates before being called qualified.
- [ ] Required failed/missing gates block completion; justified not-applicable
  items and any pending physical observations are explicit.

For non-hardware tickets a brief scope statement plus relevant ordinary tests
suffices. Do not paste these hardware gates into every host-only or docs task.

### Example (illustrative ticket, not an actual allocation or qualification)

**Implement a 1,024 x 32-bit synchronous mailbox RAM block.** Target Basys 3
`xc7a35tcpg236-1`, system clock 100 MHz, one clock only (no CDC in this cut).
Allocate one fully sized RAM with one owner, registered address/data/result,
one admitted request at a time, no read/write overlap. Read response offered
within three cycles and write acknowledgement within two cycles of admission;
held responses remain stable under backpressure, with one result slot reserved
at admission. Target 115 MHz for a separately routed clocked block when a legal
physical harness exists; the virtual cut itself is map-only. Use synchronous
BRAM, not a 32,768-bit register array; prove width/depth and write/read behavior.
No new physical pads, clock generators or scarce peripherals are allocated to
this virtual cut; account for the real harness/integration separately. All
values below are hypothetical planning numbers, not measured evidence.

| Resource | Device | Other blocks + integration reserved | Mailbox cap | Unallocated headroom |
| --- | ---: | ---: | ---: | ---: |
| Total LUT | 20,800 | 12,000 | 800 | 8,000 |
| SLICEM LUT (subset) | 6,400 | 3,000 | 128 | 3,272 |
| FF | 41,600 | 20,000 | 1,200 | 20,400 |
| BRAM18-equivalent | 100 | 70 | 4 | 26 |
| DSP | 90 | 60 | 0 | 30 |

Acceptance criteria: independent native/HDL traces match for all addresses,
read-after-write, stalls and reset; prove the deadlines and ownership; map the
actual full-width RAM plus control through a checked-in cut recipe; verify BRAM
inference and all caps, no unintended undriven nets, and record analyzer,
manifest, input/output and before/after identities (first full map is baseline).
At the next mailbox-plus-fabric milestone, its integration owner routes the
actual composition and reviews clocks, setup, zero modeled hold violations,
pads, and resources before another dependent hardware feature is admitted.
Final qualification and physical authorizations stay separate. Example
`touches`: actual mailbox source, boundary fixture, tests and development recipe;
its integrated route task depends on the merged mailbox and fabric tickets.

## Motivation: ANANA-I #127 (historical diagnostic, not a dependency)

At reference commit `b2f590d48349015a7465a731e69bfc35511098d8`, see
`nix/machines/anana-jtag/README.md`, `cut-evidence.json`, `cuts/`, and
`experiments/` in that Git tree. Earlier functional/native/HDL work did not
prevent kernel-confirmed mapping OOMs; the inspection baseline and experimental
integrated cut failed in Yosys FLATTEN. Mapped cuts showed 72 primitive levels
in frame validation and 95 in the filesystem endpoint's clocked group. An
experimental frame implementation reduced depth from 72 to 12 and LUT
primitives from 1,188 to 820; an experimental serial inspection selection still
consumed 19,289 raw LUT primitives (not packed LUT utilization). The actual
row-selection cone/fanout were 15,245 cells/13,437 respectively, with no inferred
BRAM in that cut. Overlapping virtual cuts do not add to a device estimate.
Neither the experiments nor the integrated machine were accepted; journal
regression timed out and filesystem and integrated emitted-HDL evidence was
incomplete. Clock-discovery experiments did not qualify CDC or routed timing.

The lesson is to map real blocks early, budget full-capacity storage, examine
structure before integration and require integrated closure periodically. Reuse
only independently validated ideas from those experiments; their files/patches
are not imported by this policy, and #127 need not merge for it to apply.
