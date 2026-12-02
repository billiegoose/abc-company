# Named build attempts (schema 1)

From the workspace root:

```sh
./fpga targets
./fpga targets --project raster-engine
./fpga describe raster-engine
./fpga build --target raster-engine
```

Discovery and description execute no preparation or implementation commands.
`describe` prints the canonical recipe, including qualification requirements,
and effective board/backend settings. Aliases resolve to the same canonical ID.
Build rejects board mismatches, simulation targets and untrusted preparation
before allocating an attempt. The existing raster profile keeps explicit-register
synthesis, seed 4, BRAM input buffering, corrected RFV2 timing model, and all
four required clock roles. Its existing preparation and split pack gate are
retained; no physical operation is performed.

Named attempts are reserved with exclusive directory creation under
`tools/fpgatool/build/<board>/<target>_<UTC>_<UUID>/`, with raster staging in
`build/raster-engine-source/<attempt>/`. UUIDs are full length and no existing
attempt directory is reused. The worktree identity is recorded as a digest of
its resolved root. Outputs remain checkout-local for the existing container
mount and preparation contract. Direct-source `build`, `run`, `sim`, `load`,
and `program` retain their legacy development paths and behavior; they are not
immutable named builds.

`build-manifest.json` is written before preparation and atomically replaced as
stages progress. Terminal states are `succeeded` and `failed`; a hard process or
host termination may leave a `running` record, which is not success. Ordinary
exceptions and interrupts finalize a failed record. No later invocation updates
an earlier attempt. The manifest contains:

- recipe ID, requested alias, raw recipe SHA-256, resolved options, board and
  device, start/end times, and worktree/platform identity;
- Git commit/status, dirty flag, untracked inputs, sizes and SHA-256 hashes of
  actual source files within declared and adapter-added scopes, including
  board/constraint, compiler patch, script and lock inputs; staged raster source
  identity and qualification fixtures; a second source check before success;
- toolchain lock values, actual checked PipelineC revision and selected compiler
  input hashes, and raster timing database/audit hashes;
- ordered stage outcomes, outer command argv, log paths, exit status and errors;
  evidence files (excluding transient cache and symlinked outputs) with relative
  paths, sizes and hashes, and a separate successful bitstream identity;
- software/HDL and physical qualification explicitly marked not run.

Chained source symlinks are explicitly rejected, including chains through
ancestor directories and cyclic links. Single-hop internal file links and
explicit file inputs through a single internal directory alias remain supported.

Dirty development attempts are allowed, not promoted to a clean baseline. Source
scopes conservatively include shared examples and scripts; the current scheme is
not an isolated source snapshot or a proof of a complete dynamic import graph.
Source inputs must remain stable during the build. Recipe paths and artifact
paths are relative; outer commands normalize the workspace prefix. Generated
scripts/logs retain tool invocation details; this version does not collect all
nested subprocess argv, actual container platform or Nix store tool identities
as independent structured fields. Do not treat an attempt manifest as a full
promotion bundle or a physical attestation.

Generic candidate board recipes dispatch through the existing generic compiler
adapter, but its legacy final setup report cannot establish the complete declared
hold-analysis contract. Their named attempts therefore fail closed and preserve
diagnostics rather than publishing a successful bitstream. Task 9 must provide
the explicit timing/implementation profile and actual acceptance coverage. The
legacy direct-source flow is unchanged. Cache content-key validation and shared
capacity admission automation are separate follow-up infrastructure; all costly
builds still require the mandatory cooperative capacity lease and storage checks
in [storage retention](storage-retention.md). No automatic eviction or promotion
is performed here.

Fast host regression (no compiler, container, or board access):

```sh
cd tools/fpgatool
python3 -m unittest discover -s tests -p 'test_build_manifest.py' -v
python3 -m unittest discover -s tests -p 'test_raster_build_target.py' -v
```
