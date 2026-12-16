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

Named attempts use exclusive per-attempt directories under `platform/fpgatool/build/`. Registered source and target selections resolve the same canonical graph. Unregistered sources use the explicit development-module interface and do not masquerade as release attempts. Always use the returned artifact path; no latest-build directory is implicit.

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
- software/HDL and physical qualification explicitly marked not run. The
  parity build's `verify-rtl` stage separately records its pre-pack fixture.

Chained source symlinks are explicitly rejected, including chains through
ancestor directories and cyclic links. Single-hop internal file links and
explicit file inputs through a single internal directory alias remain supported.

Named releases require clean tracked inputs. Tracked edits can be compiled through the separate [developer stage interface](nix-developer.md). The host records exact source, derivation and output identities, verifies exports and replays acceptance before publishing a bitstream. OpenXC7 uses elaboration, mapping (including independently synthesized component linking where applicable), routing, acceptance and packing. Private Vivado uses the pinned Nix input plan and an explicitly verified local vendor installation.

Complete named OpenXC7 stage bundles are exported for independent host NAR verification and acceptance replay. On APFS, the retained generated netlists are then transparently compressed with `applesauce` when available, preserving logical contents, modes, hashes and qualification replay. Compression uses the same shared storage guard; failures leave the original files intact. Install the optional utility with `brew install Dr-Emann/homebrew-tap/applesauce`. Intermediate guest Nix objects remain subject to ordinary Nix cache retention and reclamation.

Implementation acceptance is separate from behavioral and physical qualification. See [OpenXC7 profiles](openxc7-profiles.md) for modeled timing limitations and [qualification](qualification.md) for exact-artifact testing.

Ordinary builds acquire the shared scratch guard automatically and monitor actual host and backing-volume free space. Explicit maintenance leases support controlled reclamation and bounded admissions. See [storage retention](storage-retention.md). Reproducible artifacts are disposable, while target-local qualification YAML and original recovery or research inputs are preserved.

Fast host regressions (no compiler, container, or board access):

```sh
cd platform/fpgatool
python3 -m unittest discover -s tests -p 'test_build_manifest.py' -v
python3 -m unittest discover -s tests -p 'test_nix_targets.py' -v
python3 -m unittest discover -s tests -p 'test_netlist_compression.py' -v
python3 -m unittest discover -s tests -p 'test_openxc7_acceptance.py' -v
```
