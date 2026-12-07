# Pinned PipelineC and design sources — task #51

The root flake now locks the reviewed PipelineC fork at
`b5a81c92f22ae613ffb1bfcad30db7410922f2c7`, NAR hash
`sha256-Hxh0aoxw527R9OlEb/YMZbvoCtioxybCG4Rt0GXAT10=`. All 4,409
tracked files/symlinks were compared with the clean pinned legacy checkout.
The legacy lock remains unchanged and the compiler package asserts its revision.

## Interface

- `packages.<system>.pipelinec-board`, `pipelinec-simulation`, and
  `pipelinec-vivado`: immutable complete compiler trees with an ordered
  compatibility patch manifest (`compiler-identity.json`). The native clock,
  BoolOp and timing snapshot patches are common; simulation additionally has
  the factory annotation patch; Vivado additionally has the local threads
  patch. Patches apply with zero fuzz. No Asgard-specific patches are applied.
- `pipelinec-simulation-environment` and `pipelinec-board-environment` expose
  `bin/pipelinec-python` and the prepared compiler via `.compiler`. The
  interpreter and Python package closure reuse the existing simulation shell,
  including pinned PyRTL. The board environment additionally uses the exact
  pinned OpenXC7 compatibility executable, Project X-Ray and Basys 3 chipdb.
  The wrapper requires an explicit per-attempt `PYPELINEC_CACHE_DIR`; no
  mutable checkout or user Python path is needed. Select the relevant timing
  model in the downstream stage; a corrected timing DB is not silently
  substituted for the base DB. Per-attempt driver changes, final-hook replay,
  and vendor execution remain responsibilities of later stage derivations.
- `lib.sources.select { root; files; }`: immutable source path preserving
  repository-relative names. Pass a canonical absolute root (normally the
  flake source). Only explicitly named regular files are selected; symlinked
  paths and hidden/cache/build components are rejected. `lib.sources.blink`,
  `raster`, and `compilerTests` take a root path and apply checked-in manifests.
  Review manifest additions when dependencies change. Raster uses canonical
  font bytes instead of following the development checkout's font symlink.
  Stages that generate files must use a separate writable staging tree.

The existing development and physical build commands remain on their existing
paths. This change provides the inputs for the new stage graph; it does not
switch the production build runner or qualify a bitstream.

## Validation

- Host Nix 2.28.4: offline flake check with `--no-build --all-systems`;
  original six OpenXC7 package and both shell derivation identities compared
  against base `fa245873` on both Linux architectures.
- `bash nix/checks/source-identities.sh`: independent directory snapshots,
  exact file enumeration, excluded-file invariance, included-file invalidation,
  symlink rejection for Blink, raster and compiler test closures.
- Exact patch application verified for all three compiler profiles.
- Cached Linux Python 3.12.13, Yosys/GHDL and pinned source streamed into a
  network-disabled RAM-backed Podman scratch tree; 11 compiler tests passed,
  zero skips, in 49.334 seconds. This is runtime compatibility evidence, not
  realization of the new Nix wrapper/check derivations.
- Legacy development environment and raster workspace unit tests: four passed.

To qualify the new wrapper itself, run `nix build .#checks.x86_64-linux.compiler-compatibility`
under an admitted Linux build environment. The check rejects skipped tests.

The attempted package realization stopped at the storage-admission inventory:
scanning the external UTM container directory exceeded the 240-second command
limit. No prepared package was realized; no FPGA build was started. The
runtime compatibility run above used the pinned source and exact cached Linux
interpreter/tools, not the new wrapper. Full derivation realization remains
an explicit qualification gate before the production stage graph consumes it.
