# Strict sequential compilation on Basys 3

Task #22, 2026-12-04. The fixture targets `xc7a35tcpg236-1` at 100 MHz.
The tests use the registered A → B → C interface and the physical reservation
specimens committed by #21 at `b6c4660`. Neither tested flow admitted a
strict chain in the first experiments. The follow-up Vivado chain passed
the fixture's modeled constant and configuration preservation checks while
using its own AB checkpoint as ABC's predecessor. Physical qualification
remains pending.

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
taps lie on the LED routes. This prepares independent A and AB parents for
testing the exact published grants. The conventional-parent diagnostic above
uses its own AB output for the C attempt.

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

### Single A → AB → ABC chain

Run `chain` mode in a fresh attempt with the verified `prepared-a/` directory,
`prebound-templates.tsv`, and `verified-parents.tsv`. Only the A receipt is
consumed. The chained mode routes B into that A checkpoint, saves AB,
reopens that exact AB, and adds C. The machine report binds both parent
hashes. No independently prepared AB is needed.

```sh
"$vivado" -mode batch -source /fixture/locked-vivado.tcl \
  -log chain.log -journal chain.jou -tclargs /fixture chain
for stage in prepared-a chain-ab chain-abc; do
  (
    cd "$stage"
    "$vivado" -mode batch -source /vivado-tools/bitstream.tcl -tclargs routed.dcp
    "$vivado" -mode batch -source /fixture/trace-vivado-ce.tcl -tclargs routed.dcp ties.tsv ties
  )
done
```

Mount `tools/fpgatool/toolchain/vivado` at `/vivado-tools`. In the pinned
OpenXC7 shell use X-Ray to decode the complete, uncompressed bitstreams:

```sh
database="$PRJXRAY_DB_DIR/artix7"
for stage in prepared-a chain-ab chain-abc; do
  bitread -C -part_file "$database/xc7a35tcpg236-1/part.yaml" \
    -o "$stage/output.frames" "$stage/output.bit"
done
python3 /fixture/audit_sequence_frames.py . "$database"
```

| Actual Vivado transition | Routed seconds | Setup / hold slack (ns) | Predecessor mask bits | Changed in predecessor mask | Changed in added-resource masks |
| --- | ---: | --- | ---: | ---: | ---: |
| A → AB | 55.531 | 8.239 / 0.238 | 20,751 | 0 | 87 |
| AB → ABC | 49.669 | 8.239 / 0.198 | 30,745 | 0 | 77 |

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
This is a software result for this fixture and database. It supplies no
physical-board measurement or general guarantee for other FPGA designs.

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

## Evidence and retention

[Machine-readable results](sequential-evidence.json) bind the observed
checkpoints, native routing/ownership evidence, timing, costs and bitstreams
to their SHA-256 digests. The relative artifact paths use
`~/.local/share/abc-company/fpga/` as their root. The additional compile runs
of this tiny fixture were bounded offline software tests using the installed
tools, a read-only toolchain, one CPU, per-process limits and fresh output
directories. They required no downloads, toolchain installation, or
eviction. The task retained about 114 MB of locally allocated experiment
data, including exploratory attempts. The host had about 65 GB available at
closeout, above the 20 GB reserve. The raw directories and logs are ordinary
experiment evidence released from active use under the shared policy. The
source, experiment record and digest index are checked in. Hardware
qualification remains unclaimed.
