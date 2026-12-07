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


## Resumed qualification — complete

The initial storage-inventory blocker was resolved without allocating another
persistent store or changing shared toolchain state. The existing Linux Nix
2.35.2 container was run with networking disabled, a read-only mount of the
existing Linux Nix store, a private copied SQLite store database, and a bounded
RAM-backed overlay for new store objects and build scratch. The exact locked
source NARs were imported from the host. The privileged mount operation was
confined to the disposable container; Nix sandboxing was disabled inside that
container. No substitute downloads or toolchain rebuilds were required.

All three compiler profiles, both reusable compiler environments, and the
compiler compatibility check realized successfully on x86_64-linux. A repeat
realization used a corrected dry-run allowlist and private RAM-backed build
directory; the dry-run listed only the expected new compiler derivations.
The check ran all 11 existing compiler regression tests through the actual
Nix simulation wrapper, without skips, in 49.591 seconds (first successful
realization: 54.837 seconds).

The realized board wrapper rejected invocation without PYPELINEC_CACHE_DIR.
With a private cache, its compiler imports resolved inside the prepared board
compiler tree, and the Basys 3 chipdb, Project X-Ray database, nextpnr-xilinx
executable and GHDL plugin were verified. Representative realized paths:

- Board compiler: `/nix/store/y3a18dwajbblxf3418wz8q8mslah3nkh-pipelinec-board-b5a81c92f22a`
- Vivado compiler: `/nix/store/n8li4p155nb9ycaa3z5cqgc7xbj7rfh3-pipelinec-vivado-b5a81c92f22a`
- Board environment: `/nix/store/d93v0idqzicshsm69kg9kwz5fs2yx4hf-pipelinec-board-environment`
- Compatibility check: `/nix/store/77l4rasazmbdgxsrszscs9899hwsa473-pipelinec-compatibility-check`

These paths are qualification identities, not promises of retained outputs:
the disposable overlay was removed when the container exited. The original
shared store was mounted read-only. The aarch64-linux interface was evaluated
but not realized on that architecture. No Vivado executable, synthesis,
place-and-route, or physical board qualification was required or performed.
The remaining stage integration is downstream work, not a task #51 blocker.
