# Sequential FPGA build fixture

This experiment uses the Basys 3 (`xc7a35tcpg236-1`) and its 100 MHz oscillator.
All registers start at zero and sample on rising edges. Each data link carries
one bit per cycle. A value launched at edge N is captured at N+1 and the
consumer launches its inverse at N+2. The fixture has a single clock domain
and requires no reset, handshake, or stalls.
The launch registers carry Vivado's `DONT_TOUCH` attribute to discourage
replication at the LED and layer boundary.

| Prefix addition | Registered contract | Board observation |
| --- | --- | --- |
| A | An internal three-bit counter increments on each edge. The output FF captures the previous counter MSB. | `a_out` on U16 in all three prefixes |
| B | Its input FF captures A's output. Its output FF captures the inverse of its previous input sample. | `b_out` on E19 in AB and ABC |
| C | Its input FF captures B's output. Its output FF captures the inverse of its previous input sample. | `c_out` on U19 in ABC |

A owns the oscillator input, buffer, and existing distribution. A reserves
the AB data attachment for B and two clock attachments, one for B and one for
C. B reserves the BC data attachment for C before freezing AB. C exports no
downstream attachment. Keep every existing LED route in its original layer.
LED loads have no external capture clock.

## Conventional references

Use new output directories and the shared build capacity procedure in
`docs/engineering/yardmaster-shared-resources.md` on development main.
The fixture emits routed checkpoints and bitstreams. Physical testing runs
separately with the operator's authorization and the shared board lease.

- From this fixture directory, use `iverilog -g2012 -Wall -s layers_tb
  -o /tmp/additive-tb layers.v layers_tb.v && vvp /tmp/additive-tb`.
- For new conventional OpenXC7 comparisons, use the canonical Nix machine graph from the repository root:

  ```sh
  ./fpga build .#packages.x86_64-linux.machine--a--monolithic-control
  ./fpga build .#packages.x86_64-linux.machine--ab--monolithic-control
  ./fpga build .#packages.x86_64-linux.machine--abc--monolithic-control
  ```

  The standalone conventional reference shell wrapper is retired. These are new conventional comparisons, not replacements for the exact historical checkpoint donors. `locked-openxc7.sh` still generates the internally matched donors required by its native continuation experiment.

- In the provisioned Podman Vivado 2024.2 runtime, mount the installed
  SquashFS read-only at `/opt/Xilinx`, the fixture directory read-only at
  `/fixture`, and a fresh output directory read-write at `/work`. Use the
  offline container and capacity procedure in
  `git show 1b81640:toolchains/fpgatool/toolchain/vivado/README.md` and its
  `vivado_backend.py`. In `/work`, run
  `/opt/Xilinx/Vivado/2024.2/bin/vivado -mode batch -source
  /fixture/reference-vivado.tcl -log reference.log -journal reference.jou
  -tclargs /fixture`. It builds all three prefixes and emits routed DCPs,
  physical inventory projections, and route, timing and DRC reports.

These builds synthesize each prefix separately. Use them as benchmarks for
behavior, resource use and timing. Before claiming preservation, compare
stable physical inventories with the corresponding frozen parent. Read clock
coverage, setup, hold and DRC separately from route status.

### OpenXC7 checkpoint continuation

In the Linux toolchain build environment, run
`nix build path:toolchains/fpgatool/toolchain#nextpnr-route-checkpoint` from the
repository root. In the pinned OpenXC7 shell, run the experiment from a fresh
directory, passing the patched native binary and the existing reference
directory from `locked-openxc7.sh`:

```sh
bash /fixture/resume-openxc7.sh /path/to/nextpnr-himbaechel /path/to/references
```

The patched binary can export a native checkpoint using
`-o route-checkpoint=checkpoint.json`. It saves packed connections before
route legalization rewrites the LUT pin mappings for reporting. The
clock router reuses its bound driver wire and connects new sinks to the
restored tree. The replay checks the exact predecessor bindings and FASM.
The two additions use that encoding, locking the immediate parent and
checking it again after routing. This diagnostic takes donor placement
from conventional builds and emits bitstreams. An exit of 1 with a
`frame-audit.json` means the conservative frame ownership check failed
after routing. The published attachment grants are checked separately.

Pass an empty third argument and `/fixture/openxc7-planned-donors.json` as
the fourth argument to reproduce the guarded placement. In the pinned shell,
declare the grants from that planning attempt:

```sh
python3 /fixture/check_openxc7_grants.py "$planning_attempt" \
  --chipdb "$FPGA_TOOL_CHIPDB_DIR/xc7a35tcpg236.bin" \
  --constids "$NEXTPNR_XILINX_PYTHON_DIR/himbaechel/uarch/xilinx/constids.inc" \
  > "$planning_attempt/grants.json"
```

Repeat the runner in a new directory with `grants.json` as the fifth
argument. The runner compares the reservations with both actual
transitions and writes `strict-admission.json`. For a fixture-only mount,
set `OPENXC7_ACCEPTANCE_DIR` to the mounted
`toolchains/fpgatool/toolchain/openxc7` directory.

## Strict Vivado admission evidence

Follow the standalone chain procedure in [sequential-results.md](sequential-results.md).
Each routed checkpoint must have a native packing reference and its
`packing.tsv` receipt produced by `pack-vivado.tcl`. The combined admission
checks checkpoint identity, exact configuration packet equivalence, decoded
frame identity, native preservation, effective constraints, timing coverage,
routing, DRC and resources. Missing packing evidence is not admissible.
For an existing physically qualified bitstream, generate the supplementary
packing reference in fresh scratch using the original DCP read-only; do not
replace the bitstream or retroactively create a receipt from its hash.
The original physical evidence and the new packing verification remain
separate records.

## Compose the logical contract

The Nix prototype in [composition](composition) evaluates the same A, AB
and ABC fixture. Each layer module declares its component identity, RTL
view, clock requirements, registered ports and qualification requirements.
The machine adds the board, instance order, links and top-level pin
bindings. For example, AB imports the platform and both component modules,
then connects A's `data_out` to B's `data_in`. Each run resolves the logical
contract and emits a JSON plan with the selected views, wiring, pins and
qualification requirements. The existing RTL wrappers implement that plan.

Run from this fixture directory. The evaluator uses nixpkgs from the
fpgatool toolchain lock.

```sh
nix eval --impure --json --expr 'import ./composition/plan.nix {}'
nix eval --impure --json --expr 'import ./composition/tests.nix {}'
```

The tests compare the ABC ownership projection with
`ownership.example.json`. The native audits consume that verified snapshot
without needing Nix. Import order leaves the result unchanged. Conflicting
component identities, clocks, pin claims and connections fail during
evaluation. Each data input has exactly one driver. Capture and launch
registers are checked after port resolution, including aliases that use
different port names. The fixture uses a
single clock, one receiver per link, no flow control and no reset.
Qualification requirements accumulate as a distinct set. The RTL,
routing and timing checks produce their own evidence.

IP-XACT (IEEE 1685-2022) separates component definitions from design
instances and interconnections. Its vendor, library, name and version
identifier gives a stable reference to a packaged definition. Its
`busDefinition` and `abstractionDefinition` separate a protocol's
structure from the roles, directions and widths of its signals.
`portMap` binds those signals to component ports, and `designConfiguration`
selects views for an assembly. This fixture follows those distinctions in
its Nix and JSON data. IP-XACT's memory maps and address blocks are
applicable when a machine gains MMIO. Registered timing and reset
semantics, occupied FPGA resources and checkpoint evidence are local
contracts. XML interchange can be added at the component boundary when
another tool needs it. [Accellera IP-XACT overview](https://accellera.org/activities/working-groups/ip-xact) · [IEEE 1685-2022 schema files](https://www.accellera.org/downloads/standards/ip-xact)

For the future kitchen-sink machine, keep board and clock generation in the
platform, interconnect and arbitration in the machine's integration modules,
peripheral contracts in their own modules, and demonstration behavior in
separate consumers. Give independently synthesized peripherals their own
ordered source sets, elaboration parameters and backend-compatible netlist
views. Cache each mapped netlist by those inputs and its interface and tool
identity. The fixture still shares one RTL file across its views. A machine
can reuse mapped netlists in a conventional integration with fresh
whole-device implementation and qualification.

### Handoff to Yardmaster tasks 22 and 23

[Task 22's sequential experiment](sequential-results.md) records the
pinned OpenXC7 failure, the opt-in continuation patch, conventional references and a Vivado chain
starting from independently synthesized A, with reservations derived from
an ABC planning run. The combined audit passed, and both exact additive
bitstreams passed the Basys 3 SRAM configuration and LED checks.

- **Task 22 proves strict sequential compilation or records a reproducible
  no-go.** Use the complete intended ABC plan to choose future data and
  clock attachments before freezing A or AB. Compare against the A, AB
  and ABC conventional controls. Record the exact logical contract and
  effective constraints as inputs. For each successful strict prefix,
  retain its routed artifact, bound resource manifest and machine-checkable
  preservation report. Link both the parent manifest and the exact parent
  implementation by digest. Measure full and additive costs separately,
  qualify combined timing and behavior, and exercise successful artifacts
  on the board with authorization. OpenXC7 can be investigated independently
  of Vivado. A failed import, exclusion or preservation check is a
  useful negative result when its commands and evidence are reproducible.
- **Task 23 promotes recipes only after a successful proof.** Recipes
  resolve immutable parents and verify source, interface, effective
  constraints, device database and backend identities before reuse. Reject
  stale artifacts, dependency cycles and resource collisions. Keep
  referenced parent checkpoints protected under the shared storage policy.
  Requalify the entire composition and physically qualify the maintained
  three-layer demonstration. A conventional full rebuild is an explicit
  choice. If strict preservation fails, carry forward the no-go decision.

## Ownership and admission

[The logical manifest](ownership.example.json) gives the interface and
constraint contracts before placement. A bound manifest has one prefix
(`A`, `AB` or `ABC`), one canonical resource namespace per backend and
device database, and the following populated bindings. Use stable IDs and
deterministic ordering. Include all physical objects introduced by the
backend, including I/O buffers, constants and clocking.

| Binding | Required fields |
| --- | --- |
| Cells | Stable logical ID, native cell name, owner, primitive and parameters including INIT, logical-to-physical pin map, driver and sink connectivity |
| BELs and sites | Canonical ID, owner, site mode, and occupying cell for a BEL. Occupying any BEL reserves the whole site, including spare BELs and site-internal routing. |
| Routing | Owner and net for each node or wire, directed PIP, site pin, site-internal PIP and dedicated connection. Record exact driver and sink pins. Canonicalize aliases of the same wire or node. |
| Configuration | Owner and feature/value, or frame/word/bit mask and masked value. Include zeros, mux fields, site modes and coupled settings. Reserve a coupled field as a unit when it cannot be partitioned safely. |
| Clock routes | Clock definition and owner, physical driver and buffer, distribution resources, sink pins, reserved branches and permitted sinks |
| Attachments | Interface ID, owner, named consumer, physical driver and sink pins, attachment node or site pin, directed crossing resources and allowed configuration changes |
| Effective constraints | Owner, ordered source file and hash, resolved objects, and applied values including package pins, I/O standards, clocks and timing exceptions |
| Provenance | Source revision, source and constraint hashes, tool builds and patches, platform, device and timing database identity, commands and seeds, parent manifest hash, and implementation artifact hashes |

List genuinely empty categories explicitly. Missing coverage or unresolved
identity makes a candidate ineligible for strict acceptance. The initial A
manifest has no parent. Every subsequent attempt consumes the exact prior
manifest and original implementation artifact. Record
`logical_contract_sha256` and `effective_constraints_sha256` over their exact
retained input bytes. Bind the predecessor using
`parent_manifest_sha256` and `parent_implementation_artifact_sha256`.

Before freezing a layer, bind its future attachments to physical resources.
At admission, the backend or an admission gate must deny each later claim
on earlier cells, sites, routing and configuration, including earlier
reservations that have no cell or net yet. For each declared attachment, grant
the named consumer an extension at the exact bound tap, using only the named
crossing resources, fields and sink pins. The existing driver, paths to old
sinks, and unrelated configuration values stay fixed. No sharing is implied
for constants, clock taps, spare BELs or dedicated resources.

The [OpenXC7](reservations-openxc7.json) and [Vivado](reservations-vivado.json)
specimens project occupied sites and selected crossing resources from their
ABC implementations. The Vivado specimen uses a separate ABC placement with
disjoint hard Pblocks. Run the same Tcl with `partitioned` appended to
`-tclargs /fixture` to reproduce it. This mode excludes outside placement in
the three slice ranges, including the empty sites within those ranges.
Each specimen pins a physical export digest. Run
`probe-reservations.py` from this directory to audit the ABC branch
specimen. Add the three digest-bound conventional exports with
`--sequence` to audit the actual candidates in both transitions:

```sh
python3 probe-reservations.py openxc7 \
  --chipdb "$FPGA_TOOL_CHIPDB_DIR/xc7a35tcpg236.bin" \
  --constids "$NEXTPNR_XILINX_PYTHON_DIR/himbaechel/uarch/xilinx/constids.inc" \
  --routed "$openxc7_attempt/abc/routed.json" \
  --sequence "$openxc7_attempt/a/routed.json" "$openxc7_attempt/ab/routed.json" "$openxc7_attempt/abc/routed.json"

python3 probe-reservations.py vivado --routed "$partitioned_attempt/partitioned/physical.tsv" \
  --sequence "$vivado_attempt/a/physical.tsv" "$vivado_attempt/ab/physical.tsv" "$vivado_attempt/abc/physical.tsv"
```

For older Vivado attempts, copy the three conventional checkpoints into a
fresh directory as `a.dcp`, `ab.dcp`, and `abc.dcp`. Copy the partitioned
ABC checkpoint as `partitioned.dcp`. Run Vivado 2024.2 with `-mode batch
-source /fixture/export-vivado.tcl -tclargs a.dcp ab.dcp abc.dcp
partitioned.dcp`. The exporter writes one `*.physical.tsv` per checkpoint.
Pass `partitioned.physical.tsv` to `--routed` and the conventional exports
to `--sequence`.

The ABC audit binds the top-level I/O buffers to their effective package
pins and follows the oscillator through the clock buffer. It resolves
the launch and capture registers to native pins and traces each branch
through the native directed PIPs from its declared tap to the consumer.
Unused sites must exist in the OpenXC7 chip database or belong to the layer's
effective Vivado hard Pblock. Vivado's occupied and reserved slices must
together match that Pblock's native site membership.
The mutation controls replace B's capture pin with A's LED input, swap
the A and B LED sites, disconnect the AB branch, and add a nonexistent site.

The transition audit compares actual A and AB, then actual AB and ABC.
It identifies moved cells and removed BEL bindings, nodes or wires, PIPs,
and sinks. It detects shared sites and unauthorized use of occupied or
reserved resources. Any candidate cell occupying a previously empty BEL in
a predecessor site fails the whole-site check, including anonymous packed
logic. A new wire or PIP inside a protected site needs an exact grant for
its net from a verified attachment. OpenXC7 identifies site wires in its
route export and site-local PIPs through the pinned chip database. The
Vivado export binds routed nodes and PIPs to their reported sites and also
compares used site PIPs across checkpoints. Vivado reports those local PIPs
per site, so changes inside protected sites require evidence beyond the
per-site export to grant them to a particular net. The earlier route must
retain its bindings when a declared branch is added. The tap must be
reachable from its driver in the reservation prefix and the immediate
predecessor. The candidate must implement the declared path from that tap
to the intended sink.
Vivado exports leaf drivers and sinks for nets with `ROUTE_STATUS` set to
`ROUTED` or `INTRASITE`. The audit compares those bindings even when a net
has no fabric nodes or PIPs and the enabled site PIPs are identical.
The conflict controls claim a PIP
occupied by the predecessor and an unoccupied resource assigned to another
layer by that stage of the schedule. Use `--transition AB` or
`--transition ABC` with `--claim LAYER NET KIND RESOURCE` for an explicit
claim. For example, `--transition AB --claim B - site IOB_X0Y3` attempts
to take A's LED site. Use a dash for the net on a site claim.

The saved references are conventional controls. Their data taps were absent
in the respective predecessor on both backends. The actual Vivado AB
candidate places B's capture register in A's `SLICE_X0Y10` and drops five
PIPs from A's LED route. The captured native exports also lack a complete
pre-bound configuration and constraint inventory. Sequence mode exits 1
for strict admission on these inputs. The reservation schedule is an
experiment input and the native routers run independently of it.

### Native conflict control

Attempt to bind B's observation output to A's U16 pad via `conflict.xdc`.
A generic tool failure is insufficient evidence. Look for both ports and the
shared pin or site in the diagnostic.

- In the OpenXC7 AB reference directory, concatenate fixture `a.xdc` and
  `conflict.xdc` into `conflict-pins.xdc`. Run `nextpnr-xilinx --chipdb
  "$FPGA_TOOL_CHIPDB_DIR/xc7a35tcpg236.bin" --json mapped.json --xdc
  conflict-pins.xdc --log conflict.log`.
- In the Vivado container, append `pin-conflict` to `-tclargs /fixture` and
  use distinct log and journal paths. The experiment Tcl places that mode's
  output in `pin-conflict/`.

This control tests one I/O pad. The strict experiment below also covers
unused reservations, whole-site ownership and configuration coupling.

## Pinned backend capabilities

### OpenXC7

The [tool lock](../../../../toolchains/fpgatool/toolchain/flake.lock) selects
openXC7/toolchain-nix `9ab9e2d7f549e6665ccd2a3a94f75f1dafacf29f`.
That [derivation](https://github.com/openXC7/toolchain-nix/blob/9ab9e2d7f549e6665ccd2a3a94f75f1dafacf29f/nix/nextpnr.nix)
selects nextpnr `93b4a52731d006e1504fd6a455a5d820820e080f`
(package 1.0.0, Himbächel Xilinx, Python disabled). This repository applies the
two patches and shim in its [flake](../../../../toolchains/fpgatool/toolchain/flake.nix).

- `--write` emits packed connectivity and placement/routing annotations.
  The generic frontend imports `NEXTPNR_BEL` and `BEL_STRENGTH` and
  restores `ROUTING` triplets via `bindWire` and `bindPip`. On the pinned
  Xilinx path, `postRouteArchInfo` rewrites BEL and site wire names into
  the reporting form. The generic import code is therefore insufficient
  evidence of replayable Xilinx JSON.
  [Generic import](https://github.com/openXC7/nextpnr/blob/93b4a52731d006e1504fd6a455a5d820820e080f/common/kernel/basectx.cc) · [Xilinx export](https://github.com/openXC7/nextpnr/blob/93b4a52731d006e1504fd6a455a5d820820e080f/himbaechel/uarch/xilinx/xilinx.cc)
- `STRENGTH_LOCKED` is 5. The pinned router2 protects bindings above
  `STRENGTH_STRONG` in its rip-up loops. This protects individual
  bindings where import and routing honor them. It leaves whole-site
  exclusions, empty resources and configuration coupling to other mechanisms.
  [Strengths](https://github.com/openXC7/nextpnr/blob/93b4a52731d006e1504fd6a455a5d820820e080f/common/kernel/nextpnr_base_types.h) · [Router](https://github.com/openXC7/nextpnr/blob/93b4a52731d006e1504fd6a455a5d820820e080f/common/route/router2.cc)
- The Xilinx pre-placer resolves a cell's `LOC` to a compatible BEL
  at that site and uses locked binding when it needs to place the cell.
  Constraining one cell leaves unused BELs in the site available.
  [Xilinx implementation](https://github.com/openXC7/nextpnr/blob/93b4a52731d006e1504fd6a455a5d820820e080f/himbaechel/uarch/xilinx/xilinx.cc)
- The shipped CLI exposes no whole-site or unused-wire reservation operation.
  A strict experiment needs an architecture-side exclusion mechanism or a
  complete independent audit. FASM and freshly synthesized Yosys JSON each
  lack the data for reopening an extensible frozen implementation alone.

### Vivado

Use the local Artix-7 Vivado ML Standard 2024.2 installation. Record
`version` and identify the installed device files and exact runtime image.

- `open_checkpoint` reopens an implemented design. `read_checkpoint -cell`
  imports a compatible scoped checkpoint at a matching hierarchical cell.
  Treat that import as an experiment with the intended boundary, including
  ports, pins and constraints. A replay of an unchanged top-level DCP proves
  only reopen and lock persistence.
  [open_checkpoint](https://docs.amd.com/r/2024.2-English/ug835-vivado-tcl-commands/open_checkpoint) · [read_checkpoint](https://docs.amd.com/r/2024.2-English/ug835-vivado-tcl-commands/read_checkpoint)
- `lock_design -level routing` is the native design or scoped locking
  command. Audit `LOC`, `BEL`, `IS_LOC_FIXED`, `IS_BEL_FIXED`, and
  logical-to-BEL pin assignments. Audit `ROUTE`, `FIXED_ROUTE` and
  `IS_ROUTE_FIXED` for routes and their endpoints.
  [lock_design](https://docs.amd.com/r/2024.2-English/ug835-vivado-tcl-commands/lock_design) · [Fixed routing](https://docs.amd.com/r/2024.2-English/ug903-vivado-using-constraints/Fixed-Routing)
- Pblock `EXCLUDE_PLACEMENT` excludes outside placement from Pblock
  resources. `CONTAIN_ROUTING` constrains eligible internal nets. Neither
  is a general reservation of arbitrary nodes or PIPs from all external nets,
  especially across boundaries or on clock networks. Check actual resource
  use and explicitly classify conflicts rejected only by a post-route audit.
  [EXCLUDE_PLACEMENT](https://docs.amd.com/r/2024.2-English/ug912-vivado-properties/EXCLUDE_PLACEMENT) · [CONTAIN_ROUTING](https://docs.amd.com/r/2024.2-English/ug912-vivado-properties/CONTAIN_ROUTING)
- `read_checkpoint -incremental` guides placement and routing based on
  matching the reference implementation. The `incremental` mode applies it
  to AB using A's routed DCP and requests `report_incremental_reuse`.
  Reuse statistics measure how much the implementation reused. Strict
  preservation requires an equality and ownership audit for each old binding.
  [Incremental implementation](https://docs.amd.com/r/2024.2-English/ug904-vivado-implementation/Incremental-Implementation)

## Strict experiment procedure

1. Run the conventional references. Verify the mapped launch and capture FFs
   for AB and BC. Choose the physical data and clock attachments before each
   owner is frozen. Bind the source, previous sinks, new sinks, branch paths
   and configurable mux fields. Bind both B's and C's clock attachments at A.
2. Export A with its LED and clock routes, full inventory and reservations.
   Reopen it without additions and compare the physical exports. In OpenXC7,
   try `--json routed.json --no-pack --no-place --no-route --write replay.json`.
   The FASM export hook runs after routing, so this replay tests JSON import.
   In Vivado, append `lock-replay` to
   `-tclargs /fixture` with distinct log and journal paths. Compare the
   `locked-before.tsv` and `locked-reopened.tsv` projections, including
   lock properties, and inspect `locked-route.rpt`. This is a smoke test
   for native lock and reopen support. A strict comparison also requires all
   categories in the ownership table.
3. For OpenXC7, prepare a compatible packed candidate from the frozen objects
   and new objects. Resolve aliases, carry forward BEL and route bindings
   at locked strength, and supply exclusion for unbound reservations.
   For Vivado, try a matching hierarchical cell with a scoped DCP and
   lock the prior scope. Test each scoped import and verify lock properties
   before and after adding a layer. A locked route that cannot accept an
   extra sink needs a predeclared handoff or supported anchored branch
   operation. Record missing mechanisms as blockers.
4. Audit A versus AB, then AB versus ABC. Require equal old cell parameters,
   placement, site modes, pin assignments, old route trees, and owned
   configuration. Check that all added paths connect to the correct source
   and intersect earlier resources only at exact permitted attachments.
   Compare normalized FASM plus X-Ray feature-to-bit mappings on OpenXC7.
   On Vivado, require a mapped feature or masked frame comparison in addition
   to DCP evidence to make a configuration preservation claim.
5. Exercise conflicts at an earlier BEL, a spare BEL in an earlier site,
   occupied wire and PIP, a reserved but still unused crossing, and an
   undeclared sink on old data and clock nets. Reject a candidate with an
   old route or protected configuration change even if its placement is
   identical. Record whether each conflict was rejected at admission, by the
   native implementation tool or by the final audit.
6. Check function, completed routing, timing coverage, setup, hold and DRC
   for every accepted prefix. Record commands, tool identities, raw outputs
   and exact diffs for success and failure. Claim strict preservation only
   when both transitions pass every check.

## Observed OpenXC7 results

Yosys 0.67+post and the repository's patched Himbächel closure routed all three
prefixes with seed 1. Reported Fmax was 684.46 MHz for A and AB and 635.73 MHz
for ABC against the 100 MHz constraint. These reports supply setup-oriented
Fmax evidence. A comparable hold audit remains open.

Raw A routed JSON replay stopped at Xilinx import with exit 134 and
`std::out_of_range: dict::at()`. It produced no replay JSON. The export
uses site BEL aliases, while generic `getBelByName` looks up the first
path component as a tile. Do not treat the reporting JSON as a checkpoint.
[BEL lookup](https://github.com/openXC7/nextpnr/blob/93b4a52731d006e1504fd6a455a5d820820e080f/himbaechel/arch.cc)

The placement-only control passed. In the A reference directory, use the
same chip database, `--json mapped.json --xdc pins.xdc --seed 1 --no-route
--write placed.json`, then reopen `placed.json` with
`--no-pack --no-place --no-route --write placed-replay.json`.
All 20 packed cells retained their type, BEL and BEL strength. The
placement-only export precedes the route reporting name rewrite.

The pin conflict named both outputs, U16, and
`X0Y152/IOB_X0Y0.IOB33S.PAD`. The tool aborted on the binding assertion
`entry == nullptr` during I/O packing, before placement.

## Observed Vivado results

Vivado 2024.2 SW Build 5239630, SharedData Build 5239561, ran in the
repository's local Podman runtime image
`sha256:610403dbc548d328c5ffb98480b24a9d2f1f5bd32906faaf999e44b2b225f2a8`.
All three conventional prefixes fully routed with zero failing setup and hold
endpoints on `sys_clk`.

| Prefix | Setup WNS (ns) | Hold WHS (ns) | Timed endpoints |
| --- | ---: | ---: | ---: |
| A | 8.239 | 0.242 | 4 |
| AB | 8.659 | 0.230 | 6 |
| ABC | 8.663 | 0.146 | 8 |

In the conventional run, `u_a/count_reg[0]` moved from `SLICE_X0Y4` through
`SLICE_X0Y10` to `SLICE_X0Y31`. In ABC, B shared a slice with A and C shared
one with B. The partitioned run placed A, B, and C in disjoint slice sets
and left the eight spare reserved slices empty. Its ABC reference fully
routed with 8.239 ns setup slack and 0.198 ns hold slack.

The A DCP lock replay preserved the complete exported projection byte for
byte after reopening. All ten placed primitive records retained both
placement lock flags and all seven routable nets retained fixed routing.
Appending a new sink, scoped DCP import and configuration preservation
remain separate checks.

The incremental AB attempt matched 71.43% of cells and 68.42% of nets.
Vivado's 80% cell and 75% net thresholds caused a fallback to its default
flow, so `report_incremental_reuse` emitted no reuse report. The routed
result is a conventional control. A future forced incremental run would
still require the same physical audit as any other candidate.

For the pin conflict, Vivado emitted `[Vivado 12-1411]` naming `b_out`,
`a_out` and U16. The placer continued with `b_out` unassigned by the XDC,
and the DRC reported `UCIO-1` for that port. The fixture checks the effective
package pin after routing so a successful route cannot mask a rejected
constraint.
