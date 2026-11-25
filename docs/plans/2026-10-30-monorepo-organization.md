# Organizing the FPGA projects in one repository

Date: 2026-10-30

Status: Architecture reference. Its cross-project migration sequence is superseded
by [the incremental, validation-gated rollout](2026-10-31-incremental-migration.md).
The architectural boundaries and toolchain precautions remain relevant.

## Recommendation

Use `abc-company` as the monorepo for our projects, shared hardware, font assets,
build tooling, and upstream integration work. Keep recognizable project names
and their own entry points, but make dependencies ordinary in-repository source
dependencies. A font change, compiler fix, shared hardware change, and consuming
project update should be reviewable in one commit.

Treat fpgatool as our opinionated FPGA development tool. Its job is to build,
simulate, inspect, and program this workspace's targets using our supported
boards and pinned toolchains. Keep useful reusable code inside it, but stop
organizing the repository around the promise of an agnostic public tool. We can
extract a standalone product later if an actual outside consumer needs one.

Separate three questions that have become entangled:

1. **What are we building?** Asgard, Raster Engine, and FPGA demos.
2. **What do they share?** Hardware blocks, board support, font formats/assets,
   simulation infrastructure, and host programming protocols.
3. **How do we build them?** fpgatool, explicit toolchain profiles, and maintained
   upstream modifications.

Vendoring and Git-managed upstream source directories are both reasonable here.
Recommend managed vendoring for PipelineC once the initial import is stable;
retain Nix-managed native toolchain builds, with a path to vendoring nextpnr if
we are actively developing it. Source storage and reproducible installation are
separate concerns: a vendored compiler still needs a pinned build environment.

## What exists today

This inventory comes from the local sibling working trees, including current
uncommitted work. It is a migration baseline, not a claim about upstream HEAD.

| Component | Current role and coupling | Consequence |
| --- | --- | --- |
| `fpgatool` | Host CLI, Podman/Nix environment, programming, simulation, boards, demos, shared hardware, and patches all live together. Shared modules are imported as `hardware.*` and `fpgatool_board.*` from `examples/`. | Other projects depend on what appears to be example code and on fpgatool's checkout layout. |
| `anana-regular` | Aseprite artwork, font compilation, kerning, web/TTF/BRAM/RFV2 exports, and reference tools. | It is both a creative project and a shared asset/compiler dependency. It already generates RFV2 without an FPGA runtime. |
| `raster-engine` | Bun browser editor/server, Python reference rasterizer, scene assets, and FPGA implementations. Font sync scripts read `../anana-regular`; FPGA code imports fpgatool hardware. `fpga/tool.py` stages sources under fpgatool's `build/` and adapts its build wrapper. | Builds depend on sibling layout, a PATH executable resolving to the right checkout, copied sources, and internal tool functions. |
| `asgard` | THOR/RED2 models, compiler/runtime work, synthesizable processor, board targets, historical archives, and thesis transcription. Pins `tools/fpgatool` as a submodule; some deployment code also refers to sibling `../fpgatool`. | There are multiple ways to select tooling, and qualified builds depend on particular compiler/backend artifacts. |
| Upstream modifications | PipelineC/Pypeline patches, OpenXC7/nextpnr patches, compatibility wrappers, Nix overrides, timing database changes, and some inline source rewrites. | A directory of patch files alone does not describe the effective toolchain. |

The current dependency shape is roughly:

```text
Asgard FPGA targets ------> fpgatool submodule/toolchain + enhanced PipelineC
Raster FPGA targets -----> sibling fpgatool CLI, hardware, boards, toolchain
Raster editor/reference -> Anana Regular font exports and generated data
fpgatool font demos ------> Anana Regular font exports and generated fixtures
```

There are important differences to preserve before deduplicating:

- The sibling fpgatool checkout is at `ec25f19`; Asgard's submodule is at
  `ad37747`. The latter includes nextpnr resume-delay-matrix and SDP72
  write-width patches absent from the sibling's patch directory, plus a
  register-reannotation compiler patch.
- fpgatool's board flow pins PipelineC `b5a81c92f22ae613ffb1bfcad30db7410922f2c7`.
  Asgard's enhanced compiler manifest uses base
  `2fe880d19852b8df0df1aae00f469c8be6fe8ce1` with an ordered, hash-verified patch
  series and resulting-file fingerprints. These are different compiler recipes.
- Raster's scene flow uses the isolated font-v2 timing database. The database
  generator explicitly limits its DSP timing assumptions; it must not become
  the global database merely because its files move to a shared directory.
- fpgatool, Raster Engine, and the sibling PipelineC checkout currently have
  local modifications. Some new shared file-bus and font integration work is
  untracked. Importing Git HEAD alone would omit it.
- Asgard retains qualified mapped cores, frozen backend paths, and build
  provenance in ignored build directories. Source history alone does not
  preserve those artifacts or make a moved build qualified.

## Proposed layout and ownership

```text
abc-company/
  README.md
  AGENTS.md
  workspace.toml                  # Root marker and target registry
  fpga                            # Thin launcher into tools/fpgatool

  projects/
    asgard/                       # Models, language tools, RED2 processor,
                                  # board applications, archives, thesis
    raster-engine/                # Editor/server, reference VM, scene compiler,
                                  # FPGA engine, scenes, project-specific tests
    demos/                        # Blink, VGA bars, UART/font, mouse, flash probes

  libs/
    fpga/                         # Reusable synthesizable blocks + their tests
    anana-regular/                    # Artwork, font compiler, format/reference tools,
                                  # font tests and supported export recipes

  boards/
    basys3/                       # Board metadata, pins, adapters, flash bounds

  tools/
    fpgatool/                     # Workspace CLI, build runner, programming,
                                  # generic simulation, host-side tooling

  toolchains/
    profiles/                     # Named compiler/backend/environment recipes
    patches/
      pipelinec/                  # Transitional/frozen patch series
      nextpnr/
      other-upstreams/
    nix/                          # Flake, lock, native package overrides
    compat/                       # Explicit compatibility adapters
    tests/                        # Compiler/backend regression designs
    README.md                     # Bootstrap and upstream update workflow

  third_party/
    pipelinec/                    # Managed vendor/subtree/subrepo; see rollout
    README.md                     # Origins, licenses, update/export instructions

  docs/
    plans/
    architecture/
    toolchains/

  corporate_artwork/              # Existing material stays in place
  out/                            # Ignored outputs, namespaced by target/profile
  .cache/                         # Ignored downloads, compiler exports, build cache
```

These are ownership boundaries, not a requirement to create a package for every
folder. The first import should retain each project's internal layout; extract
shared pieces in later, reviewable commits.

- **Projects own behavior.** Asgard owns RED2 semantics, processor-specific RTL,
  program formats, its board application, and its qualification evidence.
  Raster owns scene formats, raster programs, the editor, and its FPGA engine.
  Keep Asgard's archives and thesis with Asgard rather than flattening them into
  root documentation.
- **`libs/fpga` owns reusable hardware.** Move the shared UART, SPI/QSPI, flash,
  filesystem/file-bus, font loader/renderer, and useful video/input blocks out
  of `examples/hardware`. Keep application composition and diagnostic tops in
  projects/demos. Extraction does not require rewriting a block.
- **`boards` owns physical facts.** Pins, part IDs, board clocks, electrical
  constraints, flash capacity/reserved configuration area, and board adapters
  live together. Application-specific clocks and data allocations belong to
  targets. Family primitives such as Xilinx-7 clocking can live in
  `libs/fpga` under an explicit family namespace.
- **`libs/anana-regular` owns font source and formats.** Production compilation,
  serialization, validation, and reference rendering live here. Hardware
  decoding lives in `libs/fpga`; the host CLI does not acquire font knowledge.
- **fpgatool owns host operations.** Programming transports, host filesystem
  access, generic simulation/capture, and filesystem visualization live under
  `tools/fpgatool`. Reusable host functions should have explicit interfaces,
  so projects do not import the CLI entry module to assemble container calls.
- **Toolchains own upstream adaptations.** Patches, source pins, compatibility
  shims, timing database recipes, and regression designs belong together,
  independent of whichever demo first needed them.

Do not combine superficially similar implementations just because they share a
name. In particular, Asgard's existing Verilog board integration need not be
rewritten in Pypeline to use the same board metadata or host programmer.

## Dependency rules

The allowed directions should be easy to explain:

```text
projects/asgard -----------> shared hardware, boards, host services, toolchains
projects/raster-engine ----> shared hardware, font tools/assets, boards,
                            host services, toolchains
projects/demos ------------> shared hardware, font tools/assets, boards,
                            host services, toolchains

boards -------------------> shared hardware
shared hardware ----------> selected PipelineC runtime + small format contracts
font tools ---------------> artwork + font-generation dependencies
host services ------------> transport/format contracts + selected toolchains
```

Projects can use one another through an intentional future integration target,
but shared libraries must not import project internals. Loading the Raster
editor or running THOR must not initialize Podman, fetch PipelineC, or require
an FPGA. Font export must remain usable without the FPGA environment.

Replace generic Python imports such as `hardware`, `src`, and `programming`
with explicit package namespaces as pieces are extracted. For example,
`fpga_hw`, `fpga_boards`, `anana_font`, and `fpgatool` are proposed names; audit
PipelineC's import/elaboration behavior before choosing the exact packaging.
Retain existing Asgard package names and CLI names initially. Temporary import
shims can ease extraction, with a stated removal phase.

Use explicit local package dependencies or a runner-supplied module path, not
`sys.path` assumptions based on the number of parent directories. Avoid one
mandatory Python environment: Asgard currently requires Python 3.14, whereas
the pinned FPGA environment uses Python 3.12. Share libraries where compatible;
run incompatible compiler profiles in separate processes/environments. Keep
Bun's package/lock files with Raster Engine. A Python workspace can follow once
the version and packaging boundaries have been demonstrated.

## Make the build interface match the workspace

Introduce a small root target registry. Each target declares its source entry
point, owning project, board, compiler/backend profile, build recipe, asset
inputs, simulation/capture configuration, and output location. Project-owned
target files may hold the details; the root registry supplies discovery.

Illustrative future commands, not commands implemented by this plan:

```sh
./fpga targets
./fpga build demos/blink
./fpga sim demos/font-v2 --no-open
./fpga build raster/scene
./fpga build asgard/standalone
./fpga load raster/scene
./fpga program asgard/standalone
```

Keep the `fpgatool` name as a compatibility launcher if useful. Preserve the
distinction between `build`, volatile `load`, persistent `program`, and data/file
programming. Builds and ordinary checks never program a board implicitly.

The runner resolves the workspace independently of the caller's directory and
mounts the workspace, declared dependencies, and output directory for the chosen
recipe. Remove the restriction that design sources must be inside fpgatool's
own directory. Raster no longer copies its source into another project's build
tree; simulation and synthesis get independent output directories.

Support a few explicit recipes first: normal PipelineC builds, Raster's
manually scheduled scene build, and Asgard's qualified mapped-core integration.
Retain project-specific implementation logic where needed. Replace Raster's
string rewrites of the compiler/build wrapper with a named, tested recipe or
an explicit compiler adaptation. Do not force every project through one build
pipeline or invent a plugin framework in advance.

Cache keys and build manifests must include the target, source/dependency
contents, asset recipe, board constraints, toolchain profile, ordered patch
hashes, compiler/backend identity, chip database, relevant options, and seed.
Use `out/<target>/<profile>/<build-id>/`, with an explicit selected/latest pointer
for convenience. Do not allow same-named tops or concurrent jobs to overwrite
one another. Builds using local changes must record those contents, not merely
the repository commit.

## Upstream source, vendoring, and patch management

### Choose source storage per dependency

| Approach | Benefit | Cost / appropriate use |
| --- | --- | --- |
| Managed vendoring with Git subtree or `git subrepo` | Source is present after an ordinary clone; compiler and consumer can change atomically; upstream provenance can be retained. | Updates and exporting fixes require a documented workflow. Good fit for PipelineC and possibly actively developed nextpnr. Choose one mechanism per directory. |
| Git submodule pointing to our patched fork | Clean upstream history and independent development; explicit pinned source revision. | Recursive checkout and coordinated pointer updates remain necessary. Reasonable for large independently maintained dependencies, with bootstrap hiding the setup. |
| Pinned fetched source plus an ordered patch series | Small monorepo, natural fit for Nix derivations, easy to retain multiple old profiles. | Patch rebases and source availability need attention; less convenient for frequent compiler edits. Good initial migration format and native-toolchain default. |
| Unmanaged source copy | Simple initial copy. | Loses an obvious update/export procedure; avoid as the long-term convention. |

Recommended sequence:

1. Import the exact existing pins and patch recipes without changing their
   effective contents. This preserves multiple compiler versions immediately.
2. Bring PipelineC source development into `third_party/pipelinec` through
   managed vendoring. Prefer Git subtree if we want only standard Git tooling;
   use `git subrepo` if its pull/push workflow is preferable and document/pin
   that helper. Import a deliberately selected base and apply our changes in
   visible commits, preserving provenance and licenses.
3. Keep existing qualified profiles frozen while we qualify targets against
   that common source tree. The vendored tree becomes the default only for
   targets that pass their gates; legacy profiles continue to materialize their
   exact old source recipe in the cache.
4. Keep nextpnr/OpenXC7 and supporting native tools Nix-managed initially. Store
   our patch series and derivations centrally. If nextpnr work becomes frequent,
   add a managed `third_party/nextpnr` source directory and let the Nix derivation
   build that exact source. Large chip databases and compiled tool outputs stay
   fetched/generated and cached, not checked into source Git.

There must be one authoritative representation of a fix for each active recipe.
For a vendored source profile, normal commits contain the fix; an exported patch
is generated for upstream submission. For a frozen patch profile, the ordered
patch files remain authoritative. Never automatically apply both to the same
tree. Record which profile uses which representation.

First-party fpgatool, Asgard, Raster Engine, and Anana Regular become ordinary source
directories in this repository. Reserve submodule/subrepo mechanisms for the
actual upstream dependency boundary; do not retain Asgard's nested first-party
fpgatool copy as the permanent structure.

### Make effective toolchains explicit

Define named profiles such as `fpga-baseline`, `red2-qualified`, and
`font-v2-timing`. These labels are proposed; preserve the exact existing recipes
before deciding which profiles can merge. Compiler selection and native backend
selection can be separate components so we do not duplicate whole environments.

Each profile records:

- Source origin and immutable revision or vendored source content identity.
- Ordered patches and hashes, where applicable, with resulting-file checks
  where already used by Asgard.
- Nix lock inputs, container digest, Python/frontend requirements, compatibility
  transformations, and relevant build flags.
- nextpnr executable/source identity, matching chip database generation recipe,
  database hash, and the scope of any timing modifications.
- Regression commands and the projects/targets qualified with this profile.

Preserve distinct native-simulation and HDL/synthesis adaptations where they
are necessary. A profile should enumerate these differences rather than hide
them in unrelated scripts. Extract source rewrites into versioned adapters or
patches; a list of `.patch` filenames is insufficient if wrappers also alter the
compiler or generated FASM.

Add a small index for upstream changes: purpose, affected upstream/base, profile
membership, ordering/dependencies, regression, upstream PR/commit if one exists,
and status (`local`, `submitted`, `merged upstream`, `retired`, or `experimental`).
Inventory PipelineC fork commits, local modifications, Asgard's pinned fpgatool,
compatibility scripts, and Nix overrides as well as the sibling patch directory.
Do not infer that every patch is applied or that equal filenames mean equal bytes.

Toolchain updates are separate changes: update source/lock, rebase or retire
fixes, run regressions and affected target gates, then select the new profile.
Never advance pins merely because an upstream default branch moved. Preserve
the isolation of the font timing probe until its wider timing assumptions have
been independently validated.

## Fonts, generated data, and artifacts

Make Anana Regular the authoritative producer of the artwork-derived outputs and
record export parameters explicitly. Spacing, kerning slack, widening policy,
Unicode coverage, and output format are part of an asset's identity. Existing
consumers may intentionally use different settings; consolidation must not
silently regenerate them all with today's defaults.

Define reproducible asset recipes for:

- Web fonts, supported-character manifests, and Raster's browser-specific
  missing-glyph mapping. Keep that U+E000 adaptation in the Raster packaging
  step rather than modifying the canonical font.
- RFV2 binaries and their manifests.
- Legacy ROMs, antialiased variants, and reference fixtures that existing demos
  still use. Retire them only when their consumers are deliberately retired.

Replace sibling-path copy scripts with declared input/output steps. Consumers
can package generated assets locally for serving or synthesis, but copies are
generated from one source and carry source/recipe hashes. Centralize production
RFV2 host parsing where appropriate; retain independent decoder/oracle coverage
when it helps detect correlated hardware/encoder errors.

Initially keep small checked-in generated assets needed to run the editor or
tests without Aseprite. Add a regeneration/check command that reports drift,
and pin the generator dependencies and record Aseprite's version. Do not delete
the runnable assets before regeneration is reproducible. Put disposable previews,
bitstreams, compiled tools, waveforms, and chip databases in ignored output/cache
directories. Preserve selected golden images and fixtures intentionally.

Before moving qualified hardware work, inventory and preserve its ignored
artifacts separately: mapped cores, bitstreams, runtime/backend files, reports,
asset binaries, and hashes. Store small durable evidence with its owning project;
use a documented local artifact archive or an agreed artifact store for large
bundles. Include enough provenance to identify both the old build and its new
location. Do not rewrite historical evidence as if it came from the new build.
Keep Asgard's intentionally ignored dissertation PDF out of the source import.

## Preserve the existing Git histories

History preservation is a migration requirement. Preserve original commits,
authors, timestamps, messages, merge topology, branches, and tags, including
work present only in local clones. Do not squash the four projects into initial
snapshot commits or copy their files into a new repository without connecting
their histories.

### Recommended import: Git subtree without squashing

Use `git subtree add --prefix=... <source-commit>` **without `--squash`** for
each first-party repository. This places the selected source tree at its new
path and connects the original source commit as a parent of the import commit.
The original commit IDs remain unchanged and reachable from the monorepo's
mainline history. Import into a migration branch in the existing `abc-company`
repository, preserving its current history too.

| Source history | Initial destination |
| --- | --- |
| Asgard | `projects/asgard` |
| Raster Engine | `projects/raster-engine` |
| Anana Regular | `libs/anana-regular` |
| fpgatool | `tools/fpgatool` |

Do these imports before extracting hardware, demos, board support, or toolchain
files. Make subsequent moves with `git mv` in focused commits, and separate
behavior changes from moves where practical. This gives reviewers a clean
import baseline and makes later renames easier for Git to recognize.

### Back up and retain every relevant ref

Before importing, record each repository's origin URLs, selected full commit
SHA, branch heads, tags, submodule SHAs, and working-tree status. Commit intended
uncommitted work on dedicated migration snapshot branches in a preparation copy
or otherwise preserve it explicitly; do not change the user's active branches
merely to prepare an import. Preserve binary/untracked files separately until
they have been intentionally included or excluded.

Create verified `git bundle create <backup-path> --all` backups of each source
repository and of `abc-company`. Bundles preserve referenced Git objects, not
uncommitted files, ignored build artifacts, reflog-only commits, or another
repository's submodule contents. Give any detached/reflog-only commits we need
explicit snapshot refs before bundling. Preserve stashed work deliberately;
`refs/stash` alone does not retain every older stash entry. Check bundles with
`git bundle verify` and keep a ref inventory with them.

Fetch all source branches and tags into distinct archive namespaces in the
monorepo. For example, after confirming the source path and snapshot commit:

```sh
# Illustrative migration commands; run only in the prepared migration checkout.
git fetch --no-tags ../fpgatool \
  'refs/heads/*:refs/heads/archive/fpgatool/*' \
  'refs/tags/*:refs/tags/archive/fpgatool/*'
git subtree add --prefix=tools/fpgatool <full-import-commit>
git tag imports/fpgatool/baseline <full-import-commit>
```

Repeat with unique source names for Asgard, Raster Engine, and Anana Regular. Branch
and tag names can collide across repositories, so do not fetch them into a
shared unqualified namespace. Record original tag names alongside archived
names; retain original annotated tag objects and their signatures. Signatures
remain evidence about the original objects, not about the monorepo import.

An import of one branch tip preserves its ancestry, but does not automatically
preserve commits unique to other branches. Retain the archived branches/tags
and explicitly push them to the destination remote. A normal push of the
monorepo's main branch does not publish those other refs. Document the archive
namespaces as durable history and exclude them from branch-cleanup policies.
Avoid `git push --mirror`, which could delete unrelated destination refs.

Asgard's `tools/fpgatool` submodule is a separate Git object database. Preserve
and bundle it separately, fetch its refs under an additional namespace such as
`archive/asgard-fpgatool`, and create a retained tag for its exact gitlink commit
if that commit is detached. A superproject bundle preserves the gitlink SHA,
but not the submodule commit objects. Compare that source tree with the sibling
fpgatool import and reconcile required differences in explicit commits. Then
remove the imported gitlink and obsolete submodule configuration in a separate
commit. Preserve both histories even where the maintained code converges.

Apply the same origin/ref/backup discipline when bringing our PipelineC fork
or another patched upstream into `third_party`. Importing only upstream's base
and a generated patch does not preserve the original history of our fork's
work. Keep those original refs even if the new maintained vendor tree uses a
different base.

### Navigation and acceptance checks

With an unsquashed subtree import, old commits retain their original root paths;
their trees are not rewritten to include the new prefix. Document this tradeoff:
`git log --follow` and blame across the import may need manual navigation. The
import manifest should map each project to its old repository URL, exact source
commit, new prefix, import commit, archived refs, and backup location. Developers
can inspect an original revision with `git show <old-sha>:<old-path>` or inspect
its history with `git log <old-sha> -- <old-path>`.

Before accepting the migration:

- Verify each selected source tip is an ancestor of the imported mainline with
  `git merge-base --is-ancestor <source-sha> <migration-tip>`.
- Compare each imported subtree's Git tree ID with the selected source commit's
  root tree ID immediately after import. Later changes must be explicit commits.
- Compare source branch/tag inventories and object IDs with the retained archive
  refs, including Asgard's exact submodule commit and local snapshot branches.
- Verify original author/message metadata and signed objects remain intact;
  inspect representative early commits, merges, tags, and old file revisions.
- Clone from the destination remote, fetch the documented archive refs, and
  confirm the same objects and histories are present. Do not rely on source
  remotes or local reflogs to keep them alive.

Keep original repositories and verified bundles until these checks pass and
the migration is accepted. Retain bundles afterward as recovery copies.

If seamless historical path navigation is later preferred, a prefix rewrite
with `git filter-repo` is an alternative, but it changes commit IDs and signed
commit validity. That would require a separate decision, complete commit/ref
maps, preserved original refs/bundles, and fresh validation. It is not the
default for this migration.

## Original migration sequence (superseded)

This cross-project rollout is retained for design context. Execute the newer
project-at-a-time acceptance gates instead; no later project should be imported
until the current one's tests and representative builds pass.

### 1. Record and preserve the baseline

- Inventory tracked files, branches, submodule commits, local/untracked changes,
  licenses, toolchain sources, and ignored artifacts for all four projects and
  relevant upstream checkouts. Agree on deliberate exclusions such as virtual
  environments, caches, `.DS_Store`, and source PDFs.
- Snapshot all work intended for migration; do not stash away or discard ongoing
  file-bus/font/Raster/compiler work. Separate that work from the move where
  practical, and record any baseline failures before changing paths.
- Record representative commands, results, and available hardware evidence for
  each component. Preserve exact old source/profile and artifact identities.

Exit criterion: the import cannot lose current work or the means of identifying
the known working builds.

### 2. Import history and make the projects coexist

- Import Asgard under `projects/asgard`, Raster under `projects/raster-engine`,
  Anana Regular under `libs/anana-regular`, and fpgatool initially under
  `tools/fpgatool`. Follow the unsquashed subtree procedure above, retaining
  original commit IDs through merge ancestry and publishing archived refs.
- Preserve original repositories as read-only migration references until
  validation is complete. Do not assume renames alone recover cross-repo history.
- Capture the exact Asgard fpgatool submodule revision and its differences before
  removing the gitlink. Import its required patches/backend behavior explicitly;
  importing sibling fpgatool HEAD does not subsume that revision.
- Carry over project-specific agent guidance and development entry points.
  Add a root guide explaining workspace setup and project-local commands.

Exit criterion: project source/history is present, tooling differences are
accounted for, and existing software checks run with only necessary path fixes.

### 3. Centralize toolchains and remove checkout coupling

- Add shared profile resolution/bootstrap with cached immutable source exports,
  preserving current bases, patches, and compatibility behavior.
- Point Asgard and fpgatool at those profiles. Replace both nested-submodule and
  sibling-checkout assumptions. Arbitrary local compiler overrides must be
  explicit and visible in build provenance.
- Introduce the workspace root/target registry and fix container mounts, source
  resolution, and output ownership. Remove Raster's cross-checkout source staging.
- Keep specialized recipes explicit. Preserve the host programmer's reserved
  flash bounds and application-specific allocation/reload behavior.

Exit criterion: a clone in an unrelated directory, with no sibling repositories
and no preinstalled fpgatool symlink, can bootstrap and build representative
targets. Cached-only/offline behavior is documented separately from first setup.

### 4. Extract shared code and asset recipes

- Move shared hardware and its tests to `libs/fpga`, board facts/adapters to
  `boards`, and demos to `projects/demos`, updating consumers together.
- Give host helpers and font tooling explicit imports/interfaces. Remove
  temporary compatibility shims once all workspace consumers are migrated.
- Replace manual font synchronization with recipes and drift checks. Preserve
  each consumer's existing export settings and reference expectations.

Exit criterion: no maintained project imports shared code through an examples
directory, and a font/hardware change can update all consumers atomically.

### 5. Bring active upstream development into the workspace

- Establish managed PipelineC vendoring and its update/export instructions.
  Keep frozen profiles until the vendored candidate passes their target gates.
- Reconcile common fixes across profiles, with explicit qualification before
  changing any target's compiler, backend, or timing database.
- Decide whether nextpnr needs the same source workflow based on actual ongoing
  development. Keep its source choice independent of the Nix installation path.

Exit criterion: compiler changes can be developed and checked with their
consumers in one change, while old qualified builds remain identifiable and
reproducible from preserved inputs/artifacts.

### 6. Establish routine checks and switch development over

- Add root discovery/setup/check commands that delegate to existing project
  commands. Keep lightweight software checks separate from expensive synthesis,
  routing, and hardware checks.
- Map changed paths to affected consumers: shared hardware runs its own tests
  and consuming targets; font changes run export/coverage/decoder/pixel checks;
  toolchain changes run compiler/backend regressions and affected builds.
- Update old repository READMEs with the new location once the monorepo passes
  the agreed gates. Continue new development in the monorepo; avoid indefinite
  dual maintenance or automatic cross-repository synchronization.

## Validation and completion criteria

Use existing meaningful tests and evidence rather than building a second test
framework just for the move:

| Area | Migration gate |
| --- | --- |
| Asgard software | Existing interpreter/RED2 parity and ordinary project checks pass without FPGA dependencies. |
| Raster software | Bun tests and Python reference tests pass; editor/server can open scenes and load checked assets. |
| Font | Existing generation/kerning/shaping/format tests pass; selected old recipes reproduce expected glyphs, coverage, and fixtures. Account explicitly for any nondeterministic metadata in binary exports. |
| Shared hardware and host programming | Existing fpgatool hardware, filesystem/file-bus, live-flash, and host tests run through the pinned environment. |
| Toolchains | Patch/source verification plus existing native-versus-HDL compiler regressions pass for each retained profile; backend-specific regressions stay associated with their fixes. |
| Integration | Blink, font-v2 capture, Raster scene capture/build, and Asgard's selected standalone recipe resolve all declared inputs without sibling repositories. |
| Routed hardware | Check final timing, resource fit, BRAM audits, and board constraints for affected builds. Simulation or HDL emission alone does not establish qualification. |
| Physical board | Recheck representative programming/reload and application behavior before replacing a hardware-qualified selection. Record pending physical checks explicitly if hardware is unavailable. |
| Reproducibility | A fresh checkout in another path can bootstrap documented inputs and run the supported software/build gates; manifests identify the exact sources, assets, compiler, backend, and database. |

The organizational migration is done when first-party code has one home,
dependencies are declared, shared code has clear ownership, toolchains can be
reconstructed without guessing which checkout supplied a patch, and old build
evidence is preserved. A single compiler version, unified Python environment,
generic plugin system, or fully automated physical-board CI is not required to
reach that point.
