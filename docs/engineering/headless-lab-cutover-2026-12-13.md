# Headless lab cutover — task #92

## Implementation and safety boundary

The maintained FPGA host client connects to the canonical headless broker, not the APPLEPIE process. Its session credential files, operation sequence, local deadlines, cleanup checks, explicit persistent-write permission and Yardmaster compatibility reservation remain in place. Raster, Asgard, UART, JTAG, flash and physical qualification continue to use that admission layer. Compilation, simulation and observation-only qualification do not acquire a physical lease. No Nix compilation inputs or target-local qualification recipes were changed.

APPLEPIE is now an optional operator UI and native camera endpoint, with no second in-memory lease authority. Its protocol v3 capture endpoint forwards admission and completion to the same broker used by FPGA clients; a lost admission/completion or unconfirmed cleanup cannot produce a successful camera response. Native camera selection, automation checks, TCC identity and capture storage remain in the app. Local operator preview/manual photography remain explicit UI actions, outside the automated client protocol.

The production namespace is fixed. The operator must explicitly fence the old Swift authority before service startup. The durable directory fence is intentionally incompatible with the old coordinator's regular-file recovery marker (verified against the old source); shared permanent legacy locks exclude simultaneous old/new listeners while the service or GUI is running. Rollback takes exclusive locks, checks that durable authority state is drained and revoked, and removes only the directory fence. The existing compatibility reservation and its guard are retained, including during transitions. Production restart refuses an existing compatibility reservation: reconcile it before retrying. This is still a cooperative same-UID system, not a mechanism for fencing arbitrary direct USB or camera access.

## Software evidence

| Check | Result |
| --- | --- |
| `tools/lab-broker`: unittest discovery | 32 passed, including temporary-home production cutover/rollback, legacy lock/marker refusal, actual maintained FPGA client checkout, bounded mock work, check-in, restart, and camera/FPGA exclusion |
| FPGA `test_applepie`, `test_cli`, `test_live_flash_host`, `test_live_jtag_xvc`, Raster `test_program_assets`, `test_uart_admission` | 87 passed in the existing FPGA Python environment, with the assigned worktree first on PYTHONPATH |
| `test_flash_qualification_safety`, `test_flash_transport_qualification` | 16 passed; explicit write scope and restoration tests retained |
| Asgard focused pytest: diagnostic admission, burst host, standalone deploy and run | 23 passed using the existing Asgard Python environment |
| Native `swift build --jobs 2` | Passed |
| `apps/applepie/scripts/test-headless-broker.py --pgc-checkout <managed task-39 worktree>` | Passed; actual FPGA credential writer and PGC v3 reader, native mock camera allowlist denial without JPEG bytes, authoritative owner/history, and lease retained after the native endpoint exits |
| Full `swift test` | Blocked by installed toolchain: `no such module 'Testing'`, including existing test sources. New real-broker Swift test cases are not claimed as passing. The standalone native harness provides an independently executed check. |
| Broad combined qualification/Asgard unittest invocation | Hit 120-second command limit. Focused safety and Asgard runs above passed; no claim of a complete qualification or repository-wide regression run. |

## Deployment prerequisites and limitations

The PGC main checkout currently implements v2. Its separate existing managed task #39 branch already implements the v3 credential contract (`c35e9d5`, `9441e20`); task #92 exercised that implementation without altering it or the shared checkout. Integrate/deploy that branch through PGC's own managed workflow before expecting camera calls from the default PGC installation. Protocol v2 remains denied rather than being silently upgraded without lease credentials.

The operator must carry out the documented cutover on the actual lab host, install the stable service and native app, and authorize access explicitly. The macOS launchd and Linux systemd user-service instructions were supplied, not installed or exercised against the live account. No live service transition, board programming, camera opening, physical qualification, TCC grant, or screenshot was performed. The app's layout is preserved apart from the contested-tenure countdown; visual verification remains for the operator. Run the complete Swift suite with a toolchain containing Swift Testing before deployment. Keep the compatibility reservation until all supported consumers, including older worktrees, are migrated.
