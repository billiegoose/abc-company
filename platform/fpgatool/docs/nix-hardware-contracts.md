# Typed hardware component and machine contracts

The maintained pure Nix API is `lib.evalMachine modules` (plan version 2),
with `fpgaModules.component` and `fpgaModules.machine` as its option modules.
It is independent of flakes and does not run tools, create HDL, acquire a
board lease, or qualify an implementation. The root flake exposes the
historical additive A, AB and ABC examples through
`fpgaMachines.additiveFixture`. Their fixture-specific version-1 ownership
projection is not a generic physical ownership manifest.

## Component definitions and machine instances

Use `components.<key>` for an immutable definition with a vendor, library,
name and version identity. Definitions declare `views`, `ports`, `clocks`,
`registers`, and qualification requirements. The machine's
`instances.<hdlName>` selects a component key, a view, a local-to-machine
clock map and optional elaboration parameter overrides. Multiple instances
can select the same definition. Different definitions claiming the same
identity must be structurally equal. Board pins and instance names do not
belong in component definitions. Records have one owner; use named records
rather than concatenating modules into an ordered list implicitly.

Views declare a top, format, ordered repository-relative `sources`,
compatible backends (`openxc7` or `vivado`), and scalar parameter defaults.
Instance overrides must name an existing parameter and have the same type.
Parameters must preserve the declared port/register/clock contract; use a
separate versioned definition for a different interface. Evaluation checks
path shape, not source existence or actual HDL signatures. Later elaboration
and linking must verify the selected source closure, parameters, port ABI and
backend format; a declared compatible view is not proof of tool support.
Yosys JSON and Vivado DCP views are backend-specific and cannot be
reparameterized. Source order is preserved, not sorted or inferred.

## Signal and integration rules

- `registered-sample-v1` retains its original one-bit, rising-edge,
  no-reset, zero-power-up, one-sample-per-cycle contract. The capture register
  samples the launch register on the next edge. `registered-vector-v1`
  carries a whole unsigned bit vector each cycle, with the same next-edge
  capture semantics and no handshake, flow control or implicit truncation.
  Its edge, reset and initialization are explicit. Neither protocol
  guarantees the consumer's internal processing latency.
- Registers have a local clock, width and initialization contract. Ports
  bind to named registers with matching width, clock and initialization.
  Initialization is an exact-width MSB-first binary string for `power-up`
  or `reset`, or null for `unspecified`. A reset initialization requires a
  reset contract. Register bindings are unique within a component.
- A local clock has a port, exact frequency, edge, and reset contract
  (none, synchronous, or asynchronous; explicit active polarity and release
  behavior). Instances map local clocks to named machine domains. Equal
  frequencies do not imply equal domain identities. A multi-clock component
  declares independent domains or integration; links never cross domains
  directly, even when one endpoint is an integration component.
- Machine `clockPins` and `resetPins` declare external sources, with an
  explicit matching reset-source contract. Reset identities cannot be
  shared across different machine domains. This version supports externally
  supplied clock/reset domains only; generated clocks, synchronized reset
  distribution and other internal clock/reset sources need a future explicit
  source contract. No electrical or CDC correctness is inferred from a pin.
- `links` connect output to input with the same protocol, width, domain and
  initialization. Each input has exactly one driver. Fanout is rejected
  except for a declared registered observation output in addition to one
  internal consumer. An actual fanout adapter must expose separate launch
  registers. `pinBindings` map whole vectors to unique board pads in
  LSB-first order, and explicitly select `observation` or `external` mode.
  The latter requires an integration component with external capability.
- Other protocol names may be declared, but direct wiring is rejected unless
  an actual endpoint declares protocol integration. A `kind = "integration"`
  component must name its capabilities (`cdc`, `reset`, `protocol`,
  `fanout`, `external`) and qualification requirements. These declarations
  do not certify a synchronizer, converter, reset adapter, or fanout circuit;
  implementation and HDL qualification must establish the actual behavior.
  There are no link-level compatibility waivers.

Qualification is an accumulated, sorted set of requirements, not pass
results. Pin, register and link admission is logical; timing, implementation,
actual HDL, electrical compatibility and physical qualification are separate.

## Placement intent

Component `placementRoles` declares stable local roles and resource classes;
`placement.groups` can describe movable proximity or relative groups.
Machine groups use `{ instance, role }` members and can also specify anchored
regions or fixed sites. A platform declares supported resource classes per
coordinate system. The evaluator checks field combinations, membership,
resource classes, nonempty bounds and conflicting group definitions. Ordered
relative offsets or fixed sites correspond to ordered members. No group
implies exclusive ownership, and distinct groups do not override one another.
This is logical intent only: no real device grid, site legality, backend
capability, role lineage, physical intersection or placement satisfaction is
claimed by this evaluator. Those are subsequent constraint-generation and
implementation acceptance responsibilities. Required intent must not be
silently discarded by a backend.

## Reproduction

The original experiment under `platform/fpgatool/experiments/additive` remains
unchanged, including its RTL, constraints, Nix prototype and physical audit
evidence. The maintained definitions use the separate component-only RTL files copied verbatim from
the historical fixture; the generation check verifies that equality. The new
plan does not confer its qualification on a new bitstream. The legacy
`fpgaModules.registeredSampleV1` export is for reproducing that prototype,
not for authoring new machine modules.

From the repository root (using the pinned nixpkgs):

```sh
nix eval --json .#fpgaMachines.additiveFixture.ABC.ownership
nix eval --raw .#checks.x86_64-linux.hardware-contracts.drvPath
nix eval --impure --json --expr 'let p = import ./platform/fpgatool/experiments/additive/composition/nixpkgs.nix; lib = import (p + "/lib"); in import ./nix/checks/hardware-contracts.nix { inherit lib; }'
nix eval --impure --raw --expr 'import ./platform/fpgatool/experiments/additive/composition/tests.nix {}'
```

The hardware-contract check is pure evaluation plus a small text derivation.
The positive multi-clock, reset and placement examples in the check are
synthetic logical contracts, not implemented hardware. No kitchen-sink
cutover or backend build is performed by this change.

## Generated integration (projection version 1)

`lib.generateMachine { plan = lib.evalMachine modules; top = "machine_top"; }`
returns `{ manifest, files }`. The pure generator re-evaluates the authored
fields and compares the resolved plan, rather than trusting a caller-supplied
selected view. The historical fixture is exposed through
`fpgaMachineArtifacts.additiveFixture.{A,AB,ABC}`. Its generated files are:

- `integration.v`: named component instances and port connections, machine
  clock/reset inputs, external data ports and distinct internal nets. Port
  order is clocks, resets, then data pins (each group sorted by logical name).
- `constraints.xdc`: package pins and I/O standards, with vector bits assigned
  LSB first, and external clock periods derived from the exact domain rates.
- `integration.json`: versioned logical manifest, selected views and parameters,
  ordered typed source/netlist references, instance bindings, pins, clocks,
  reset contracts, placement intent and accumulated qualification requirements.
  Shared references are deduplicated while preserving each view's source order;
  conflicting ordering or format declarations fail closed.

The same evaluated contract and top name produce identical file bytes,
independent of module import order. Feedback is allowed only when every link
in its cycle has a validated direct registered ABI; a protocol integration
marker alone does not establish a registered boundary. This validates declared
contracts, not the implementation of a component's internal registers.

The extension boundary for independent synthesis and kitchen-sink linking is
this manifest and the ordinary `generateMachine` API. Verilog/SystemVerilog
views and backend-specific netlist references are projected; other languages
require an explicit elaboration adapter. Netlist references are not themselves
linked or verified by the generator. Later stages must verify source closure,
actual HDL/netlist signatures, parameter specialization, artifact identities,
and backend compatibility before implementation. The generated XDC covers only
external pins and clocks; local and machine placement intent remains explicit
in the manifest and must be enforced or rejected by the consuming backend.
The manifest status is `logical-unbound`: no cell, BEL, site, route, or frame
ownership, implementation acceptance, or physical qualification is inferred.
No maintained kitchen-sink alias is changed.

Run `nix eval --raw .#checks.x86_64-linux.machine-generation.drvPath` to
validate the pinned check graph. The check executes the original 24-cycle
Icarus oracle on generated A/AB/ABC wrappers, compares normalized effective
XDC to the reviewed historical fixture, and compiles a synthetic vector/reset
wrapper. To run the same tests locally with Icarus and Python available:

```sh
scratch=$(mktemp -d)
nix eval --impure --json --expr 'let p = import ./platform/fpgatool/experiments/additive/composition/nixpkgs.nix; lib = import (p + "/lib"); in import ./nix/checks/machine-generation.nix { inherit lib; }' > "$scratch/tests.json"
PYTHONDONTWRITEBYTECODE=1 python3 nix/checks/verify-machine-generation.py "$PWD" "$scratch/tests.json"
rm -rf "$scratch"
```
