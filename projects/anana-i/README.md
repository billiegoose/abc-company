# ANANA I — core machine

This is the minimum deployable machine proposed in the December 8 “Define
ANANA Hardware Foundation” discussion. Basys 3 supplies the 100 MHz oscillator,
Artix-7, configuration NOR flash, physical JTAG configuration interface and
four-digit diagnostic display. The design contains no generated clocks, CPU,
application assets, VGA, UART, switches/buttons, mouse, resident USER1/USER2
JTAG bridge, raw flash access service, filesystem mutation, or array writer.
Physical configuration JTAG remains available independently of resident logic.

## Layers and interfaces

- Platform adapter: `projects/anana-i/anana_core.py` is the sole physical
  flash and seven-segment owner. It uses the existing Basys 3 QSPI final-top
  pad binding and STARTUPE2 clock adapter.
- Foundation: `anana_i/core.py` instantiates one MFS1 reader and one
  first-fault reporter. There is no duplicate flash engine for boot versus
  application requests. `make_anana_core(filenames)` allows zero to four
  statically declared UTF-8 filenames; the standalone specialization has zero.
- Filesystem: mount verifies the complete 256-byte MFS1 header at 0x240000,
  without requiring any named file. It does not scan the journal at boot or
  validate all blobs. Named opens later scan the journal, and reads use the
  existing immutable handle and bounded byte stream. A valid byte must be
  consumed immediately. Requests use the single-clock command-ready contract.
- Fault policy: healthy standalone operation leaves the display blank. Boot
  failures are sticky until reconfiguration. `0101` identifies disabled QE,
  `0102` other QSPI startup failure, and `0201` an invalid MFS1 header.
  Applications may submit their own first-fault codes after successful boot.
  Later file failures are returned as `files.fault_code` without changing boot
  status. There is no automatic remount or retry policy.

## Ready-valid transport

[Channel primitives](CHANNELS.md) implement the replacement ABI v2 logical
request/response/payload records, independent two-entry elastic boundaries and
committed byte-stream framing. They remain separate from the qualified core and
fixed-name readers. `./test anana-i` checks their pinned native/HDL traces,
10,000-cycle randomized regression and canonical synthesis, alongside the
registry, ABI and core gates. No physical interfaces or services are enabled.

[Sparse routing](ROUTING.md) adds statically configured requester/service lanes,
hardware-bound source identity, principal-wide admission limits and deterministic
round-robin arbitration. Its board-free two-requester/two-service fixture checks
concurrent transactions, saved reply/stream ownership, cancellation and reset
fencing with exact native/HDL traces. It remains separate from production service
and machine composition.

[Optional resident JTAG](JTAG.md) adds the ANJ1 USER2 scan transport as a
separately instantiated ordinary principal-bound ingress. A full result buffer
isolates service progress from stopped TCK; versioned exchanges and a fenced
sequence/domain prevent stale retries from affecting replacements. The minimum
machine is unchanged and separately elaborated without BSCANE2.

## Fault namespace and flash provisioning

The canonical registry is [`anana_i/subsystems.json`](anana_i/subsystems.json).
It consumes the accepted [ABI v2 allocation](abi/v2/SPEC.md): 01 QSPI,
02 filesystem, 03 optional JTAG, 04 fabric router, 05 authority broker and
06 trusted lifecycle. Lifecycle has an address but no diagnostic allocation;
06–0F remain unallocated for faults. The high byte owns each active fault;
low byte zero is reserved. `NO_FAULT` is exactly 0000. A logical 256-ID
namespace does not require 256 physical ports; sparse routes may omit services,
including JTAG. Router/Broker diagnostic constants allocate the exact #132
symbols without changing ABI status bytes. The separate fabric component now produces
MALFORMED_FRAME, CHANNEL_STALL and DEADLINE for its documented first faults.

Generate all views with `python3 projects/anana-i/scripts/generate_error_codes.py`.
`--check` rejects stale/missing outputs, invalid allocations and disagreement
with the independently authored ABI schema. Generated `error_codes.py` and
`subsystem_ids.py` contain plain compile-time hardware constants;
`host_constants.py` provides canonical eight-byte addresses, diagnostic constants
and contextual legacy rows for host tools. `error_codes.tsv` remains a generated
compatibility view. Edit only the JSON registry, then regenerate.

The [legacy audit](REGISTRY.md) records the preserved raster/probe ranges,
contextual overlaps and 600D success marker. These ranges cannot be reassigned.
Run `python3 projects/anana-i/scripts/check_registry.py` for the bounded offline
registry, golden hardware/host vectors and sparse routing checks. `./test anana-i`
also runs that gate, the predecessor ABI gate and pinned core simulations.

ANANA assumes externally provisioned flash. Startup reads QE over single-bit
SPI and fails with `0101` if QE is clear, before any quad burst or filesystem
access. It does not issue WREN or WRR to enable QE. The existing generic
QSPI engine retains its auto-enable mode for other clients; ANANA selects
verify-only with a constant and never requests an array operation. Mapped
netlist inspection confirms `verify_only=1` and `requested_op=0`. Some shared
startup register logic remains; complete removal of unreachable write circuitry
has not been established.

Physical qualification: save original status/configuration registers and flash
contents' identity using the authorized JTAG programming path. Clear QE while
preserving other bits, verify it is clear, volatile-load ANANA and observe
`0101`. Set QE externally, verify it is set, reload the exact same bitstream
and observe a blank display with a valid MFS1 volume. A separate cold-power
persistence check must prevent the configuration-flash image from enabling QE
before the register readback; it was not part of the two-case test below.
Restore the agreed board state after qualification. A reviewed
external register path is provided by `Bridge.set_quad_enabled` in
`platform/fpgatool/flash_write_transport.py`, using the pinned SOJ v2 bridge.
It verifies JEDEC `010215`, preserves every other SR/CR bit, checks WEL and
exact register readback, and retains the broker interlock on uncertain
completion. Its caller must hold a board lease and explicit register-write
authorization. It issues no array program or erase command. The two-case
physical qualification is recorded in [`qualification.yaml`](../../nix/machines/anana-core/qualification.yaml) beside the Nix recipe.

## Composition and implementation status

`nix/machines/anana-core/default.nix` is the typed development recipe. Its
`design.entry` selects this project and `inputs = import ./_inputs.nix` consumes
the generated static source closure. Regenerate or check that list with the
shared tool:

```sh
python3 platform/fpgatool/generate_inputs.py nix/machines/anana-core/default.nix \
  --external pypeline --external fractions --external os --external re --external pathlib
```

Add `--check` to reject stale inputs without modifying them. Shared board,
flash, filesystem and display libraries remain explicit tool dependencies.

The core is not yet an independently synthesized component-netlist
machine or a maintained production registration. The current generic machine
schema has input/output ports only and cannot describe the four real flash
inouts and special configuration clock ownership. The draft uses the existing
board-facing Pypeline composition path rather than falsely declaring ordinary
unidirectional pins or inventing a second build pipeline. A later typed
physical integration adapter can make those boundaries explicit. No existing
production target is redirected to this draft.

The existing development entry point is:

```sh
./fpga build projects/anana-i/anana_core.py --recipe nix/machines/anana-core/default.nix --comb
```

Before treating it as a production target, run the new `test_anana_core` and
`test_file_reader` cases and existing filesystem, flash and fault-reporter
regressions, then check emitted HDL, exact physical pin ownership, STARTUPE2,
absence of resident JTAG/array mutation paths, and 100 MHz timing acceptance.
Confirm actual read-only behavior, boot result and fault display with separately
authorized hardware qualification. The pinned test runner passed 82 focused
tests covering boot fault priority, the full display scan, filesystem reads and
mounts, host filesystem operations, flash transport regressions, and external
QE provisioning, plus implementation acceptance and flash-safety regressions.
Python registry consistency, static source closure and Git whitespace checks
passed. The standalone top connects every core argument
explicitly because omitted hardware-call defaults are not wired by the pinned
compiler. A shared reader source change invalidates affected existing
source-based derivations if merged.

Project code and tests live here:

- `anana_core.py`: Basys 3 entry point.
- `anana_i/core.py`: reusable foundation and boot policy.
- `anana_i/subsystems.json`: canonical subsystem/address/diagnostic registry.
- `anana_i/error_codes.tsv`, `error_codes.py`, `subsystem_ids.py`, `host_constants.py`: generated views.
- `scripts/generate_error_codes.py`: registry validator and generator.
- `tests/test_anana_core.py`: boot and display behavior.

Run the project checks through the pinned shared runner:

```sh
(cd platform/fpgatool && ./test.sh -v test_anana_core test_file_reader)
```

## Implementation evidence — 2026-12-13

The canonical Nix development build passed elaboration, mapping, routing,
acceptance, packing, device identity and verified host export. Frozen source:
`/nix/store/rsa4cwva3k7359r6apy6qr22cg0jcnhw-source` (an uncommitted snapshot).
Pack derivation: `hppjzy6zl4hpgmhwny2w7v9gz2lrdlcx-fpga-anana-core-bitstream.drv`.

- Timing: 156.568 MHz modeled maximum against the 100 MHz requirement;
  zero hold violations on the pinned nextpnr modeled paths. This is not vendor
  timing signoff or physical board qualification.
- Resources: 700 mapped logic LUTs, 540 flip-flops, no BRAM or DSP, one
  STARTUPE2, and no BSCANE2 resident JTAG bridge.
- Flash acceptance: exact package pads, fabric-driven STARTUPE2 clock and
  tristate, and packed clock routing/DQ1 pullup features passed. Acceptance
  recognizes direct FDRE clock drivers and INV-to-LUT mapping, while verifying
  driver identity, flip-flop origin and physical sites after routing.
- Bitstream: 2,192,113 bytes; SHA-256
  `e7d64390931880ef576c5aedcb93ff5fc01aa737e86c42a5fb73d3eec3cc3df2`.
- Local output cache:
  `platform/fpgatool/build/nix-developer/e01a1dae332e4f30ac37851d7f3e76cf/7jjri5m6q5dl37g9fhjdadbsczasin80-fpga-anana-core-bitstream/`.
  Its `acceptance.json`, `bitstream-identity.json` and stage manifest bind the
  evidence to the exact artifact. These reproducible outputs are disposable
  caches under the workspace storage policy.

## Supervised physical qualification — 2026-12-14

The operator authorized volatile FPGA configuration, QE changes and the board
camera, and selected ANANA in SRAM as the final state. The current maintained
host client acquired the lab-broker lease for this native Codex thread.

- The pinned SOJ v2 bridge identified FPGA `0x0362d093`, flash JEDEC `010215`
  and initial SR/CR `00/02`. Two independent complete 4 MiB reads matched;
  the existing MFS1 header was valid.
- QE clear: verified SR/CR `00/00`, loaded the exact ANANA bitstream with
  FPGA DONE acknowledged, and observed `0101` in the board-camera image.
  Operator response: “Confirmed: 0101”.
- QE set: an independent full-array comparison remained unchanged, SR/CR
  verified `00/02`, and the same bitstream loaded with FPGA DONE acknowledged.
  The camera showed a dark display. Operator response:
  “Confirmed: display stays blank”.
- Final audit: another complete array comparison matched the original,
  SR/CR remained `00/02`, and the same ANANA bitstream was left in SRAM.
  The final camera image showed a dark display. Broker check-in completed;
  status showed no checkout, overdue operation or unresolved operation.

Every array read contained 4,194,304 bytes with SHA-256
`49cd54b150840658c5b77c750f1584be8f3fec177726c135151d61fdf2bdc05b`.
The original array backups, exact stimulus script, register and configuration
transcripts, observations and photographs are retained locally under
`platform/fpgatool/build/physical-qualification/basys3/anana_core_20261214_0339/`.
Preserve the original flash recovery data according to the storage policy.

The evidence establishes these two visible fault-policy cases and unchanged
flash contents during the test. It does not instrument the internal boot-ready
signal, establish temporal display behavior, test an invalid filesystem on
physical hardware, or establish cold-power QE persistence. The machine remains
an explicit development recipe rather than a maintained production target.

## Relocation and main integration

Local `main` was merged before moving these files. Its OpenXC7 upgrade is
preserved without additional compiler-pin or timing-database changes. The
physical record above remains evidence for its exact historical bitstream;
moving sources or using the upgraded backend does not qualify a new artifact.

Relocation validation passed 132 focused tests, the 21-target registry check,
the Nix `target-modules` check, generated-input and fault-registry consistency,
and canonical elaboration of `projects/anana-i/anana_core.py`. The elaboration
derivation was `8bibq2qf48ikganqsn78hyplnm3as1i9-fpga-elaborate-explicit-registers.drv`.

## Authority research

The [general capability broker model](authority/SPEC.md) separates named resources,
immutable objects, principal-bound permissions, reservations and admitted work.
Its [two-column paper](authority/PAPER.pdf), [APPLEPIE source audit](authority/APPLEPIE-AUDIT.md)
and [#117 refinement plan](authority/REFINEMENT-117.md) are software research, not
hardware qualification. Run `bash projects/anana-i/authority/check.sh` from the
repository root with the pinned Lean toolchain; no lab lease or equipment is used.

## Principal-bound interconnect ABI

[ABI 2.0 RO-MFS1-1](abi/v2/SPEC.md) replaces discarded #117 using the accepted
#130 authority semantics. It specifies independent ready/valid channels, protected
principal-bound grants, scoped read-only MFS1 access and inspection. The
[machine-readable schema](abi/v2/abi.json), independent reference and golden
vectors are software specifications; no RTL or hardware qualification is implied.
Run `python3 projects/anana-i/abi/v2/check.py` from the repository root, followed
by `./test anana-i`. The historical token ABI remains in `authority/history/`.

The protected principal-bound fabric kernel and its software-only evidence are
documented in [AUTHORITY.md](AUTHORITY.md). Enable `secured=True` when integrating
public services; the transport-only factory is retained for predecessor tests.

### Coherent broker inspection (#122)

The default secured fabric implements canonical ABI v2 self and explicitly
authorized full inspection without exposing policy RAM or blocking broker
mutations during result transfer. See [INSPECTION.md](INSPECTION.md) for
provisioning, bounds, protected filesystem commit requirements and exact native/HDL
validation. The production minimum machine and its fixed-name readers are unchanged;
no resident physical JTAG bridge is required or installed.

### Private journal query engine (#123)

[JOURNAL.md](JOURNAL.md) documents the strict immutable MFS1 catalog, exact-name
LIST/HISTORY and verified BLAKE2s-128 resolution behind a bounded private flash
lane. It preserves the legacy reader and supplies #124 with a scoped query and
private result interface; it does not yet expose a public filesystem service.

[Scoped MFS1 streaming](FILESYSTEM.md) composes the actual secured fabric, strict
journal and a single verify-only QSPI owner with a bounded private result RAM.
The separate legacy core and Raster Engine remain unchanged.

The maintained MacBook read-only host commands and lease/authority boundaries are documented in [CLI.md](CLI.md).
