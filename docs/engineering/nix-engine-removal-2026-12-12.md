# Task #87: Nix-only FPGA build dispatch

The dependency baseline is `217c8e3`. Named targets, registered source builds,
explicit development modules, direct Nix installables and software qualification
now use Nix without an engine selector. OpenXC7 and private Vivado remain distinct
implementation backends. Both former `--engine` values fail before preparation
or discovery. Named and source dispatch reuse the evaluated typed registry;
listing, JSON, checking and description use the same authoritative definitions.
The obsolete generic named OpenXC7 and legacy Vivado producers are removed.
Historical engine fields remain provenance, not execution options. New software
qualification rejects non-Nix manifests; historical records are not rewritten.
Standalone experimental raster producers identified in the #84 inventory remain
for their separate migration, as does the unrelated rounded-scene renderer's
format compatibility option. No HDL, pin or timing contracts were changed.

## Verification and storage

- Supported storage preflight under the shared capacity lease completed before
  editing. Actual available bytes were 32,306,270,208 host and 30,213,337,088
  Podman backing volume before, and 32,316,862,464 host and 30,213,337,088 backing
  after. No authorized attempt deletions were reported. Unreleased worktrees and
  protected evidence were held; native cleanup was held by an unsafe or missing
  existing fixture attempt record. Both volumes remained above the 20 GB reserve.
- Broad host regression suite: 186 tests passed, covering CLI, source selection,
  typed registry, qualification/capacity, manifests, OpenXC7 acceptance, private
  Vivado identity and dispatch, parity, raster timing and font mapping. Additional
  targeted regression rejects legacy/missing/unknown build provenance.
- Live offline Git-backed registry check: 21 canonical targets, 20 board and one
  simulation. Root launcher listing/JSON and canonical description agree.
- The unchanged compression concurrency test
  `test_distinct_attempts_cannot_stage_against_the_same_peak` failed independently
  and reproduced with the original test at `217c8e3` against unchanged storage
  and compression modules. This pre-existing failure is not suppressed or fixed
  here. The remaining named Nix adapters retain their admission and evidence
  checks; do not interpret these tests as proof of the historical compressor.
- No FPGA was accessed and no fresh vendor or OpenXC7 bitstream was built. Prior
  qualification records are not re-bound to the modified adapter bytes.

## Private Vivado receipt

`vivado_backend.py` is part of the explicitly enrolled private script identity.
Removing its unused legacy orchestration changes that fingerprint. Existing
receipts remain intact and correctly fail closed for new builds at this revision.
Before a fresh private Vivado build, explicitly review and enroll a new receipt
at a new private path using the documented admitted
`python3 tools/fpgatool/vivado_identity.py enroll --receipt PATH` procedure (and
matching batch-seconds profile). No receipt validation was relaxed. Do not
replace historical receipts or claim fresh physical qualification from this task.
