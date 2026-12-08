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

The original experiment under `tools/fpgatool/experiments/additive` remains
unchanged, including its RTL, constraints, Nix prototype and physical audit
evidence. The maintained definitions reuse the historical RTL, but the new
plan does not confer its qualification on a new bitstream. The legacy
`fpgaModules.registeredSampleV1` export is for reproducing that prototype,
not for authoring new machine modules.

From the repository root (using the pinned nixpkgs):

```sh
nix eval --json .#fpgaMachines.additiveFixture.ABC.ownership
nix eval --raw .#checks.x86_64-linux.hardware-contracts.drvPath
nix eval --impure --json --expr 'let p = import ./tools/fpgatool/experiments/additive/composition/nixpkgs.nix; lib = import (p + "/lib"); in import ./nix/checks/hardware-contracts.nix { inherit lib; }'
nix eval --impure --raw --expr 'import ./tools/fpgatool/experiments/additive/composition/tests.nix {}'
```

The hardware-contract check is pure evaluation plus a small text derivation.
The positive multi-clock, reset and placement examples in the check are
synthetic logical contracts, not implemented hardware. No kitchen-sink
cutover or backend build is performed by this change.
