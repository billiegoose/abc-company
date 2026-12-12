# FPGA qualification

Qualification answers four questions: can we reproduce the build, did implementation and behavioral tests pass, does the exact bitstream work on the board, and which source revision and artifact passed?

## 1. Build and test

Acquire the normal [capacity lease](../../../docs/engineering/yardmaster-shared-resources.md), then run:

```sh
./fpga qualify --target examples/blink --capacity-owner-sha256 "$lease"
```

The raster exact-HDL subprocess requires the explicit capacity owner digest. It
revalidates that same reservation before elaboration and execution; it never
acquires a competing build guard. Named builds materialize and transfer their
evaluated derivations under either admission path, including a cold Linux store.
Nested stages share the same owner's scratch lock without resetting allocation
counters. Explicit simulation admission uses only the lease's unspent budget,
including its diagnostic and shutdown margins.

Use `--build-manifest /absolute/path/build-manifest.json` to qualify a specific existing implementation instead of rebuilding. It must be a successful maintained Nix implementation attempt matching the selected target, current inputs, evaluated graph and complete stage evidence. Private Vivado stage replay is supported; historical non-Nix manifests cannot authorize a new qualification. `--project` and `--all` run multiple targets. Implementation acceptance remains mandatory: pinned tools and inputs, accepted routing and timing, correct device, and the exact published bitstream. Behavioral checks execute the target's declared test suites; simulations never count as board tests.

The output identifies a `qualification.json` record with source revision, input identity, build manifest, artifact digest, implementation metrics, test results and a physical checklist. Build and test failures are recorded separately. A successful software run leaves physical tests pending.

For `tests/uart-text-capture`, `./fpga qualify --target tests/uart-text-capture`
executes the independent Nix `uart-text-hdl-capture` check. It retains four
stimulated and four blank control frames at 1920×1080, compiler/executable/input
identities and verification evidence. The assertion is a nonblank pixel
difference, not exact rendered text. Board implementation and physical
qualification are not applicable.

## 2. Test on the board

Only with explicit permission to access the board and the normal exclusive APPLEPIE checkout, load and test the recorded artifact:

```sh
./fpga qualify-physical --record "$record" --serial "$serial"
```

Supply `--uart-port` for automated UART checks. Firmware that can set the persistent quad-enable bit requires separate permission and `--authorize-flash-register`. The ordinary runner will not load write-demo firmware or perform destructive flash tests. See [flash qualification](flash-qualification.md) for those procedures. Restore the agreed board state after testing.

The runner verifies configuration, runs applicable automated assertions and leaves human checks pending. Follow the checklist instructions, including actual monitor inspection for VGA and operator interaction where required. Camera analysis is not a prerequisite.

## 3. Record what happened

For a human observation or a separately supervised test, record the actual result against the exact file that was tested:

```sh
./fpga qualify-observe --record "$record" --bitstream "$bit" \
  --test blink-visible --verdict passed \
  --observation 'LD0 completes about one cycle per second; other LEDs and segments dark.'
```

Use `--verdict failed` if the observation fails. This command does not access hardware. A user's confirmation of the actual observation is sufficient; do not invent observations or turn a pending item into a pass without testing. For destructive tests, retain the real stimulus, readback and restoration evidence and summarize the result here. Separate permission is required for the actual destructive operation, not for recording its result.

The same record is updated as checklist items finish. Qualification is complete when all applicable build, behavioral and physical items pass. Simulation-only targets have no physical checklist. Keep the record and exact tested bitstream under the [artifact retention policy](storage-retention.md), and commit the concise result or a durable reference in the relevant engineering record. No separate promotion, authorization JSON or timestamped attestation is required. Existing schema-1 records and non-Nix qualification records remain readable historical evidence; do not rewrite them or use them to authorize new physical qualification. Completed current Nix checklists bind the exact published manifest and bitstream without requiring reclaimed intermediate implementation files.

## Durable physical qualification

The canonical record is `qualification.yaml` beside each target's `default.nix`. It contains the original Git commit, Nix input fingerprint, bitstream SHA-256, observation date, and physical checklist (`true` for passed, `false` for failed, `null` for not tested). Optional multiline `evidence` contains plain text, including verbatim operator conversations or automated results. A short genuine operator confirmation is sufficient. Commit the record normally; Git preserves its history. Qualification metadata is not a hardware build input. Historical results describe their recorded artifact, not arbitrary later builds.

Temporary build and qualification records support active execution and verification only. They are not permanent archival obligations.
