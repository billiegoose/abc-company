# Repository migration closeout — 2026-12-16

Task #111 completes the ownership and documentation consolidation begun in #105. The source baseline is `bade6b03`; the cache matrix was evaluated at `e008e15f`. This record is software evidence only, not fresh physical qualification.

## Dependency review

The [maintained architecture index](README.md) identifies layer owners, supported entry points, compatibility paths and retained research. The [Python graph snapshot](repository-migration-final-python-graph.json) scans tracked non-Asgard Python files using AST import statements, including imports inside functions. Module names are resolved against the known source roots or adjacent modules; ambiguous names and dynamic imports are omitted. It contains 583 files and 1,706 directed edges. This narrower graph is not directly comparable to the phase-one cross-language lexical audit, and does not establish Nix source closures or runtime import ordering.

Four nontrivial strongly connected components were identified:

- Eleven host orchestration and qualification modules: named-target selection, development builds, acceptance, flash qualification and private Vivado dispatch retain shared lifecycle dependencies. These are host-side coordination dependencies, not compiler source dependencies.
- Four storage lifecycle modules: build admission, execution, recovery and reclamation share lifecycle operations and use deferred imports. Preserve guard ownership and recovery ordering when extracting interfaces.
- Two additive replay modules: strategy and warm replay share checkpoint decoding and execution responsibilities. Retain the verified replay workflow.
- Two Raster compiler tools: general scene compilation and demand compilation share conversion routines. Preserve their callable entry points and existing format contracts.

The snapshot is a scoped static audit, not proof that other cycles do not exist. The typed Nix registry and evaluated identity matrix independently verify the build-cache boundary. No broad refactor of the remaining cycles was attempted during documentation closeout.

## Cache isolation

The guarded offline cache evaluation completed successfully: 244 baseline identities and 21 mutation probes. Each of twelve host-only probes changed only the registry validation check. Positive probes changed the expected dependent identities: native verifier 8; alternate PipelineC pin 180; Blink design 41; route seed 11; component B 17; constraints 152; stage script 118; Raster asset 10; behavior verifier 9. The broker probe now targets the headless service, with a separate native camera-client probe. All mutations were restored. Available host storage measured 46,745,509,888 bytes before and 46,099,009,536 bytes after evaluation. No reserve override or alternate build engine was used. These are derivation/semantic identity checks, not fresh realizations of every target.

Reproduce from an initialized clean dedicated worktree using `platform/fpgatool/.venv/bin/python -B nix/tests/cache-boundary.py --output /tmp/cache-boundary.json` under the shared build guard. The optional alternate compiler receipt is described in the [earlier cache-boundary record](../engineering/nix-cache-boundary-2026-12-13.md).

## Regression evidence

| Suite | Result |
| --- | --- |
| Pinned FPGA regression | 741 tests; three compiler subtest errors (#106), four Darwin-specific skips; all four migration-related infrastructure errors corrected |
| Font | 97 passed |
| Raster JS | 146 passed, one existing Amber file-tree fixture failure |
| Raster host Python | 104 tests, five failures and five errors; existing Amber and rounded-format failures reproduced in earlier migration baseline |
| Raster native simulation | 172 common and nine production-overlay tests passed |
| Lab broker | 77 passed |
| Flash Atlas JavaScript | 12 passed |
| Additive replay | 40 passed |
| Darwin netlist compression | Seven passed |
| Vivado identity and flash safety focused checks | Nine each passed |
| APPLEPIE Swift | Blocked: installed command-line Swift environment lacks the Testing module |

The final pinned FPGA run eliminated stale toolchain import paths and incorrect mock targets in the private enrollment test. It retained the three pre-existing PipelineC errors for QSPI read, QSPI write and the RFV2 file reader probe under #106. The existing Raster host failures are not fixed by this documentation task. No tests were suppressed to obtain a passing status. The native Raster run exceeded the initial observer timeout but completed under its original guard; no duplicate simulation was started. Asgard was excluded and no hardware operations were performed.

## Retention decision

No experiment directory was archived: the reviewed candidates still have a supported replay, test, analysis or qualification-evidence dependency. Historical physical records and artifact paths remain unchanged. The legacy launcher/documentation bridges and old evidence storage recognition remain intentional compatibility boundaries. Future removal requires evidence of retired callers and a separate review of retention obligations.
