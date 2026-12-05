# Strict sequential compilation on Basys 3

Task #22, 2026-12-04. The fixture targets `xc7a35tcpg236-1` at 100 MHz.
The tests use the registered A → B → C interface and the physical reservation
specimens committed by #21 at `b6c4660`. Vivado 2024.2 passed the combined
strict software audit from independently synthesized A, with advance
placement and routing constraints derived from a full ABC planning run.
Both additive bitstreams passed SRAM configuration and LED checks on the
Basys 3. The pinned OpenXC7 binary could build all three references but
failed to continue from a locked clock tree. The opt-in checkpoint patch
now routes both additions. An updated OpenXC7 plan passes the resource
grant audit and the A → AB frame audit. AB → ABC still fails the
conservative frame ownership check.

## Reproduce

Use a fresh output directory for each backend and follow the
[shared storage procedure](../../docs/storage-retention.md). The
[fixture README](README.md) describes the pinned shells, local Podman runtime,
device databases and digest-bound ownership controls. OpenXC7 needs only the
existing pinned OpenXC7 closure and can run independently of Vivado.
The measured placement and routing runs use one worker. Avoid using outputs
from a mutable or qualified build directory as scratch.

From an empty attempt directory in the pinned OpenXC7 shell, with the fixture
mounted read-only at `/fixture`:

```sh
bash /fixture/locked-openxc7.sh
```

The script synthesizes, places, routes and packs all three conventional
references. It then reopens A, attempts continuation with A alone, splices B
into locked A, and splices C into locked AB. If the locked AB attempt fails,
the C probe uses the conventional AB as a diagnostic parent. `parents.tsv`
records that choice. The donor builds supply only the newly added packed
cells and their BELs. Existing cells and route triplets come from the
immediate parent. The runner never gives the native router permission to
drop all bindings or reroute the full design unrestricted.

In the pinned offline Vivado 2024.2 Podman runtime, mount the installed
SquashFS read-only at `/opt/Xilinx`, the fixture at `/fixture`, and a fresh
attempt directory at `/work`. From `/work`, run the following with separate
logs and journals:

```sh
vivado=/opt/Xilinx/Vivado/2024.2/bin/vivado
for top in a ab abc; do
  "$vivado" -mode batch -source /fixture/reference-vivado.tcl \
    -log "reference-$top.log" -journal "reference-$top.jou" -tclargs /fixture "full-$top"
done
for mode in scoped locked attach-edit; do
  "$vivado" -mode batch -source /fixture/locked-vivado.tcl \
    -log "$mode.log" -journal "$mode.jou" -tclargs /fixture "$mode"
done
```

The `locked` mode is expected to exit 1. On the host, from this fixture
directory, run the audit for each published native inventory. Exit 1 means
strict admission failed. The JSON captures the actual reason.

```sh
python3 audit_locked_vivado.py "$vivado_attempt" locked ab
python3 audit_locked_vivado.py "$vivado_attempt" attach-edit ab
python3 audit_locked_vivado.py "$vivado_attempt" attach-edit abc
```

The existing `probe-reservations.py` checks the exact saved #21 reservation
exports and both conventional transitions. The Nix composition tests reject
incompatible clocks, pin claims and interface definitions before a build.
The fixture unit tests reject occupation of a spare BEL inside an owned site,
removal of a predecessor route binding, and missing or altered sink records.

## OpenXC7

The original reporting JSON aborted at import with `dict::at()`.
Translating the site BEL and site-wire aliases to the pinned chip database's
native tile names let the binary import and re-export A. The connected pin
mappings, cell parameters, BEL bindings and exported wire/PIP pairs matched
after normalization. The comparison converts both snapshots to chip
database tile names and resolves occupied sites from their BELs.
It also checks exported cell attributes, including pad settings and packed
pin attributes. Both top-level ports and three cells' disconnected pin
declarations disappeared from the re-export. The evidence index links the
comparison of the original site-form input with the tile-form replay.

Attempting routing from that import with all predecessor bindings restored
failed even with A alone. The A, A → AB and conventional AB → ABC probes all
stopped at the global clock pass with `w2n_entry == nullptr`. In the pinned
source, `route_clocks()` unconditionally binds a BUFG source wire that the
packed route import already bound. The root-only control omits that one
serialization entry, leaving the old clock PIPs in place. The clock pass
then advances, but router2 fails resolving `A6` on the original packed
`$PACKER_GND_NET$LUT10`. These failures require a reloadable packed state
that carries the I/O and site-pin mappings, a clock pass that can extend a
restored route, and an exclusion mechanism or complete audit for reservations
and configuration. The [pinned clock router](https://github.com/openXC7/nextpnr/blob/93b4a52731d006e1504fd6a455a5d820820e080f/himbaechel/uarch/xilinx/pack_clocking.cc#L480)
and [export](https://github.com/openXC7/nextpnr/blob/93b4a52731d006e1504fd6a455a5d820820e080f/himbaechel/uarch/xilinx/xilinx.cc#L827)
identify the import and continuation paths.

| OpenXC7 prefix | Synthesis (s) | Route (s) | Frames and bitstream (s) | Fmax (MHz) | Modeled hold violations |
| --- | ---: | ---: | ---: | ---: | ---: |
| A | 6.506 | 7.269 | 3.120 | 684.46 | 0 |
| AB | 6.609 | 6.874 | 2.676 | 684.46 | 0 |
| ABC | 6.156 | 8.329 | 2.699 | 635.73 | 0 |

The pinned fpgatool timing checker accepted all three reference routes,
clock constraints, detailed endpoint connectivity, modeled hold and resource
counts. A → AB took 0.756 s for the splice and 0.302 s to reach the failing
routing operation. The independent conventional AB → ABC diagnostic took
0.867 s and 0.348 s. These costs include importing the chip database and
loading the native executable for the relevant phases. Donor synthesis and
routing are included in the conventional reference costs. The splice and
continuation times are failure latencies.

Icarus ran the 24-cycle behavioral oracle on the source and on the three
mapped reference netlists. To export the latter, run
`yosys -Q -p "read_json $top/mapped.json; hierarchy -top $top; write_verilog -noattr $top.v"`
for each prefix in the pinned shell. Compile the resulting modules with
`layers_tb.v` and `$(yosys-config --datdir)/xilinx/cells_sim.v` using
`iverilog -g2012 -s layers_tb`, then run `vvp`.

### Native checkpoint continuation patch

The opt-in `nextpnr-route-checkpoint` package reuses a BUFG driver wire
already bound to its own clock. It rejects a conflicting owner or an
incoming PIP on the driver. Its separate checkpoint export captures the
packed design before post-route LUT pin legalization, while the logical
sinks still match the router's PIP graph. The importer restores the
top-level ports and disconnected pin declarations from that checkpoint.
The production package and chip database retain their existing pins.

In the [checkpoint experiment](README.md#openxc7-checkpoint-continuation),
reopening A with the clock root and all route bindings locked preserved its
complete cell and route inventories, FASM features and decoded frames.
The router added B, then used that AB checkpoint as the actual parent of
ABC. Both additions preserved predecessor cell and port configuration,
placement and owned PIP bindings. New endpoints used the data, clock,
enable and reset nets. AB and ABC closed at 100 MHz with six and eight
timed registers, respectively, and zero modeled hold violations. The
continuation routes took about 2.5 s each, compared with 6–8 s for the
conventional placement and routing runs, excluding synthesis and packing.

The exact packed bitstreams preserved the frame values for all earlier
emitted FASM fields, including required zeros. During A → AB, six bits in
the conservative window of A's occupied CLB tile changed. X-Ray attributes
them to three new PIPs in neighboring `INT_L_X2Y10` that shares frame words
with that CLB. AB → ABC left the predecessor window unchanged. The fixture
gate still requires the declared attachment grants and preservation of
the predecessor tile windows. This experiment used donor placements from
conventional builds. A repeat with a seed-2 B donor failed to route its
data sink. Neither result qualifies OpenXC7 bitstreams for board testing.

### Guarded OpenXC7 placement and planned grants

The follow-up adds `freeze-routing-tiles` to the opt-in tool. Existing
PIPs in those tiles must be locked, and the native router cannot acquire
another PIP there. In the original placement, freezing A's slice tile
and adjacent INT tile prevents the new B data sink from routing.
The updated placement moves only the newly added B and C cells.

The planning run records four registered attachments and both layers'
local constant branches. A second run implements A again from its mapped
netlist, then uses its own checkpoints for both additions. The replay
matches the predeclared placement and grants, including the new sinks for
CE and SR, and rejects collisions with predecessor resources. The audit
reconstructs each routed input from its exact immediate parent checkpoint.
The original task #21 specimen remains the reference for its own sites
and reservations.

A → AB leaves all 20,770 predecessor mask bits unchanged. AB → ABC leaves
all earlier emitted FASM fields unchanged, but the new C data branch uses
`INT_L_X2Y4.ER1BEG3.LOGIC_OUTS_L16`, changing two bits in the conservative
window for B's occupied slice tile. X-Ray attributes both bits to the new
PIP and associates neither bit with a mapped feature in the overlapping
CLB. The full-window check keeps those bits protected. Routing with that
INT tile frozen failed for the alternative C placements tested. A separate attempt to save this
branch as an unused tap in AB triggered the native route checker's
`valid_wires_for_net.count(w)` error. The runner now treats logged errors
as failures even when nextpnr returns zero. The existing ownership gate
still rejects ABC and its bitstream remains software diagnostic evidence.

## Vivado

`write_checkpoint -cell u_a` and `read_checkpoint -cell u_a` succeeded.
The seven A primitives kept their LOC/BEL bindings. The scoped import left
five unrouted nets and one net with routing errors. All four A clock sinks
became unrouted and the clock retained an antenna from the AB checkpoint.
Whole-design boundary routes need a separate mechanism when restoring a
scoped checkpoint.

Opening the whole A DCP and locking routing also succeeded. Directly attaching
B under that lock produced `[Netlist 29-48]` and the new B clock pins had no
net. Vivado returned from `connect_net` normally, so the probe checks the
actual sink after each attachment. In the separate `attach-edit` probe,
temporarily clearing and restoring `DONT_TOUCH` on only the data and clock
net segments let Vivado attach the new sinks and route both prefixes. ABC
used the actual routed AB diagnostic checkpoint.

The two conventional-parent candidates preserved the exported predecessor
primitive placements, selected INIT and inversion properties, BEL pin
mappings, and pre-existing PIP pairs. Both failed admission because the
declared data taps were absent and the data and clock additions used paths
outside the published grants. The AB candidate also occupied A's reserved
`SLICE_X1Y4`. Vivado listed the same fabric route for the new CE nets and
the unchanged predecessor POWER net. Constant ownership remains unverified
for these candidates.

### Verified prebound checkpoints

The follow-up starts from the digest-bound partitioned ABC specimen. It
removes C and then B in a preparation pass and runs
`route_design -preserve` to discard unused branches. The surviving data
taps lie on the LED routes. The two projected parents allow separate tests of
the exact published grants. The conventional parent diagnostic above uses
its own AB output for the C attempt.

From an empty Vivado attempt directory, mount the partitioned specimen
checkpoint read-only and run:

```sh
"$vivado" -mode batch -source /fixture/prebound-vivado.tcl \
  -log prepare.log -journal prepare.jou -tclargs /prior/partitioned.dcp
```

Run `python3 check_prebound.py "$vivado_attempt"` on the host before
continuing. It verifies the specimen export hash, complete parent routes,
exact projected PIP trees, reachable data and clock taps, and unused future
reservations. It writes SHA-256 receipts for the checkpoints, native
inventories and route templates. The continuation checks them before
opening and locking each predecessor:

```sh
"$vivado" -mode batch -source /fixture/locked-vivado.tcl \
  -log continuation.log -journal continuation.jou -tclargs /fixture prebound
```

The continuation places the added registers and LUT at their planned BELs,
attaches the declared sinks, and supplies the exact route trees with
`set_property FIXED_ROUTE`. Run `audit_locked_vivado.py` with
`prebound ab` and `prebound abc` to check the native exports. The audit
resolves the declared register identities to native pins, verifies the taps
in their original and immediate parents, and grants only the exact branch
resources that connect to every declared sink. It checks reserved sites,
nodes and PIPs even when a branch fails verification.

Vivado fully routed both prebound additions and implemented all four grants.
The audit found no removed predecessor PIPs, moved cells or changes in the
exported primitive configuration. Both candidates pass setup, hold and
native route checks. Those independent runs left the constant paths and
configuration ownership unverified.

The clock-enable trace reopens each retained routed checkpoint and queries
the native logical pin, BEL pin, fabric site pin and used site PIP:

```sh
"$vivado" -mode batch -source /fixture/trace-vivado-ce.tcl \
  -log ce-trace.log -journal ce-trace.jou -tclargs "$checkpoint" ce-trace.tsv
```

Vivado identifies `b_ce` and `c_ce` as POWER nets. Each repeats the nodes
and PIPs of A's unchanged POWER net in `SLICE_X0Y5`, including the fabric
path to `CLBLL_LL_A6`. The new register CE pins have no exported fabric
nodes. Their placed sites select the `1` input of `CEUSEDMUX`. The
corresponding fabric CE site-pin nodes are absent from the duplicated
listings. The export therefore supplies no end-to-end path from A's listed
fabric route to a new CE sink. The audit records the duplicated listings
and missing endpoints as an attribution gap in the native inventory.
The following chained experiment adds frame and control-packet evidence.

### Projected-checkpoint control

This control starts from the projected `prepared-a/` checkpoint above.
Chain mode routes B into A, saves AB, then reopens that same AB to add C.
The projected chain passed the modeled frame checks. The combined auditor
rejects its origin because A was obtained by removing B and C from
implemented ABC.

### Standalone A → AB → ABC

In a fresh Vivado attempt, copy `specimen.tsv` and
`prebound-templates.tsv` from the verified planning attempt. Mount its
`prepared-a/routed.dcp` read-only at `/plan/routed.dcp`.

```sh
"$vivado" -mode batch -source /fixture/standalone-vivado.tcl \
  -log standalone.log -journal standalone.jou -tclargs /fixture /plan/routed.dcp
python3 /fixture/check_prebound.py . --standalone
```

The script reads A's planned locations, BELs and route trees, closes the
planning checkpoint, and runs `synth_design -top a` from RTL in a fresh
project. It applies hard pblocks for A, B and C, binds the planned data and
clock routes and implements A. The A verification confirms that the taps
are reachable and future reservations are free before the continuation
locks the checkpoint. The continuation then adds B, reopens the exact AB
DCP it produced, and adds C. The combined audit verifies effective XDC,
placement, cell configuration, routing, attachment grants and constants
across both transitions.

```sh
"$vivado" -mode batch -source /fixture/locked-vivado.tcl \
  -log chain.log -journal chain.jou -tclargs /fixture chain
for stage in prepared-a chain-ab chain-abc; do
  (
    cd "$stage"
    "$vivado" -mode batch -source /fixture/pack-vivado.tcl -tclargs routed.dcp
    # For a new attempt only: publish the natively packed image.
    # Never replace an existing physically qualified output.bit.
    (set -o noclobber; cat packing-reference.bit > output.bit)
    "$vivado" -mode batch -source /fixture/trace-vivado-ce.tcl -tclargs routed.dcp ties.tsv ties
  )
done
```

Mount the fixture and checkpoint inputs read-only for native packing, with
a separate writable output directory. In the pinned OpenXC7 shell use
X-Ray to decode the complete, uncompressed bitstreams:

```sh
database="$PRJXRAY_DB_DIR/artix7"
for stage in prepared-a chain-ab chain-abc; do
  bitread -C -part_file "$database/xc7a35tcpg236-1/part.yaml" \
    -o "$stage/output.frames" "$stage/output.bit"
done
python3 /fixture/admit_sequence.py . "$database" > strict-admission.json
```

The auditor re-decodes each exact bitstream with pinned X-Ray `bitread`
and verifies that the result equals the retained frame export. Substituting
A's bitstream alongside AB's retained frames was rejected on the real decoder.

### Round-two admission verification

The native packing script hashes the routed DCP before opening it, packs
that checkpoint in Vivado 2024.2, verifies the DCP hash again, and emits
`packing.tsv` binding the checkpoint and `packing-reference.bit` digests.
The auditor checks this receipt and compares the entire configuration packet
stream of the candidate with the native packing reference, including frame
data and CRC words. Only the leading bitstream metadata is excluded from
this comparison. The receipt is trusted local execution evidence, not a
cryptographic signature from Vivado.

The original A, AB and ABC checkpoints were independently repacked from
read-only mounts in `task22/packing-review.xb986jab`. All three packet
streams matched exactly. The original bitstreams, frame dumps, checkpoints
and physical observations were not replaced. The revised combined audit
passed again, with 87 and 77 changed configuration bits and zero changed
predecessor tile bits. The new evidence index records the native commands,
logs, receipts, packing references and revised admission verdict alongside
the original qualification records.

The timing gate additionally requires consistent `check_timing` index and
detail counts for `no_clock` and `unconstrained_internal_endpoints`, both
zero. The DRC gate requires a recognizable full-design default ruledeck
summary, unlimited checks, a complete severity table with matching totals,
and zero errors or critical warnings. The genuine reports pass; their one
CFGBVS-1 warning remains explicitly recorded. The LEDs remain intentionally
without external output-delay constraints.

Four negative controls were run against copies of the actual retained
attempt: replacing both A and AB bitstreams and matching frame dumps with
ABC's pair, empty DRC, one unconstrained internal endpoint, and one
unclocked register. Each failed the revised combined admission gate.
The replay did not operate the board or constitute a new physical test.


| Standalone Vivado transition | Implementation (s) | Setup / hold slack (ns) | Predecessor mask bits | Changed in predecessor mask | Changed in added-resource masks |
| --- | ---: | --- | ---: | ---: | ---: |
| A → AB | 81.540 | 8.239 / 0.238 | 20,751 | 0 | 87 |
| AB → ABC | 61.616 | 8.239 / 0.198 | 30,745 | 0 | 77 |

Each image contains 5,408 frames. All non-ECC configuration changes fall in
the newly occupied tile windows or new route fields. The predecessor mask
includes entire placed-site tile windows and the transmitted select fields
for its reported programmable routes, including required zeros. It covers
the clock pad's direct ILOGIC path using X-Ray's `ZINV_D` and
`IDELMUXE3.P1` fields. The native control-packet sequence and register
writes match after excluding frame data and CRC values. The ECC comparison
counts 195 and 163 changed checksum bits, respectively.
[Pinned Xilinx FASM writer](https://github.com/openXC7/nextpnr/blob/93b4a52731d006e1504fd6a455a5d820820e080f/himbaechel/uarch/xilinx/fasm.cc)
· [X-Ray frame ECC](https://github.com/f4pga/prjxray/blob/master/lib/xilinx/xc7series/ecc.cc)

The native traces and the decoded `CEUSEDMUX` and `SRUSEDMUX` fields agree
across the chain. The slices select local enable-high and reset-low inputs.
Neither new sink's fabric endpoint appears on the duplicated POWER
listing. The actual A VCC-to-LUT path uses X-Ray's default `IMUX_L4`
selection. All ten modeled alternative-selector bits stay zero across
both additions. This gives separate evidence for the new local ties and
the preserved predecessor VCC path.

All three checkpoints passed routing, timing and resource checks. Vivado
zero-delay post-route netlists passed the 24-cycle Icarus oracle with the
pinned Yosys XC7 simulation models. Export them with
`write_verilog -mode funcsim -rename_top $top functional.v` with
`top` set to `a`, `ab` or `abc`.
Rename the repeated `layer_a` module and its instance type in each export
before compiling the three netlists together with `layers_tb.v`.
The standalone A implementation took 104.209 s. Its plan lookup took a
separate 14.609 s. The reusable fixture plan required about 75 s to implement
partitioned ABC and 45 s to project the planning checkpoints and capture the
templates. The projected diagnostic transitions took 55.531 s and 49.669 s
with those prerequisites already prepared. These measurements establish
preservation for a preplanned fixture. The first-use cost includes planning,
and the addition times exclude bitstream packing and verification.

| Vivado operation | Wall time (s) | Setup WNS (ns) | Hold WHS (ns) | Timed FFs |
| --- | ---: | ---: | ---: | ---: |
| A full | 109.552 | 8.239 | 0.242 | 4 |
| AB full | 103.899 | 8.659 | 0.230 | 6 |
| ABC full | 93.673 | 8.663 | 0.146 | 8 |
| A → AB, fully locked | 14.157 | — | — | — |
| A → AB, boundary-edit diagnostic | 42.882 | 8.239 | 0.242 | 6 |
| AB → ABC, boundary-edit diagnostic | 36.595 | 8.239 | 0.198 | 8 |
| Prepared A → AB, exact grants | 49.825 | 8.239 | 0.238 | 6 |
| Prepared AB → ABC, exact grants | 44.448 | 8.239 | 0.198 | 8 |

Full-run measurements include synthesis, placement, routing, reports and
reference bitstream generation. The addition measurements include parent
restore, locking and the attempted edit and reroute, with no bitstream
generation. All Vivado full references and both boundary-edit diagnostics
report complete routing, zero setup and hold failures, zero DRC errors and
two to four slice LUTs with four to eight FFs. The configuration-bank
warning `CFGBVS-1` remains in the fixture reports. The output loads are
indicator LEDs and have no external capture clock.

## Physical exercise

The operator authorized loading the audited standalone AB and ABC artifacts
into SRAM and rebooting from the existing flash, with APPLEPIE Board Cam
observations. Under the same exclusive lease, openFPGALoader 1.1.1 identified
one XC7A35T (IDCODE `0x0362d093`) and reported `ISC_DONE=1` and `DONE=1` for
both loads. The independent JTAG STAT reads were both `0x501079fc`, with DONE
and INIT_B asserted and no configuration error flags.

| SRAM image | LD0 | LD1 | LD2 |
| --- | --- | --- | --- |
| Starting state | Dark | Dark | Dark |
| AB | Lit | Lit | Dark |
| ABC | Lit | Lit | Lit |

The Board Cam images establish time-averaged LED activity. The cycle-by-cycle
registered behavior comes from the post-route simulation. The image assertion
checks that mean green intensity in each 18 × 18 LED region rises at least
0.20 above its baseline on a 0–1 scale. Both expected patterns passed.
The runner stopped after the AB capture, so ABC testing resumed under the
same lease after a JTAG recheck of AB.

The JTAG reset cleared the SRAM image. STAT stayed at `0x5000190c`
with DONE low, and `BOOTSTS=0` reported no valid boot-history entry.
An alternate JPROGRAM followed by a TAP reset gave the same result.
The final Board Cam image also shows the DONE light dark. No flash write
command was issued. The board was left unconfigured and the lease was
released. The operator was asked to try the board's PROG button or identify
the prior SRAM image so restoration can be verified.

## Evidence and retention

[Machine-readable results](sequential-evidence.json) bind the observed
checkpoints, native routing/ownership evidence, timing, costs and bitstreams
to their SHA-256 digests. The relative artifact paths use
`~/.local/share/abc-company/fpga/` as their root. The additional compile runs
of this tiny fixture were bounded offline software tests using the installed
tools, a read-only toolchain, one CPU, per-process limits and fresh output
directories. They required no downloads, toolchain installation, or
eviction. The task retained about 139 MB of locally allocated experiment
data, including about 25 MB for the standalone chain and board observations.
The host had about 65 GB available, above the 20 GB reserve. Preserve the
exact standalone checkpoints, bitstreams and physical evidence together
with the planning artifacts named in the digest index. Their shared roots
are registered in the storage policy. The guarded OpenXC7 replay, declared grants, mapped reference inputs,
compiler binary, relevant negative-control attempts and the Vivado packing
replay are now explicitly registered as protected shared evidence. The
registry excludes the unrelated compiler build tree and planning-run
scratch. The original 314 indexed artifact identities remained unchanged
through the round-two verification. The source, experiment record and
digest index are checked in.
