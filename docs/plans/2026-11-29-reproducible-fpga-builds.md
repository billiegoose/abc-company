# Reproducible FPGA build targets

2026-11-29 — proposal, not yet implemented or requalified.

## Goal

Every maintained FPGA demo or firmware configuration has a stable name and a complete, checked-in build recipe. From a clean checkout, build that target without consulting a conversation, choosing a seed by hand, editing generated files, or recovering an ignored build directory. Rebuild the same targets after a compiler/backend upgrade and detect regressions in implementation, timing, or behavior. Bit-for-bit output identity is desirable evidence but is not the contract. A successful build must meet the target's declared qualification requirements; hardware observation is a separate level of evidence.

## Findings from the recent build history

Sources: November 25 raster RY04/font conversation; November 26–28 geometry/Amber Components qualification conversations and November 28 filesystem handoff; current experimental README, local route reports, font renderer guide, migration evidence, and Asgard implementation scripts. Historical results describe particular source snapshots, not necessarily today's working tree. The latter has substantial unrelated changes. No new build or physical test was performed in this planning pass.

| Target / checkpoint | Implementation recipe recovered | Evidence / caveat |
| --- | --- | --- |
| Amber original scene radii | Explicit registers, corrected RFV2 timing model, original radii rather than fixed-radius substitution | Stage 1 historical HDL and board pass; recover exact source and seed before admission |
| Amber boot curves | `build --scene-radii --boot-curves --seed 1` | `amber_curve_boot_v3_seed1`: 170.010/90.876 MHz, zero reported hold violations; seed 2 had failed hold |
| Amber flash curves | `build --scene-radii --flash-curves`, corrected RFV2 model | Stage 3 board and HDL pass; recover exact seed from records rather than assume default |
| Amber boot descriptors | `build --scene-radii --boot-descriptors` | Stage 4 board and HDL pass; recover exact seed/source |
| Amber flash descriptors | `build --scene-radii --flash-descriptors --seed 1` | 174.73/89.69 MHz, zero hold, HDL and board pass |
| Amber flash codepoints | `build --scene-radii --flash-codepoints --seed 2` | 176.83/79.80 MHz, zero hold, HDL and board pass; seed 1 failed pixel setup |
| Amber flash palette | `build --scene-radii --flash-palette --seed 2` | 180.897/93.484 MHz, zero hold, HDL and board pass; seed 1 failed pixel setup |
| Amber flash entrants (split banks) | `build --scene-radii --flash-entrants`, seed 4, timing-driven ripup | `amber_flash_entrants_split_v1_seed4_ripup/route.sh` contains `--tmg-ripup`; 182.749/75.552 MHz, zero hold; historical board and HDL pass. Current experimental builder lacks a ripup switch. |
| Amber combined cold-load | `build --scene-radii --flash-all --buffer-bram-inputs --seed 2` | 150.8068/90.4404 MHz, zero hold; 102 identity LUTs retained, HDL and visual board pass. Unbuffered seeds failed hold. |
| Rounded production cold-only | `firmware --cold-only --buffer-bram-inputs --seed 4` | 184.2978/93.6067 MHz and both 12 MHz JTAG clocks pass; zero hold, 102 identity LUTs retained, HDL and visual board pass. Hot reload remains unqualified. |
| RY04 raster scene | Corrected timing database, seed 4, timing-driven ripup, placement timing weight 30 | November 25 conversation reports 150.40 MHz against 148.50 MHz. `fpga/reseed.py` expresses options but requires existing mapped artifacts. Recover exact source/fixture identity before promotion. |
| Font-v2 UART variants | Corrected RFV2 timing database; explicit-register direct-final flow for relevant variants; seed 2 for live font and seed 4 for live-origin-cut | `tools/fpgatool/docs/font-v2-renderer.md`; each variant must have a separate target and qualification record, not one global font seed |
| Asgard RED2 Basys 3 default | Dedicated enhanced compiler/backend; placement and routing seed 1; two-step placement/routing; router2 bounding box expansion 12; congestion multiplier 1.2; `-o hold-fix=8`; response-byte relocation enabled, response snapshot and burst clock disabled | `projects/asgard/scripts/boards/red2_basys3/implement.sh` and `projects/asgard/docs/handoffs/red2-basys3-default-recipe-results.json`; historical preparation was verified, not a new default full build. Preserve the Asgard-specific backend. |
| Asgard RED2 standalone | Explicit seed and router2 parameters, design/configuration arguments from prepare.py | `projects/asgard/scripts/boards/red2_standalone/prepare.py` and README; enumerate supported configurations separately |

All Amber checkpoints above use the experiment's explicit-register flow, corrected chipdb, generated clocks, mapping/padding stages, and applicable audits; some older checkpoints may have different mapping implementations. Do not infer identical elaboration or netlists just from matching option names. The recovered table is an inventory, not a machine-executable registry or a new qualification claim. For further recovery, inspect each retained staging tree, script, source digest, route manifest, and report. Missing original source must be labeled unavailable, not reconstructed by guessing.

Concrete failure modes: seed 1 failed setup on codepoint/palette variants; seed 2 failed hold for curve boot; ordinary seeds 2/4 failed hold for combined loading; one repair variant reported three hold paths even though setup passed (summary scripts count repeated diagnostic strings, not necessarily unique violations). In contrast, production cold-only seed 4 with audited buffering meets all clocks. Timing-allow-fail is a diagnostic reporting option, never an acceptance waiver.

## Existing infrastructure and gaps

- `tools/fpgatool/toolchain.lock.toml`, `toolchain/flake.lock`, board TOML, pins XDC, compiler patches and container digest already describe much of the dependency and board identity. Reuse them; don't duplicate lock files for every target.
- `tools/fpgatool/fpgatool.py:279` is the generic build entry point. It exposes `--comb`, not a general implementation profile or seed. `validate_final_timing` checks the last textual frequency result per clock but can accept a log with no recognized clocks and does not check hold/min timing.
- `tools/fpgatool/toolchain/build-pipelinec.sh` runs the pinned compiler and compatibility hooks, with an explicit QSPI pullup FASM workaround. It does not expose a reusable mapped-netlist implementation boundary.
- `projects/raster-engine/fpga/tool.py` creates staged designs, selects the corrected timing model, and rewrites the compiler invocation to report detailed timing and bypass the preliminary sweep. `fpga/reseed.py` parses generated `top.sh`, changes seed/ripup/timing weight, and can overwrite prior artifact paths; it checks some hashes but requires an existing build. Retain its useful separation of mapping and routing, not its implicit input directory or generated-shell editing.
- `projects/raster-engine/experiments/amber-components/build.py` already exposes most design switches and seed; its `map.sh`, `route.sh`, `pack.sh`, and `prepare_mapping.py` implement useful explicit boundaries. It selects a corrected database and reuses it if two files exist, which is insufficient cache validation across dependency changes. Ripup was added to a copied route script in the ignored build tree. Mapping may include lane padding and audited identity LUT insertion. Its pack gate checks required clocks, all setup constraints, hold diagnostics, memory/pin/resource audits, buffered netlist projection/retention, and actual device IDCODE.
- `tools/fpgatool/scripts/build_font_v2_timing_db.py` builds the isolated corrected model from pinned inputs and runs a timing audit. It is not appropriate as an unqualified global replacement, especially for DSP-bearing designs. `tools/fpgatool/scripts/pad_bram_data_lanes.py` and `buffer_bram_inputs.py` should be named implementation steps when used.
- Asgard is deliberately on its own compiler/backend snapshot. `projects/asgard/scripts/boards/red2_basys3/implement.sh` and standalone prepare scripts encode special implementation and constraints. Existing Asgard handoff JSON demonstrates useful provenance but includes absolute paths and historical build directories that are not portable inputs.
- `docs/migrations/fpgatool-basys3-hardware-validation.md` enumerates 25 programs, with 11 functionally validated and three simulation-only harnesses; use this as a candidate registry inventory, not evidence that today's versions all build. Build-only versus loaded versus behavior verified must remain distinct.

## Proposed architecture

Use a **named target registry**, typed implementation profiles, a shared build/qualification runner, and immutable per-attempt results. Project-owned target files describe design generation; fpgatool owns discovery, execution, backend option translation, provenance, and common gates. Prefer a small versioned TOML schema parsed with the standard library. Do not introduce a second build DSL or require a new package manager.

Suggested locations:

- `tools/fpgatool/targets.toml`: built-in hardware demos and probes.
- `projects/raster-engine/fpga-targets.toml`: maintained raster board targets, plus explicitly selected engineering checkpoints.
- `projects/asgard/fpga-targets.toml`: Asgard targets.
- `tools/fpgatool/implementation-profiles.toml`: shared supported implementation configurations (or equivalent typed definitions if simpler).
- `tools/fpgatool/recipes.py`: parsing, strict schema validation, project registry discovery, canonical resolution, and manifest writing.
- `tools/fpgatool/implementation.py` (and backend-specific adapters): orchestration of mapping/placement/route/pack and common timing checks.

These are proposed locations, not existing files. Use the repository's existing `./fpga` entry point. Avoid a global target registry that must be edited every time a project adds a demo; discover only explicit supported project registries. Stable IDs are project-qualified and independent of generated filenames.

### User-facing commands (proposed)

```sh
./fpga targets
./fpga targets --project raster-engine
./fpga describe raster-engine/rounded-cold
./fpga build --target raster-engine/rounded-cold
./fpga build --target fpgatool/vga-1080p-bars
./fpga qualify --target raster-engine/rounded-cold
./fpga qualify --all
./fpga qualify --all --project fpgatool
./fpga explore --target raster-engine/rounded-cold --seeds 1,2,3,4,5
```

`build --target` resolves and runs exactly the checked-in recipe, including its seed. `qualify` adds the declared automated behavioral checks. `qualify --all` runs maintained targets, continues to collect independent failures, returns nonzero if any required gate fails, and never programs hardware. Simulation-only fixtures and historical experiments are separately classified. Keep existing direct-source `build`, `sim`, `load`, `program`, and `run` commands for development and explicit hardware actions. No implicit USB, flash writes, or physical-board tests in a qualification suite. Target selection must not accidentally bypass or override board safety constraints.

### Illustrative resolved recipe (TOML)

The following is a schema sketch, not a ready-to-run target. It deliberately omits no known implementation choice for this example; the implementation must establish actual adapters, dependencies, checks, and clock matching before promotion.

```toml
schema = 1
id = "raster-engine/rounded-cold"
class = "maintained"
board = "basys3"
backend = "fpgatool-openxc7"

[design]
adapter = "raster-rounded"
variant = "cold-only"
scene = "projects/raster-engine/scenes/amber-components.json"
font = "projects/raster-engine/fonts/Anana-Regular-v2.bin"

[implementation]
synthesis = "explicit-registers"
compiler_flow = "direct-final"
timing_model = "rfv2-corrected"
mapping = "data-only-bram"
transforms = ["buffer-bram-inputs"]

[implementation.route]
seed = 4
timing_ripup = false
# Optional typed fields: placer, router, timing_weight, router2_bb_expand_max,
# router2_cong_mult, hold_fix; omitted fields resolve explicitly to backend
# defaults or the selected pinned profile. Do not pass them to unsupported backends.

[acceptance]
max_hold_violations = 0
require_device_id = true
checks = ["memory-pins", "bram-transform-projection", "bram-transform-retention"]

[acceptance.clocks]
clk_148p5 = 148.5
clk_74p25 = 74.25
# Add two required 12 MHz JTAG clock matchers through adapter-defined stable
# logical roles. Do not hardcode fragile generated hierarchical instance names.

[qualification]
checks = ["raster-rounded-hdl-frame", "raster-entrant-native"]
```

The scene is an HDL and physical-test fixture for cold-only production, not baked into its runtime scene data. A real schema should distinguish build assets from validation fixtures and external flash prerequisites. The named file, type, content hash, font layout signature, and initial flash state belong to qualification. Actual production build uses the font asset and runtime scene reader. Clock roles must resolve unambiguously to report names; missing or duplicate role matches fail. All additional reported constrained clocks must pass too. Resolve every inherited/defaulted option into the manifest, including the backend's default choice where the tool does not accept an explicit setting. Unknown fields, transforms, profiles, adapters, incompatible board/backend combinations, and unsupported flags fail rather than being silently ignored.

### Implementation pipeline

1. Resolve recipe and backend, validate paths/inputs and dependencies, select board and device, expand defaults, and create a unique attempt directory. Never edit the source registry or old artifacts as a side effect.
2. Stage design and assets deterministically using project adapter. Use repository-relative paths in recipe, fixed container paths, and canonical staged filenames. Hash the source tree or declared complete dependency closure, including imports, generated assets, board constraints, scripts and actual patched compiler inputs. Record dirty/untracked input identity; release baseline promotion requires reconstructible checked-in inputs. Development builds may be dirty but cannot masquerade as clean baseline results.
3. Elaborate/synthesize with the selected compiler and flow. Retain generated clock constraints and original mapped netlist. Apply ordered, typed, audited netlist transformations where configured. Each produces an input/output digest and transformation report. Preserve the untransformed original. Do not bypass functional-equivalence or pin audits for hold repair.
4. Implement placement/routing using the explicit recipe. Build a structured argv list in the backend adapter; avoid search/replace of generated shell commands or arbitrary shell fragments in TOML. Make optional backend flags independently testable. Where PipelineC needs an internal route callback, use a narrow checked integration with its pinned version. Preserve board hooks and compiler patch behavior. Asgard may use a distinct adapter and two-phase route without changing its historical backend.
5. Qualify the final route before publishing a bitstream: expected clock roles and constraints present, all setup constraints met, zero hold/min violations, complete timing analysis for the selected backend/profile, no routing errors, required pin/memory/clocking/CDC/transform checks and resource limits. Fail closed for missing or malformed reports or unsupported timing coverage; explicitly classify clock-free combinational designs rather than allowing empty timing logs. Prefer structured final reports to regexes, with tested version-specific hold parsing where necessary. Distinguish no hold diagnostics from a backend that did not analyze hold. Keep the RFV2 timing model's scope limitations visible; modeled closure is not vendor signoff.
6. Pack only from the qualified routed artifact with required board-specific FASM compatibility checks. Check part/header and IDCODE. Publish verified output atomically; retain previous successful artifacts and separate failed attempts. An attempt cannot inherit an older success when a new build fails.
7. Run behavioral qualification separately, using declared project test adapters, inputs, expected outcomes, and timeouts. Compiled HDL compares reference frames where available; it does not certify the final physical implementation. Store automated build, HDL, and human/board observations separately.

### Recipe vs result vs baseline

**Recipe** is checked-in intent and changes when the design or implementation strategy changes. **Result** is generated evidence about a single execution. **Baseline** is a compact, versioned record of an explicitly promoted result, associated with its recipe and reconstructible source/toolchain snapshot. Neither a bitstream nor a prior result is a required input to a clean recipe build.

Each attempt writes a machine-readable `build-manifest.json` (even on failure) containing:

- schema, target ID, resolved recipe and recipe hash; repository revision, dirty state and staged input hashes; project adapter and implementation script identity;
- actual compiler revision, patch hashes, lock/flake digests, container digest and platform, Nix/tool identities, timing database generation fingerprint and audit, constraints and device identity;
- exact commands/argv, effective environment allowlist, selected options and ordered steps; original/transformed/routed netlist and FASM hashes, packed artifact hash and relative paths;
- final clock constraints and achieved rates, setup/hold status and evidence, timing coverage, resource use and audit results; status of each phase, failure reason if applicable;
- native/HDL test identities and results, fixture hashes and expected results; separate optional physical attestation linked to the exact programmed bitstream hash, board/device, observations and date. No secrets, usernames, absolute host paths, or serial numbers required to rebuild.

Use per-attempt directories, e.g. `tools/fpgatool/build/targets/<project>/<target>/<attempt>/`. A `latest-success` pointer is convenient but never counts as evidence of a failed newer attempt. Cache entries must be keyed by complete relevant inputs (especially chipdb generator, patch, device and backend pins); verify cached content and audit before reuse. Do not depend on local ignored outputs to build a named target. A compact checked-in baseline file links historical evidence and metrics to a recipe/source snapshot. Avoid requiring identical hashes or identical Fmax on rebuild, but report differences for investigation. Qualification thresholds, not old measured Fmax, decide pass/fail.

### Exploration and promotion

`explore` may reuse the same freshly mapped netlist when only route settings change, enumerate explicit bounded seeds/options, and produce an attempt matrix with setup/hold outcomes. It may propose a passing recipe change; it must never silently select a different seed, lower clocks, change timing model, enable buffering, or rewrite a registered target. No hidden fallback in normal builds. To adopt a new recipe, explicitly update its checked-in definition and regenerate qualification evidence. Historical recipes live in Git; do not maintain every failed or obsolete experiment as an evergreen CI target. Where an old checkpoint needs long-term replay, keep its source reachable (commit/tag) and recipe checked in at that snapshot; avoid pinning maintained targets to old code so they exercise current dependencies and sources.

### Dependency upgrade workflow

Build the maintained matrix against the current pinned stack. Update the appropriate lock/patches in a branch, invalidate relevant caches, then rebuild and qualify the same recipes against the candidate stack. Produce an aggregate summary with target, seed, stage, old/new setup and hold results, Fmax, resource use, automated behavior and failure reason. Do not accept a regression simply because a different seed passes. Explore separately, review changes, and promote intentionally. Asgard must still exercise its own backend until separately migrated. Run fast schema/command/gate tests on ordinary CI and the expensive clean FPGA matrix on demand or nightly once runner capacity is established.

## Implementation sequence

1. **Inventory and contract:** enumerate supported demos, simulation-only harnesses and experiments; recover historical parameters, exact source/fixture provenance and scope of physical evidence. Add registry schema and strict validation; first targets should be blink, 1080p VGA bars, and one documented complex raster checkpoint. Use clean, constructible targets; classify the rest as candidate/unverified rather than making them mandatory prematurely.
2. **Shared runner and provenance:** implement listing, describing, building by target, output isolation, resolved manifest, cache identity and final timing gates. Preserve legacy CLI behavior. Unit-test schema validation, command propagation and gate failures before expensive builds.
3. **Route controls:** expose seed, ripup, timing weight, timing-model selection and supported transforms through shared typed options. Move explicit implementation stages out of project-specific script copies incrementally. First prove equivalent behavior for a simple default demo and an existing corrected-database raster build. Preserve auto-pipelined compiler path and compatibility FASM hooks.
4. **Raster qualification:** port the Amber palette (seed 2), split entrants (seed 4 + ripup), and production cold-only (seed 4 + buffering) recipes; independently build from scratch, with no preexisting mapped artifacts, and run the declared HDL gates. Include combined cold-load seed 2 + buffering if its design remains maintained. Record actual outcomes; do not assume historical passes will reproduce at the current source revision. Add negative fixtures for failed setup, failed hold and missing clocks, wrong timing model, missing transformation audit, and stale cache. Keep physical requalification manual/explicit.
5. **Demo matrix and other projects:** migrate built-in demos and font variants from historical documentation, distinguish corrected timing profile scope, integrate Asgard via separate backend adapter, and provide matrix reporting and explicit promotion workflow. Add automated source/fixture closure and clean-clone replay tests.

## Definition of done

- A fresh checkout with no ignored build artifacts can list, describe and build every maintained target by stable name without any unstated implementation choices.
- The target's resolved recipe, inputs, implementation steps and timing criteria are visible before starting and recorded after every attempt, including failures.
- Seed and strategy changes appear as ordinary reviewable repository diffs. Changing output location cannot silently change the recipe; changing implementation parameters creates separate evidence.
- Setup pass plus hold failure is rejected; absent/incorrect clock constraints, missing/unsupported timing analysis, and failed device/structural audits are rejected. No stale successful artifact is reported as the new result.
- A dependency-upgrade qualification run builds the entire maintained matrix using unchanged recipes, records all failures and exits nonzero. Automated qualification does not touch hardware or mutate flash.
- No previous agent conversation, manually modified generated script, or historical mapped netlist is necessary for a maintained clean build. Historical evidence is labeled with its actual scope; missing inputs are recovered or explicitly marked unavailable.
