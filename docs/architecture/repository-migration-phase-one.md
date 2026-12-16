# Repository dependency migration — phase one (#105)

## Completed

- `nix/schemas/primitives.nix` owns shared schema primitives; placement no longer imports hardware-types.
- `platform/fpga_contracts` owns shared FPGA exceptions and configuration, including authoritative Nix board evaluation. The old board-reader import remains a compatibility bridge.
- `platform/lab_broker` owns the headless broker and its tests.
- `platform/filesystem_visualizer` owns Flash Atlas, its synthetic fixtures and its browser tests. The font symlink continues to reference the same exported font.
- `hardware/boards/basys3` owns typed board facts and clock-generation intent.
- `hardware/components` owns the formerly Nix-local additive fixture, registered inverter, UART, user-I/O and video component definitions.
- Workspace test dispatch is separated from the CLI.

## Dependency comparison

See [machine-readable audit](repository-migration-phase-one-audit.json). The static graph excludes both protected Asgard trees. It is a heuristic dependency inventory, not a compiler-input oracle. The baseline has 1,166 files and 3,462 code/build edges; the migration snapshot has 1,172 files and 3,474 edges. The largest strongly connected component shrinks from 110 to 108 files. The hardware-types/placement cycle disappears. The existing live-flash/filesystem cycle becomes a separate component.

The graph scanner was updated for relocated package roots. Counts therefore include improved resolution and should not be interpreted as a pure semantic edge delta.

## Build identity and evidence

All 197 package attributes evaluate. Of these, 134 retain exact derivation/output identities across the typed hardware relocation, while 63 change. Changed identities are associated with relocated component source names and their dependent machines. This is not bitstream equivalence or new physical qualification.

Historical strict-additive replay translates only three explicit relocated RTL names to their original spelling in component views and selected instance views. Canonical-plan equality, exact historical machine hashes, component content hashes and original admission requirements remain enforced. Full historical replay projections compare equal on both backends.

No existing qualification YAML or evidence files were modified. Asgard project and toolchain tree hashes are unchanged. Root launchers, flake pins and canonical registry IDs are unchanged.

## Verification

- Registry: 21 canonical targets validated.
- Nix: 197 package identities and 22 check derivations evaluated; realization of the entire graph was not attempted.
- CLI: 51 fpgatool and 11 CLI tests passed.
- JTAG: six tests completed, one skipped.
- Native host: 14 live-flash, 14 target, 19 recipe, 10 source-build and 17 mini-filesystem tests passed in isolated Python 3.12 with pinned dependencies.
- Build provenance: nine tests passed.
- Lab broker: 77 tests passed.
- Filesystem visualizer: ten Python tests and twelve standalone Node tests passed.
- Historical replay: eleven tests passed, with identical complete baseline replay projections.
- APPLEPIE: native software build, two application lifecycle tests and history integration covering 186 journal events passed.

Native Codex integration requires a native Codex thread and explicit mock-image directory; it was not completed in PGC. Full project suites and complete Nix realization remain outstanding. Existing flash-example compiler regression #106 is separate.

No physical hardware, production broker restart or camera capture was performed.

## Compatibility and deployment

The broker retains its socket, credentials, durable state and authority fences. Existing service supervisors referring to the former directory require an operator-controlled drained upgrade to the new working directory; do not launch a second authority. Historical documentation continues to describe its original paths.

## Remaining bounded phases

1. Promote compiler-visible hardware IP, board support, physical constraints and actual examples. Preserve Python module names and stage ABI, update explicit source manifests, preparation and simulation roots, and prove narrow source closure behavior. Compare package and private Vivado identities before and after.
2. Relocate FPGA toolchain and host orchestration. Keep root `./fpga` and `./setup`, separate build, simulation, programming, qualification and lab-client concerns, eliminate lower-level CLI imports, and verify capacity, lease, deterministic pack and provenance contracts. Resolve the flash/filesystem, broker/application and bounded-Podman/Vivado coupling without weakening safety boundaries.
3. Reorganize Raster Engine and remove dynamic firmware package shadowing. Separate browser UI/shared core, HTTP backend, compiler, FPGA libraries, production entry points and tests. Preserve font and scene formats, browser behavior, simulation and runtime preparation identities where feasible.
4. Finish font project organization and shared artifact ownership. Separate scripts and sources, remove avoidable font/pipeline/web-font circular dependencies, and preserve exact exported assets and consumers.
5. Consolidate maintained architecture documentation and archive only proven inactive experiments. Preserve historical evidence and active replay workflows. Refresh dependency inventory and run full software regression and cache-isolation validation. Explain remaining justified cycles rather than claiming a fully acyclic repository.
