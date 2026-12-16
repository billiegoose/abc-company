# ANANA workspace guidance

- The completed FPGA migration uses one typed Nix registry under `nix/targets/`. See `docs/targets.md`, `platform/fpgatool/docs/nix-target-modules.md` and `platform/fpgatool/docs/nix-developer.md`. Use named production builds or explicit Nix development modules and stages; never introduce a second board-build orchestrator. Historical migration plans are evidence, not current procedures.
- The supported entry points are root `./setup` and `./fpga`. `./fpga test` runs the fpgatool Python and Node.js suites. For focused Python tests, use `platform/fpgatool/test.sh` from its directory.
- `./setup anana-regular` and `./setup raster-engine` prepare the imported projects. Use `./fpga test --project anana-regular` or `./fpga test --project raster-engine` for their complete checks; Raster's runner includes pinned native hardware tests and treats skips as failures. Keep the browser font, legacy text ROM, and RFV2 scene font distinct during migration.
- `./setup asgard` and `./fpga test --project asgard` prepare/check Asgard. Preserve its original enhanced compiler manifest and the exact backend snapshot in `toolchains/asgard`; shared host programming does not authorize substituting the default FPGA backend. Its historical qualified `build/` artifacts were absent before import, so do not claim board qualification from software tests or HDL emission.
- The detailed FPGA engineering rules in `platform/fpgatool/AGENTS.md` apply to any hardware or tool changes under that directory. Follow its **Human FPGA qualification** notification and waiting procedure for every project that needs human observation or interaction with the physical FPGA board, including VGA output and mouse movement.
- Builds and tests are safe software operations. Do not load or program physical FPGA hardware, flash, or files without an explicit user request; keep those commands distinct.
- Preserve the original projects' Git histories and uncommitted work. Treat reproducible FPGA build outputs as disposable caches. Keep physical qualification in the target-local `qualification.yaml`; preserve original inputs, flash recovery data and irreplaceable research checkpoints. Follow the [storage policy](platform/fpgatool/docs/storage-retention.md) for capacity and exclusive execution. Do not change compiler pins or timing databases as a side effect of moving files.
- Keep the repository README in the voice of the Anana Banana Computing Company; low-level environment and toolchain details can live in engineering documentation.


## Lab access from coding agents

- Native Codex T3 threads use their injected `T3CODE_THREAD_ID` and `./fpga lease checkout`; PGC uses its real routing session. Follow [the shared agent checkout contract](platform/fpgatool/docs/applepie-lease.md). Never invent a session identity or obtain a human terminal lease as an agent.
- After operator permission for the requested camera, native Codex can run `./fpga capture board` or `./fpga capture monitor` and read the returned JPEG with its native image tool. All hardware and camera operations require the shared broker's admission; persistent effects still require separate permission. Builds, simulations and software qualification remain lease-free.

## Interactive human validation

When a task requires human observation or judgment, conduct the validation interactively in the active T3 conversation with the operator. Do not treat a pending human observation as an engineering failure or rely exclusively on a final Kanban review handoff. Complete available automated checks first, then explain the remaining human acceptance criteria and ask the operator to participate.

- Obtain fresh authorization for hardware access, state-changing operations, and camera use as applicable. Respect shared resource leases and keep destructive or persistent changes separately authorized.
- Establish the initial state and restoration plan. Announce each test action before executing it so the operator knows what to observe. Execute one observable transition at a time, report the machine result, and request the relevant human observation before proceeding.
- Record the actual operator response, the exact tested artifact and stimulus identities, machine acknowledgements, and any discrepancies. Distinguish human visual confirmation from instrumented measurement. A still screenshot or successful command acknowledgement cannot establish seamless temporal behavior.
- If human input is unavailable, preserve the evidence and identify the specific pending observation in the T3 conversation; use the workflow's input/review state rather than reporting an engineering failure. Resume from the verified state when the operator responds.
- After validation, restore the agreed state, verify restoration, release owned resource leases, and commit the qualification record. Do not silently retry or infer an observation the operator did not provide.
