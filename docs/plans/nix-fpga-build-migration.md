# FPGA build architecture and Nix migration

2026-12-06 — Yardmaster #50 (Plan 6/T1). This is the architecture contract,
not a claim that all targets or stages have migrated. The November 29
[reproducible build proposal](2026-11-29-reproducible-fpga-builds.md) still
supplies the admission, provenance and qualification requirements; its TOML
implementation choice is superseded for migrated targets only.

## Scope and entry points

The root flake consumes `path:./tools/fpgatool/toolchain`; its nixpkgs follows
`toolchain/nixpkgs`, which follows OpenXC7's nixpkgs. Re-export the nested
packages and shells by identity, never by copying their definitions. OpenXC7
`9ab9e2d7f549e6665ccd2a3a94f75f1dafacf29f`, nixpkgs
`241313f4e8e508cb9b13278c2b0fa25b9ca27163`, existing compatibility patches,
PipelineC lock and timing database identities are unchanged. The two flake
locks must resolve the same external inputs; refresh the root lock from the
reviewed nested graph when deliberately updating pins, then check equality.
The relative input requires a Nix version supporting relative flake inputs
(the existing Linux image uses Nix 2.35.2). No additional framework is needed.
The Linux packages are not native Darwin tools. The current Intel Mac uses
its provisioned Linux Podman/Nix environment. The nested toolchain remains a
standalone entry point; `toolchains/asgard/toolchain` retains its separate
compiler/backend and lock.

Keep `./fpga` and `./setup` as compatibility interfaces. Only FPGA build
inputs, compilation, simulation and acceptance belong here. A font asset
used by firmware may be a derivation input; the general font Python setup,
raster editor Bun setup, APPLEPIE Swift setup and Project Portal dependencies
remain outside the flake. Do not add root application environments.

## Ordinary Nix boundaries and public attributes

`flake.nix` delegates to `nix/default.nix`; the latter wires the following
ordinary functions and modules. A flake is an entry point, not the build DSL.
All functions accept explicit dependencies rather than looking up `self` or
host state. The module layer uses `nixpkgs.lib.evalModules` and typed options.

| Path | Responsibility |
| --- | --- |
| `nix/lib/` | Pure resolution, source selection, registry, machine and stage interfaces. |
| `nix/schemas/` | Typed target and hardware option declarations, defaults, validation. |
| `nix/targets/`, project `fpga-targets/` | Target-owned configurations; one authoritative definition per migrated target. |
| `nix/hardware/` | Platform, component and integration modules, independent of the flake. |
| `nix/machines/` | Explicit machine assemblies selecting platform, instances, links and strategy. |
| `nix/packages/` | Functions constructing derivations from evaluated inputs and explicit upstream artifacts. |
| `nix/checks/` | Pure contract assertions and software-only check derivations. |

| Flake attribute | Contract / rollout |
| --- | --- |
| `lib.evalMachine modules` | Present: maintained typed hardware resolver (plan v2); see [hardware contracts](../../tools/fpgatool/docs/nix-hardware-contracts.md). `lib` is FPGA-specific, not a nixpkgs replacement. |
| `fpgaModules.component`, `fpgaModules.machine`, `fpgaModules.target` | Present: maintained component, machine and target options. `registeredSampleV1` remains a historical prototype export. |
| `fpgaMachines.additiveFixture.{A,AB,ABC}` | Present: pure research plans, not executable or qualified images. Future machine IDs include `kitchen-sink` (#72). |
| `packages.<system>.<name>` | Present: exact nested toolchain package derivations (including its default chip database). Future stage packages and accepted bitstreams; no fake placeholders. |
| `devShells.<system>.{default,simulation}` | Present: exact nested shells for its supported Linux systems. |
| `checks.<system>.architecture` | Present: reviewed lock and research contract assertions; a small software-only derivation. Future stage/recipe/qualification checks are explicitly registered. |
| `lib.evalTarget modules`, `lib.evalTargets moduleGroups`, `lib.resolveTarget registry name` | Present: typed, deterministic target projections and collision-checked registry resolution. `fpgaTargets."owner/target"` is populated by subsequent target migrations, not by duplicating TOML definitions. See [target modules](../../tools/fpgatool/docs/nix-target-modules.md). |
| `packages.<system>."owner--target--stage"` | Reserved naming for independently addressable stages (#54–56, #61, #63); use canonical target ID and stage, not aliases. `--bitstream` is only available behind acceptance. |

Register new entries through the appropriate `default.nix` composition
boundary (use explicit imports, not recursive directory discovery of
arbitrary Nix files). Owners modifying the same registry file must merge
attribute additions rather than replace another task's exports. Do not
publish future attributes until they have a working contract. #57 owns target
schema/alias validation, #64 owns machine schema, #54–56 own first stage
constructors. Keep stage APIs independent of flake package names.

## Evaluation, dependency graph and artifact contract v1

A recipe is checked-in logical intent: stable ID, source closure, preparation
adapter and parameters, platform/device, backend and strategy, synthesis and
ordered transformations, constraints, clocks, implementation options,
physical placement intent, and qualification requirements. Modules merge
defaults and reject unknown or incompatible inputs, conflicting pin/clock
claims and invalid ownership.
Return a fully forced, deterministic plan before execution. Evaluation may
read declared checked-in data and pinned inputs, but must not run target
preparation, import generated build results (IFD), start containers, inspect
hardware or provision Vivado. Evaluating Nix source is not a sandbox for
untrusted repositories. Only reviewed adapters are admitted for execution.

Derivation constructors consume the stage-relevant projection of that plan,
explicit source paths/derivations, pinned tools and preceding stage outputs.
Do not pass the whole machine plan or whole repository to every derivation:
filter sources while preserving all actual imports, assets and scripts.
Qualification fixtures and route seeds must not invalidate unrelated
elaboration or component synthesis. Ordered constraints, device identity,
backend options, transformation order and tool/patch identity must be inputs
at the earliest affected stage. No mutable output directory, current time,
worktree absolute path, or historical successful artifact as an implicit
input. Derivation identity is not proof of bit-for-bit reproducibility.

Proposed stage ABI (to be implemented by the owning tasks below): each
successful stage returns a derivation with an `$out` directory containing
`stage-manifest.json` plus its payload. Constructors accept named argument
sets, including explicit prior output derivations; pass those output paths,
not a host attempt directory or a string identifying the latest build.
Payload names below are canonical publication names; adapters may translate
native filenames internally. Reports/logs live under `reports/`.

| Stage | Required payload and boundary |
| --- | --- |
| `source` / `prepare` | Declared immutable source tree and deterministic generated entry/assets, with source identities; preparation executes only here, in a build or reviewed external runner. |
| `elaborate` | `rtl/`, ordered `rtl-files.json`, top and generated clock/constraint inputs; exact final HDL, including compiler characterization evidence if applicable. |
| `map` / component synthesis | `netlist.json` (OpenXC7) or native synthesized DCP/explicit backend netlist view, and effective constraints; retain original pre-transform netlist and ordered audited transform records where used. |
| `link` | `netlist.json` or named backend-native linked view plus instance/port mapping and constraints; no implicit resynthesis of previously mapped components. |
| `route` | Routed netlist and FASM for OpenXC7, routed DCP for Vivado; final timing, resource, pin and route evidence. Report exports are not automatically replayable native checkpoints. |
| `acceptance` | `acceptance.json` binds exact route, applicable mapped netlist, constraints, device/timing model and required gate results; missing/failing/unsupported gates reject. |
| `pack` / `bitstream` | `design.bit`, packing and device-ID evidence; consumes the exact accepted route and acceptance receipt, verifies identities before publishing. |
| `qualification` | Software/native and compiled-HDL results against the exact artifact/fixture identities; separate from implementation and physical attestations. |

`stage-manifest.json` v1 has `schema: 1`, `stage`, `backend`, `system`,
`device` (part or explicit null for board-independent stages), `inputs`
(named roles and SHA-256 identities), `options` (effective stage projection),
`tools` (actual revisions/patch/database/derivation identities as applicable),
`artifacts` (relative path, format, bytes, SHA-256), and `status: "succeeded"`.
For directory inputs, record a deterministic file inventory and its digest
or a NAR hash with explicitly named algorithm/encoding; do not call either
an individual file SHA-256. Record exact manifest byte digests for upstream
stage evidence. JSON uses UTF-8, deterministic ordering, explicit absent
values, and no self-hash. A consumer validates schema, role, format and
content identity before relying on an artifact. No absolute host paths or
secrets; store paths may be used as dependency identities, not portable
payload locations. Unknown mandatory formats or missing evidence fail closed.
Failed stages exit nonzero; do not publish a success directory or reuse an
old receipt. The host attempt records failure and available diagnostics.
The schema is a new stage ABI, not a replacement for the existing attempt
schema or research checkpoint evidence. Stage owners implement and test it
incrementally; do not invent success receipts for legacy evidence.

The conventional graph is source → prepare → elaborate → map → route →
acceptance → pack. Native/HDL checks depend on their actual inputs; pack must
not bypass required implementation or recipe-specific pre-pack checks.
Changing only route seed must reuse mapped outputs; changing a component's
source invalidates that component and dependent link/implementation, not
unrelated component synthesis. Changes to acceptance thresholds rerun gates,
not mapping. Physical placement intent enters the dependency graph at the
earliest stage that actually consumes it (see below). #48's ordered raster
transforms and corrected timing model, seed 4, explicit registers, fixed
elaboration, padding parameters, parity
buffering, memory audits and four clock roles must be preserved exactly from
its merged recipe, not inferred from older documents. OpenXC7 modeled hold
coverage and its narrow USER1 exception are not vendor timing signoff.

## Composition and strict additive implementation

Reuse the #21 [composition prototype](../../tools/fpgatool/experiments/additive/composition)
for component identity, selected RTL view, instance, clocks, registered
ports, links, order, pin binding and accumulated qualification requirements.
Its v1 protocol is one rising-edge sampled bit, one receiver per launch
register, one clock, no reset or flow control. Do not silently extend this
contract to UART, MMIO, CDC or multibit ports. #64 adds explicit semantics
and negative tests; #65 projects wiring and constraints. Platform owns
board/clock resources, components own interfaces and behavior, machine owns
instances, interconnect/arbitration, selection and integration constraints.
Components may also declare local placement intent without owning absolute
device coordinates; the machine resolves that intent with platform policy.

There are three independent capabilities:

1. Whole-design stage caching: the same machine can reuse elaboration/map
   when only routing changes. This is not component synthesis.
2. Independent synthesis and logical linking: each component has an ordered
   source closure, parameters, interface and backend-compatible view, mapped
   without the rest of the machine. Reuse exact component artifacts, verify
   compatible port/clock/primitive semantics and link them, then run ordinary
   whole-device route and acceptance. This does not preserve physical routes.
3. Strict physical continuation: explicitly opt in with exact immutable parent
   manifest and native checkpoint digests, verified effective constraints,
   device/database/tools, planned physical ownership and grants. Bind future
   attachments before freezing, protect occupied and reserved sites, routing,
   clock branches and coupled configuration fields (including zero bits).
   Reuse the #21/#22 native audit and packing/frame evidence schemas; require
   complete admission, preserved old bindings/configuration, exact granted
   additions, whole-machine timing/behavior and native packing verification.
   Missing evidence or conflict rejects; never fall back to conventional route
   under the strict label. Protect referenced parent checkpoints under retention.

The [#22 result](../../tools/fpgatool/experiments/additive/sequential-results.md)
passes the preplanned Vivado A→AB→ABC software audits and physical LED tests.
It is not proof of arbitrary additions to a frozen unplanned design. OpenXC7
checkpoint continuation remains experimental: A→AB passed the conservative
frame gate, AB→ABC did not. Preserve the opt-in patch and negative evidence;
reporting JSON alone is not a native checkpoint. Runtime partial
reconfiguration, bitstream patching and arbitrary independently routed
siblings are outside scope. #47's kitchen-sink prefixes are useful controls,
not proof of independent synthesis or complete qualification.

## Physical placement intent: proximity without absolute placement

The December 6, 2026 ChatGPT discussion “Vivado Physical Placement Feature”
identified a useful distinction: requiring logic to stay physically near
other logic need not specify where on the device it must go. Make that an
explicit part of the hardware composition architecture, rather than encoding
ad hoc absolute coordinates in component source or relying on hierarchy to
imply proximity. The placer should retain freedom to choose a legal origin
and internal arrangement unless a more specific contract requires otherwise.

### Semantics and proposed module interface

Keep these independent constraint kinds; none implies any of the others:

| Kind | Meaning |
| --- | --- |
| `proximity` | Members must fit within one bounded, movable footprint for a hard group, or preferentially fit for a soft group. No fixed origin or internal pattern; this is the intended high-level component abstraction. |
| `relative` | Members have specified relative offsets and, where needed, BEL roles in a device-specific coordinate system. A rigid pattern with movable origin, not merely a maximum extent. |
| `region` | Members are assigned to a specified legal area of the device; the area is anchored in device coordinates, but placements inside it remain free. |
| `fixed` | A specific site/BEL (or board-required pin) is fixed; only use when physically necessary or explicitly requested. |

A separate implementation strategy is strict physical continuation:
exact prior placements, routing and configuration bits must be preserved.
Even a hard proximity group or rigid relative macro does not preserve old
routing, confer exclusive ownership of a region, or qualify an independently
routed component. Placement and route preservation are distinct contracts.

The maintained component and machine schemas expose typed `placement.groups`
intent; backend projection and acceptance remain separate tasks. For example,
an illustrative component declaration (with roles declared separately):

```nix
placement.groups.pixelPipeline = {
  kind = "proximity";
  members = [ "stage0" "stage1" "stage2" ]; # stable component-local roles
  enforcement = "required";
  footprint = {
    coordinateSystem = "xc7-device-tile-v1";
    maxWidth = 4;
    maxHeight = 6;
  };
};
```

The illustrative numbers are not a qualified raster constraint. In v1,
width/height mean the inclusive bounding-box spans of the final resolved
member locations in one documented device grid: `max(x)-min(x)+1` and
`max(y)-min(y)+1`. All required members must satisfy both bounds. A tile
coordinate is not a slice coordinate; #64/#65 must define the exact grid,
coordinate extraction and supported site types for each platform and
backend. Do not compare incompatible coordinate systems or pretend a grid
metric guarantees timing. Mixed resource groups must admit only realizable
origins/arrangements on the heterogeneous device. No unconstrained fallback
if a required footprint has no legal placement. Prefer unanchored groups
rather than selecting one arbitrary permanent Pblock per component.

Members refer to stable logical roles declared by the component, not raw
Yosys/Vivado generated names, a heuristic name prefix, or all logic beneath
an accidentally retained HDL hierarchy. Instance-qualified group IDs and
role mappings prevent two copies of the same component from becoming one
macro. Machine-level groups may span component interfaces when warranted.
Platform owns the coordinate systems, legal sites and board reservations;
component owns its local groups; machine owns cross-instance groups and
integration/overlap policy. Groups are nonexclusive unless a separately
expressed ownership rule says otherwise. Reject unknown/empty roles,
invalid bounds, unsupported resource classes and inconsistent policies.
Intersect hard requirements; do not let module merge priority silently
weaken them. A group may be explicitly disabled or revised in the plan,
never silently downgraded by a backend.

### Backend projection and feasibility

* Vivado 2024.2: Pblocks constrain an anchored area, not a freely moving
  group; their soft/hard behavior must be set and verified explicitly. RPMs
  use relative coordinates (RLOC and a set or `create_macro`/`update_macro`)
  and can leave the origin movable; LOC and BEL fix placement at their
  respective granularity. An RPM fixes a pattern and is therefore not a
  general implementation of flexible bounded proximity. See AMD's
  [UG903, Using Constraints (2024.2)](https://docs.amd.com/r/2024.2-English/ug903-vivado-using-constraints)
  and [Assigning Relative Locations](https://docs.amd.com/r/2024.2-English/ug903-vivado-using-constraints/Assigning-Relative-Locations).
  Investigate a native flexible group facility or a deterministic search
  over legal footprint origins, using hard region constraints and allowing
  internal placement freedom. Record the chosen origin if using that
  adapter strategy; it is not part of the reusable component definition.
* OpenXC7: Yosys synthesizes/maps, not places. It can preserve explicitly
  selected identities or attributes as necessary but does not enforce
  proximity. nextpnr has generic fixed BEL constraints, region machinery
  (including the Python `createRectangularRegion`/`constrainCellToRegion`
  interface where exposed), and architecture-dependent placement clusters
  used for relative packing/placement. See upstream
  [constraints](https://github.com/YosysHQ/nextpnr/blob/main/docs/constraints.md),
  [netlist](https://github.com/YosysHQ/nextpnr/blob/main/docs/netlist.md) and
  [architecture API](https://github.com/YosysHQ/nextpnr/blob/main/docs/archapi.md).
  These are starting points, not evidence that the pinned patched XC7
  Himbaechel backend exposes arbitrary user-defined RPMs or movable
  flexible footprints today. Verify the exact pinned backend first:
  region enforcement, pre/post-pack membership and architecture cluster
  legality, including interactions with carry chains and LUT/FF packing.
  Prefer a thin explicit constraint interface using existing placer and
  architecture infrastructure over a new placement engine. If necessary,
  evaluate deterministic region-origin search or a reviewed opt-in patch.
  Do not change the production toolchain pin as part of the architecture.

Each backend advertises tested capability per constraint kind, coordinate
system, resource class and enforcement mode. An unsupported `required`
request fails admission; a `preferred` request may use an explicitly
recorded approximation or unsupported outcome, never masquerading as a
satisfied hard constraint. A rigid approximation of a flexible request
must be explicit because it reduces placement freedom. Region-search
adapters must document their deterministic origin ordering, limits, seeds
and failure reporting; timeout or exhausted search is not proof that no
legal placement exists. A backend can initially remain unsupported while
unconstrained targets continue to work. Do not claim that Yosys attributes
or a successful nextpnr/Vivado process exit constitute placement evidence.

### Stage dependencies, evidence and qualification

Pure module evaluation resolves group definitions, instance-qualified role
identities, enforcement and platform compatibility. Elaboration, mapping,
transforms, linking and packing establish role-to-physical-cell lineage;
record one-to-many transformations, merges and removal. For required groups,
ambiguous/missing members or unsupported transformations fail closed unless
an explicitly defined and reviewed role-resolution rule accounts for them.
Do not globally turn off optimization to preserve names. If a group needs
synthesis preservation or a packing constraint, only that necessary
projection is an input to the affected stage. Changes to route-only bounds
or origin preferences must reuse component maps; placement-driven PipelineC
characterization or synthesis directives, when explicitly selected, must
instead invalidate the affected earlier stage. Include the placement
projection, tool/patch/device-grid identities and search policy in the
appropriate derivation keys.

Extend the stage ABI with `placement-intent.json` (normalized groups,
role resolution and backend projection) and `placement-evidence.json`.
Both are required when placement intent is requested and may be omitted
for unconstrained designs. Bind both
to the mapped/linked and final routed artifact identities in the stage and
acceptance manifests. For each group record effective enforcement, members
and lineage, actual site/BEL and grid coordinates, bounding box or relative
offsets as appropriate, chosen origin if any, backend capability, conflicts,
and pass/fail/unsupported result. Validate the final routed placement
against the normalized request independently of the tool exit status;
missing evidence or any hard violation prevents acceptance/packing. Soft
outcomes remain visible in the attempt and reports. This audit does not
replace resource, clock, hold, setup, or full-device timing acceptance.
Reuse #49's structural/timing diagnostics for identifying candidates and
assessing effects, never as a substitute for routed timing evidence.

### Rollout and acceptance responsibilities

* #57 reserves target-level typed intent/projection; #64 owns component and
  machine group types, identity/merge validation and pure negative tests.
  #65 generates normalized constraints and role mappings; #66/#67 retain
  lineage through independent synthesis/linking. Keep this distinct from
  exact physical ownership/grants under #68.
* #52/#55 own OpenXC7 stage adapter hooks and placement reporting; #56 owns
  acceptance integration. #62/#63 own the corresponding Vivado translation,
  reporting and capability admission. Coordinate with #64/#65 when the
  schema is implemented; no premature support claims. If the pinned XC7
  backend needs a substantial patch, propose an explicitly scoped follow-up
  for user review rather than silently expanding the production migration.
* Before advertising a capability, run a small software-only fixture with
  two independent instances of the same group, and a variant reserving or
  occupying its former legal origin. Demonstrate distinct group membership,
  relocation without source changes, satisfied bounds, reusable mapped
  derivations for route-only intent, and unchanged functional/timing gates.
  Test exact relative offsets separately, hard region versus soft preference,
  impossible footprint, unsupported backend, missing/renamed/merged member,
  and tampered final placement evidence. Use suitable homogeneous and mixed
  resource cases, only advertising classes proven on the pinned backend.
  No bitstream publication for failed hard cases. Retain baseline vs
  constrained timing/resource evidence; a closer layout is not necessarily
  faster. #61/#69–72 may adopt qualified groups based on measured need, not
  by imposing arbitrary footprints on every component. #74 records support
  limitations and remaining follow-ups; legacy unconstrained recipes are
  unaffected and #73 remains gated on complete kitchen-sink qualification.

## Proprietary execution, attempts and physical boundary

Reuse #19/#44/#46's Vivado adapter, pinned offline Ubuntu runtime and private
read-only 2024.2 SquashFS in the Podman machine. #62 identifies the actual
image and installation by content digest, version and device/runtime identity;
#63 admits that exact input before execution. Do not copy the installation
into a public store/cache, provision it during evaluation or pretend an
arbitrary mutable `/opt/Xilinx` is hermetic. If a private sandboxed derivation
is impractical, the host runner realizes an explicit external stage from
immutable exported inputs and verifies/imports a digest-bound result under
the same stage ABI. That result is not an ordinary reproducible Nix cache hit;
record the execution boundary and trust assumptions. Keep private outputs out
of public substituters. Asgard remains isolated.

The host owns capacity admission (#53), unique attempt directories and
`build-manifest.json` (#8/#60), including failures and cache-hit evidence.
Record actual stage provenance, source/dirty identity, resolved recipe, output
hashes, commands, outcomes and qualification status; link immutable stage
outputs without changing them. An attempt is an execution record, not a
recipe or a store derivation. An accepted bitstream is not yet a promoted
baseline. Promotion uses checked-in qualification records tied to exact
bitstream/source/fixture hashes; historic evidence cannot transfer to a new
artifact. Root evaluation and checks never acquire hardware leases or call
physical adapters. `./fpga` host qualification retains #10 and #35–39's
APPLEPIE broker, explicit authorization, human observation and restoration;
flash writes require separate explicit scope. No USB, JTAG, UART to hardware,
camera or human prompt in any ordinary derivation/check.

Use the current `tools/fpgatool/storage-policy.json` and retention procedures,
not a per-worktree cache allowance. Current total cap 110,366,486,528 bytes,
minimum free reserve 20,000,000,000 bytes. Include store closures, profiles,
scratch, Podman backing allocation and protected evidence without double
counting; capacity is host-wide and disk-intensive operations serialized.
Nix GC roots/retention for accepted evidence and strict parents are host policy,
not a side effect of evaluation. Do not automatically evict protected artifacts.

## Yardmaster ownership and migration order

Ownership below uses board issue numbers (not reused plan-local T-numbers),
as inspected in the Yardmaster board on December 6. #50 owns only this
architecture and the root wiring. Its branch starts at `64a0839`; #48 is
already marked done on the board and exists on main at `44060da`, but is not
in this branch's ancestry. Later tasks must consume that merged implementation.
No changes to other task branches or board state are needed here.

| Existing work | Reuse / overlap owner |
| --- | --- |
| #2, #7–10 | Runtime evidence, recipe discovery and IDs, attempts, backend profiles and qualification adapters remain authoritative for legacy targets. #57–61 own typed Nix resolution, equivalence and CLI integration; #74 retires duplicate definitions. |
| #11–13 (done), #14–16 (backlog) | Keep exact existing peripheral/video/font qualifications. #14–16 own unfinished flash/filesystem/simulation registration and physical coverage; #58–59 consume registered recipes, #74 reconciles any remaining inventory. Do not register or physically test the same target independently. |
| #6, #40–42 | Reuse current storage policy, protected registry, retention/compression; #17 was discarded, not a second cache implementation to revive. #53 owns capacity integration and #74 closeout. |
| #18–20, #44, #46, #48 | Reuse provisioned Vivado, parity checks, shared backend stages and consolidated raster transforms. #51–56 own open-tool inputs and stage boundaries; #61 owns raster build migration; #62–63 own private execution integration. |
| #21–22 (done), #23 (ready) | #23 owns promotion of the proven strict additive demonstration and its recipe/qualification evidence. #64–68 own general Nix composition and strict strategy. Coordinate the shared recipe/CLI changes with #23 before #60/#68; consume its successful evidence or explicit no-go, never duplicate the demo or relax gates. |
| #47 (failed) | Reuse prefix source/evidence from its branch as reviewed comparative material; it is not an accepted replacement. #69–72 own new components and assembled qualification, #73 alone owns canonical alias cutover. |
| #49 | Reuse advisory structural/timing diagnostics to identify proximity candidates and compare outcomes; never replace routed placement/timing acceptance. |
| #34–39 | Host authorization, combined FPGA/camera resource broker and interactive human validation are existing infrastructure. No Nix-side parallel lease system. |

Plan 6 sequencing (bottom-up implementation, top-down contract):

| Tasks | Owned implementation boundary |
| --- | --- |
| #51–53 | Pinned compiler/source packaging; location-independent stage scripts; host capacity adapter. Independent after #50. #51 owns any necessary nested flake change and synchronized root lock review. |
| #54–56 | First elaboration → mapping/routing → acceptance/packing derivations and invalidation checks. #56 registers accepted bitstream exports. |
| #57–59 | Typed target modules/registry (including reserved placement intent), then peripheral/parity and video/raster/simulation recipe equivalence. Preserve canonical IDs and alias collision rules. |
| #60–61 | CLI/attempt integration and maintained raster migration; use the merged #48 source and recipe. |
| #62–63 | Private immutable Vivado identity and explicit execution boundary. |
| #64–68 | Hardware/placement contracts → generation/independent synthesis → linking → strict additive gating, using existing research and backend placement capability tests. |
| #69–72 | Platform/user I/O, UART, video/mouse modules in parallel after linking; compose, validate reuse, run full qualification of the new kitchen sink. |
| #73–74 | After #72 passes physical qualification, alias `fpgatool/kitchen-sink-demo` and existing command spellings to the one composed definition; preserve monolithic comparative source/evidence. Final coverage and retirement only after raster, Vivado and strict strategy integration. |

Until #73 completes, the existing kitchen-sink target stays the supported
default. #72 may expose a distinct candidate but must not borrow the old
bitstream's physical attestation. #23 and the unfinished registration tasks
remain separate board work; recheck their actual completion and file scopes
before touching overlapping legacy registry/qualification code. Do not
silently resolve overlapping definitions by priority or duplicate aliases.

## Architecture smoke tests

From a clean checkout in the supported Linux environment with the reviewed
flake inputs available (use the existing host capacity admission for any
required downloads or realizations):

```sh
nix flake metadata --no-write-lock-file .
nix eval --json .#fpgaMachines.additiveFixture.ABC.order
nix eval --raw .#checks.x86_64-linux.architecture.drvPath
nix eval --json .#packages.x86_64-linux --apply 'builtins.mapAttrs (_: p: p.drvPath)'
nix eval --json path:./tools/fpgatool/toolchain#packages.x86_64-linux --apply 'builtins.mapAttrs (_: p: p.drvPath)'
```

The order is `["a","b","c"]`; package maps must match exactly. Also compare
both shell derivation paths and the `aarch64-linux` package maps when reviewing
pin changes. `nix flake check --no-build --all-systems` evaluates the exported
checks without running a compiler or physical test. Custom FPGA attributes
are intentionally nonstandard flake outputs; Nix may warn about them.
Use Git-backed `.` from a checkout (new sources must be staged); avoid
`path:` on a dirty checkout containing large ignored build/cache trees.

### #50 validation record (2026-12-06)

The pinned Linux Podman image (Nix 2.35.2, x86_64-linux) evaluated the root
ABC plan, architecture-check derivation and all six toolchain package
attributes offline. The existing shared Linux store lacked the exact locked
flake source inputs; the evaluation instead imported the four already
available, hash-matching source NARs from the host into a bounded temporary
RAM-backed store with networking disabled. No toolchain closure was rebuilt
or provisioned. Root and nested package derivation paths were identical.
The host Nix 2.28.4 additionally compared both package and shell maps for
both Linux architectures, and passed `nix flake check --offline
--no-write-lock-file --no-build --all-systems`. Forcing the architecture
check's derivation evaluated the existing composition regression assertions,
including negative contract cases. No check derivation was realized, no FPGA
implementation or physical qualification was attempted, and neither nested
flake was modified. Unknown-output warnings for the two custom FPGA
attributes are expected.

### #50 placement architecture review (2026-12-07)

Added the requested physical proximity design from the December 6 discussion.
This is a planned contract and capability qualification path, not a claim of
new supported constraints. No flake exports, compiler pins or RTL are changed
by this revision.

Review validation: offline all-systems flake check (evaluation only), ABC
machine plan evaluation, and root/nested package and development shell
derivation identity comparisons for both Linux architectures all passed.
Placement enforcement itself remains subject to the backend qualification
requirements above.
