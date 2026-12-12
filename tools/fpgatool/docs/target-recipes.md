# FPGA target recipe schema v1

A target recipe describes checked-in **intent**, not an execution result or a
qualification attestation. The sole maintained definitions are typed Nix modules,
projected into schema-v1 data and admitted by the shared Python validator.
See [Nix target modules](nix-target-modules.md).

## Registration

Create a regular Nix module under `nix/targets/<owner>/`. Related Blink variants are grouped in `nix/targets/examples/blink/`, with `default.nix` defining the OpenXC7 target and `blink-vivado.nix` overriding its implementation. Both share the same design and qualification contract. The original project directories retain historical evidence, not live registrations.

Add its module group to `nix/targets/default.nix`. The registry is explicit,
not recursively discovered. A canonical ID is `<owner>/<target>` and must match
its module path. Owners may be nested namespaces, such as `tests/regression-suite`
for the Pypeline parity targets. IDs and aliases are globally unique. Unknown fields,
unsupported versions and malformed registrations fail closed. Neither historical
TOML nor generated JSON target files are required or maintained.

The `recipes.discover_recipes()` API returns an immutable, deterministically
ordered `Registry` with `recipes`, `names` and `resolve(id_or_alias)`. The
optional workspace argument supports isolated test fixtures. The CLI resolves
`--target` through this registry. An explicit `--backend` on a supported
direct source can also select its reviewed recipe.

The registered peripheral targets are `examples/blink`, `fpgatool/led-chaser`, `fpgatool/uart-echo`, `fpgatool/mouse-demo`, `fpgatool/kitchen-sink-demo`, and `fpgatool/fault-reporter-demo`. Other registered targets include `examples/vga-1080p-bars`, `fpgatool/uart-text-capture`, and `raster-engine/runtime`. The established command
`./fpga build --target raster-engine` remains a compatibility alias for the last
one. Named build dispatch now selects the adapter from the resolved recipe. All OpenXC7 board targets use the same split implementation with final-route acceptance. The raster recipe selects its existing mapping and pack gates declaratively; simulation
recipes cannot be built as board images. See [attempt manifests](build-attempts.md)
for the command and evidence contract. Qualification is established by evidence for an exact artifact, not a target maturity label.

## Schema

Every recipe declares:

| Field | Values or meaning |
| --- | --- |
| `schema` | Integer `1`. |
| `id` | Canonical project-qualified ID. |
| `aliases` | Optional array of unique unqualified compatibility names. |
| `kind` | `board` or `simulation`. |
| `board` | Existing board profile ID (currently `basys3`). Simulation uses its interface/timing context, not a physical test claim. |
| `backend` | A supported typed backend/profile ID, compatible with `kind` and board. |
| `[design]` | Direct source or preparation script, plus source inputs. |
| `[qualification]` | Required software/HDL check IDs and optional fixture/reference paths. |

Board recipes additionally require `[implementation]`, `[acceptance]`, and at
least one `[[physical.tests]]`. Simulation recipes cannot declare those tables.

### Design and preparation

`design.inputs` is a nonempty array of repository-relative source file/directory
paths. Paths must exist, remain inside the repository after symlink resolution,
and must not refer to generated/private build, Git, virtual environment,
Python bytecode, workspace cache, output, local agent state or dependency
directories. Both lexical and symlink-resolved components
are checked. Absolute paths, empty components, `.`/`..`, backslashes
and drive prefixes are invalid. Directory inputs describe a source scope; a
future manifest producer must resolve and hash the actual dependency closure,
excluding generated state and rejecting escaping descendants. Merely naming a
directory is not a source hash or a clean-checkout proof. The recipe must declare
exactly one of:

- `design.entry`: existing `.py` source covered by `design.inputs`.
- `[design.prepare]`: `script` and `generated_entry`. The script must be an
  existing, non-symlink `.py` source inside the owning project and covered by
  `design.inputs`. The generated entry is a relative `.py` path pattern rooted
  in build storage. The named build dispatcher inserts its unique attempt name
  between this path's parent and filename; no interpolation or shell expression
  is supported.

Preparation scripts are ordinary trusted host Python programs, **not sandboxed**.
There is no recipe field that confers trust. Discovery, validation, listing and
bulk enumeration must never execute them. `preparation_command(registry,
selected, trusted=..., attempt=...)` returns argv only for an explicitly selected
recipe and affirmative caller trust. It does not execute anything. The current
named dispatcher grants trust only to the already reviewed canonical raster
recipe and exact existing preparation script/output contract. An alias resolves
to that same recipe; another target cannot acquire trust by declaring the same
backend. Future runners must establish their own explicit trust policy before
executing preparation. Recipe validation is not a sandbox or an authorization
mechanism for untrusted checkouts.

### Implementation profiles and gates

The v1 vocabulary reflects the current code, not hypothetical backend switches:

| Backend | Kind | Implementation options |
| --- | --- | --- |
| `fpgatool-openxc7` | board | `synthesis` (`auto-pipelined` or `explicit-registers`) and `bitstream` stem. Optional `[implementation.route] seed` (default 1); `implementation.timing_model` (`pinned-default` by default or `rfv2-corrected`); optional `fixed_elaboration` and ordered `transforms` with typed pass options. |
| `fpgatool-vivado` | board | Basys 3 indicator profile, `synthesis` and `bitstream` stem. Blink uses its original explicit-register flow. The parity recipes run the pinned compiler with Vivado. |
| `fpgatool-hdl` | simulation | Compiled HDL simulation; no board implementation table. |
| `fpgatool-python` | simulation | Native Python simulation; no board implementation table. |

Both indicator adapters support the fixture-specific `implementation.verify`
values `parity-registers` and `parity-auto`. These run the common 100 MHz GHDL
contract on the exact final RTL before packing. The recipe must use direct Basys
3 source and the corresponding synthesis mode. See [Pypeline backend parity](pypeline-backend-parity.md).

The maintained raster runtime selects the shared OpenXC7 backend with
`fixed_elaboration = true`, seed 4, corrected RFV2 timing, and the ordered
`pad-bram-data-lanes`, `normalize-xc7`, `buffer-bram-inputs` transforms.
The padding pass takes explicit `names`, optional `marked_names`, and an
exact `count` in `[implementation.padding]`; `buffer_parity = true` includes
packed parity data lanes. The transforms are independent of target identity.
See [OpenXC7 profiles](openxc7-profiles.md) for pass semantics and acceptance.
No arbitrary shell fragments or executable plugin paths are accepted in the projected recipe.
Do not apply the corrected timing model globally or substitute it for Asgard's backend.

`[acceptance]` requires `max_hold_violations = 0`, `require_device_id = true`,
and an `[acceptance.clocks]` mapping from stable logical roles to positive
finite MHz values. Empty clocks require explicit `clock_free = true` and
explicit-registers synthesis; the mapped netlist must contain only recognized
stateless primitives. Such builds report setup/hold not applicable, not a
zero-violation timing pass. Optional `checks` are typed structural gate IDs. The raster
recipe requires its existing `clk_148p5 = 148.5`, `clk_74p25 = 74.25`, `jtag_drck = 12.0`,
`jtag_update = 12.0`, and `memory-pins` checks. The split implementation
passes these four requirements into the independent pre-pack timing gate.
JTAG roles match the stable `.drck` and `.update` report suffixes, each
uniquely and with a common bridge prefix, rather than generated hierarchy
names or frequency alone. Missing, ambiguous or incorrect constraints fail;
all additional reported clocks must also meet setup, with zero hold failures.
Historical direct experiment builds without a named recipe retain their
original two-clock contract. BRAM buffering requires both `bram-transform-projection`
and `bram-transform-retention`; neither may be declared without buffering. The
shared backend resolves `board` through the Basys 3 input clock and transparent
clock buffers, `pixel` through the generated frequency-named pixel clock, and
other roles through named mapped nets and transparent buffers. The reviewed raster `memory-pins` gate is scoped to the canonical runtime target. Named OpenXC7 builds require a completed final-route transcript,
matching structured clock/critical-path evidence, modeled hold analysis and
resource checks before packing. A route report is not a physical test.

`[qualification]` requires a `checks` array of stable software/HDL adapter IDs
(which may be empty) and permits `fixtures` and `references` arrays of existing
repository-relative files. These IDs are declarative references to the qualification runner, not shell commands. The runner must reject unimplemented
checks, not count them as successful. Fixtures are separate from build inputs;
references are historical evidence pointers, never a declaration that the new
build passed. No ignored artifact or old bitstream is required for discovery.

### Physical requirements

Each board recipe must describe one or more required `[[physical.tests]]` with a
unique local `id`, `kind`, `instructions`, `expected`, and explicit boolean
`destructive`. Kinds are:

- `automated`: a required `assertion` ID identifies a board-observable assertion
  adapter (for example, a UART byte-for-byte echo). It is not a command string.
- `manual`: human interaction or observation on the physical board.
- `vga`: required human inspection of the actual physical monitor, even when
  a matching HDL frame exists. APPLEPIE photographs may supplement, not replace,
  human visual confirmation.

The schema exposes `PhysicalTest.required_evidence`: `physical-automated` or
`physical-human`. Neither accepts simulation evidence. The qualification
runner must record the physical observation separately against the exact
programmed bitstream and test ID; it cannot satisfy these requirements by running
software/HDL checks or merely following a historical reference.

A destructive test requires one or more `[[physical.tests.operations]]` tables;
a nondestructive test may not declare any. Each operation has `kind`
(`flash-write` or `flash-erase`), `start` (byte address), `length` (byte count),
and `effect` (plain-language description). The half-open address range must fit
inside the board's user flash region; explicit erase permissions must cover whole
erase blocks. The runner must treat any implicit erase by a programmer as
an erase operation too, and require a corresponding authorized scope.

These declarations are **maximum requested scopes, never permission to act**.
Physical access requires the shared board lock and explicit authorization;
destructive operations require separate approval of actual addresses, erase
extent, content, effects and restoration. No discovery, build or software
qualification action may program hardware or write flash. The raster recipe
marks live asset replacement as destructive and cold boot from already-present
assets as nondestructive. See [named target qualification](qualification.md) for the supported software and bounded volatile physical commands. Destructive tests remain separately authorized supervised operations.

## Fast host validation

From `tools/fpgatool/`, run:

```sh
python3 -m unittest discover -s tests -p 'test_recipes.py' -v
python3 -m unittest discover -s tests -p 'test_raster_build_target.py' -v
```

These tests exercise schema and orchestration using temporary paths and mocks.
They do not require a compiler, container startup, FPGA, camera, or flash access.
The normal pinned test runner also mounts the repository for project-owned
recipe validation while retaining its usual FPGA toolchain mount.

Named OpenXC7 acceptance also reconciles mapped sequential clock inputs with the
reported domains and charges distributed RAM/SRLs against both total LUT and
SLICEM LUT capacity. See [profile scope and exceptions](openxc7-profiles.md).

The five flash transport recipes use typed Nix modules under `nix/targets/examples/flash-memory/<variant>/` with IDs `examples/flash-<variant>`; see [Typed target modules](nix-target-modules.md). Their evaluated projections are validated without executing design or preparation code.

### Generated Python source inputs

For Blink, the five flash demos, and the four VGA demos, `design.entry` in each `default.nix` is authored intent. Its `_inputs.nix` is generated and checked into Git; both Blink backends share the same list. Regenerate after changing static local Python imports, from the repository root:

```sh
python3 -B tools/fpgatool/generate_inputs.py nix/targets/examples/blink/default.nix --external pypeline --external fractions
```

Named `./fpga build --target ...` builds (both engines), backend-selected source builds, and `./fpga build .#packages.x86_64-linux...` or `.#checks.x86_64-linux...` automatically refresh registered generated input lists before evaluating the registry or Nix build graph. Named and backend-selected `./fpga build-prod` builds verify freshness instead and refuse missing or stale generated inputs without modifying the checkout. All direct-source builds resolve the target registry; unregistered sources require an [explicit Nix development recipe](nix-development-recipes.md). Direct `nix build` consumes the checked-in inputs without regenerating them. Review and commit generated changes; add newly imported source files to Git before a Nix build, since untracked files are excluded from the Git flake snapshot. The build commands never stage files automatically.

For a flash demo, substitute `nix/targets/examples/flash-memory/spi-read/default.nix` (or another variant) and append `--external os --external re --external pathlib` to the command above.

For a VGA demo, substitute `nix/targets/examples/vga/1080p/default.nix` (or another mode) and append `--external vga --external dataclasses --external math` to the Blink command above. Each mode has a standalone recipe; the `vga` Python package is supplied by the pinned compiler environment.

Add `--check` to check freshness without modifying files. The `target-modules` check independently checks every registered generated file and evaluated source list. The analyzer does not execute the design, and deliberately rejects unresolved or dynamic imports; non-Python assets need explicit declarations. Other targets retain their existing source declarations.
