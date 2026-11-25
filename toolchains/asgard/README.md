# Preserved Asgard toolchain profile

This profile contains the exact `toolchain/` and `toolchain.lock.toml` from
Asgard's former fpgatool submodule at
`ad377479db8a70b027fdb096bfb8f0df308524bc`. `provenance.json` records all original
file hashes and the original toolchain tree. The original submodule history is
retained under `refs/archive/asgard-fpgatool/*` and `imports/asgard/fpgatool`.

There are two deliberately distinct selections:

- Asgard's enhanced frontend remains defined by
  `projects/asgard/tools/pipelinec/manifest.json`: PipelineC base `2fe880d`,
  three ordered hash-verified patches, and resulting compiler fingerprints.
  Its setup script exports that base from a managed Git cache and applies only
  the manifest's patches. The backend snapshot's older PipelineC lock revision
  does not override this enhanced frontend.
- Native board implementation retains this profile's unchanged Nix lock,
  nextpnr fixes, and compatibility scripts. Its nextpnr resume-delay-matrix,
  SDP72 write-width, and BUFG handling must not be replaced by the ordinary
  fpgatool profile as a consequence of removing the submodule.

Asgard's board preparation mounts this profile at the former `/toolchain`
location, preserving the relative build environment paths. Shared host
programming uses `tools/fpgatool/fpgatool.py`; it does not select the compiler
or backend for already mapped Asgard cores.

The former qualified Asgard `build/` artifacts are absent from the original
checkout at this migration's start. Their historical reports remain unchanged;
this profile preserves the recipe, not a claim to have recovered those mapped
cores or to have repeated their routing/physical qualification. Restore and
hash-verify those artifacts or run a separately qualified rebuild before board
deployment. The existing available `target/` outputs are backed up locally.
