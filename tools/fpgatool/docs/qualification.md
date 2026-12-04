# Named target qualification

Qualification is separate from synthesis and implementation. A named build is not a behavioral or physical pass. The qualification commands never look up the latest build or inherit any result from a recipe's historical references.

## Software and HDL

Run from a configured worktree, using the pinned toolchain. Follow the [shared capacity procedure](../../../docs/engineering/yardmaster-shared-resources.md) before starting. The operator/agent acquires and owns `build-capacity.lock`, measures aggregate usage, admits a conservative peak and retained allocation, and monitors the operation. Pass the SHA-256 of the exact lease's `owner.txt`; the runner checks that identity and the host free-space floor before each expensive phase and at completion. This is a cooperative guard, not automatic inventory, admission, or in-phase disk monitoring. Retain the lease until all child processes and accounting are reconciled. Do not run concurrent qualification under the same reservation.

```sh
owner="$HOME/.yardmaster/resources/abc-company/build-capacity.lock/owner.txt"
lease=$(shasum -a 256 "$owner" | awk '{print $1}')
./fpga qualify --target raster-engine --capacity-owner-sha256 "$lease"
./fpga qualify --project fpgatool --capacity-owner-sha256 "$lease"
./fpga qualify --all --capacity-owner-sha256 "$lease"
```

A board target normally gets a new named build attempt. To explicitly qualify a retained named implementation instead, use `--target ID --build-manifest /absolute/path/build-manifest.json` with the same capacity option. The source scope, recipe, toolchain pins, implementation stages, report digests, recomputed timing/resource acceptance and device identity must still match. Older legacy builds without the required named evidence do not qualify. Simulation targets perform their behavioral checks without a board build.

Every check executes afresh; a failed build does not suppress independent behavioral checks, and a failed check or target does not suppress later checks or targets (subject to capacity). The final matrix is retained at `build/qualification-matrices/software/<attempt>/matrix.json`. Individual `build/qualification/<board>/<attempt>/qualification.json` records contain the source inventory/digest, recipe, exact build/bitstream evidence, native/HDL check IDs and evidence hashes, and pending physical requirements. A failed or incomplete software gate returns 1. Physical pending is normal here and does not change the software-only exit status. An empty board behavioral list is `not-applicable`, not a behavioral pass; an empty simulation check list is a failure. Unknown check IDs fail closed. Check-specific evidence schemas are mandatory at execution and reuse: native invocation must match the exact registered command, and the verbose transcript must prove every registered method completed successfully exactly once (no missing, extra, duplicate, skipped, or unfinished tests); the summary count and verdict must agree. The explicit method identities in `qualification_checks.py` must be reviewed and updated with changes to the registered suites; exact HDL metrics must match both execution and verifier transcripts; UART HDL requires both capture manifests, both final PNGs, and pixel metrics recomputed from the retained images. Failure transcripts, missing fields, inconsistent metrics and changed files fail closed. The configured Python environment must include Pillow.

| Check | Scope |
|---|---|
| `blink-native` | Blink counter and repeated half-period transitions |
| `led-chaser-native` | LED mapping, direction wrap, speed, pause and display scan |
| `uart-echo-native` | Actual echo transport, repeated bytes and serial framing |
| `mouse-demo-native` | PS/2 timing, coordinate clamping and cursor rendering |
| `kitchen-sink-native` | Chaser, echo, mouse, test pattern and pixel-clock component suites |
| `fault-reporter-native` | First-write retention and hexadecimal display scanning |
| `vga-test-bars-native` | Native pattern geometry, color and sync tests across all four VGA patterns |
| `vga-compiler-elaboration` | Compiler elaboration of every VGA pattern consumer |
| `vga-pixel-clock-native` | Integer MMCM ratio and clock limit checks |
| `raster-runtime-font-native` | Runtime font and RAM publication controller tests |
| `raster-runtime-scene-native` | Reload acknowledgment and staged scene loading tests |
| `raster-runtime-exact-hdl` | Exact scene replacement/ownership/pixel regression with cold font publication and unchanged font storage |
| `uart-text-hdl-capture` | Stimulated and no-UART 1080p HDL captures with frame count, dimensions and changed pixels; not a pixel-exact text comparison |

The six peripheral recipes declare target-specific native checks. Blink and LED chaser exercise production counter boundaries using seeded simulation state; UART echo exercises the actual echo block with serial framing at its production divisor. Mouse, fault reporter and kitchen sink reuse their registered component suites. Kitchen sink component tests are not a full integrated HDL simulation. Physical qualification remains separately required. Do not confuse exact scene replacement HDL with exact hot font replacement HDL. The earlier separately qualified hot font evidence is historical, not a new result.

## Physical qualification

Only after successful software qualification from clean recorded sources, obtain explicit operator permission for the exact volatile loads, stimuli, observation, maximum session duration and final state. Create a JSON plan outside the tracked source tree. The operator must review the exact hashes, intended test IDs and board adapter serial; the plan itself is not permission. No automatic JTAG, UART, VGA, camera, reset or flash action is performed by `qualify`.

```json
{
  "schema": 1,
  "operator": "operator identifier",
  "serial": "actual FTDI adapter serial",
  "seconds": 120,
  "leave_volatile_running": true,
  "items": [
    {
      "qualification": "/absolute/path/to/qualification.json",
      "qualification_sha256": "actual SHA-256 of qualification.json",
      "bitstream_sha256": "actual SHA-256 of the authorized bitstream",
      "tests": ["blink-visible"],
      "uart_port": null,
      "firmware_review": {
        "target": "fpgatool/blink",
        "qualification_sha256": "same qualification SHA-256",
        "build_manifest_sha256": "build.manifest.sha256 from verified qualification",
        "build_input_sha256": "build.source.input_sha256 from verified qualification",
        "recipe_sha256": "recipe_sha256 from verified qualification",
        "bitstream_sha256": "same authorized bitstream SHA-256",
        "permitted_effects": "volatile-only; no flash writes or erases",
        "reviewer": "actual firmware reviewer",
        "reviewed_at": "actual ISO 8601 time with timezone",
        "observation": "actual review findings about boot, dependencies and physical effects"
      }
    }
  ]
}
```

The plan must contain all authorization fields shown above, including a nonblank operator, a valid FTDI serial, an integer duration of 1–600 seconds, explicit permission to leave the volatile image running, and 1–16 distinct board targets. Execution and promotion use the same plan and target authorization validators. The exact submitted JSON bytes are retained as `authorization.json` in the physical attempt directory, with a file identity and SHA-256 bound to the session. For UART echo and kitchen sink supply the actual UART device path and matching FTDI serial. The UART assertion requires a uniquely matching FTDI USB adapter and sends exactly `ANANA!` at 115200 8-N-1, then compares the received bytes, including rejection of extra bytes during the bounded read. If adapter enumeration cannot identify that exact device, stop; do not guess another port.

```sh
./fpga qualify-physical --plan /absolute/path/to/authorized-plan.json --authorize-physical --confirm-firmware-review --interactive
```

A target name or entry path is not a safety approval. Before confirming the firmware review, inspect the exact build source closure (including transitive hardware, board, preparation, compiler and generated design inputs), actual implementation and artifact. Explicitly approve only the corresponding `REVIEW_EFFECTS` value in `qualification_physical.py`. Raster permits only the separately authorized conditional quad-enable register effect in addition to volatile loading; UART echo permits its bounded UART stimulus. If changed firmware can perform additional physical effects, do not approve it for this runner. The review record binds the qualification digest, manifest digest, build input digest, recipe digest and bitstream digest. Any changed identity requires renewed review; the record is revalidated immediately before loading and at promotion. This is a human approval mechanism, not an automated proof that a firmware has no unsafe effects. No approval is generated automatically.

All items are preflighted before any physical action. Use [APPLEPIE FPGA checkout](applepie-lease.md) before running the batch. The same checkout and shared atomic `basys3.lock` cover the entire batch. The broker admits separate programmer and capture operations for a camera batch, since it admits only one operation at a time. Other batches hold one broker operation through detection, volatile loading, stimulus, and observation. The timezone-aware session start is recorded upon lease acquisition, the authorized monotonic deadline is enforced during execution, and a session exceeding its authorized wall-clock duration cannot pass. Promotion verifies the retained authorization bytes and digest, session/attempt identity, operator, duration, target bindings, and start/finish timestamps. The runner snapshots and hashes the exact bitstream, detects the selected adapter's XC7A35T, checks configuration DONE, and logs both transcripts. A completed load records the retained snapshot identity as `programmed_bitstream`. Promotion rechecks the snapshot bytes, authorized SHA-256, device header and IDCODE, detection transcript, configuration DONE status and authorized FTDI serial using the same semantic validators as execution; hashes alone are insufficient. Older physical records missing this snapshot identity cannot establish a pass under this contract. Initial board state is unknown unless independently established; the final authorized volatile configuration is left running and recorded. On failure the record explicitly preserves uncertainty. Do not break a stale lease. This is cooperative locking with the other documented board users, not protection against unrelated processes.

Manual and VGA tests require an interactive terminal. Observe the actual board/monitor and enter a JSON line such as `{"verdict":"passed","observation":"LD0 alternated approximately once per second, with all other LEDs and segments dark."}` only when that is what was observed. A timeout, omitted response, or unattended manual test is pending, never a pass. The operator identity, observed time, actual observation, test ID, exact bitstream SHA-256 and selected device are retained. Execution and promotion require the same exact attestation fields, matching nonblank operator and observation strings, a valid verdict, and a timezone-aware observation time within the authorized session. Older physical records missing the retained authorization or bounded session timestamps cannot establish a pass; repeat qualification rather than fabricating missing evidence. Unattended human-only items are not loaded. Each session has a new `build/physical-qualification/basys3/<attempt>/physical.json`; exit 0 means every declared physical test passed, 1 means failed, and 2 means pending requirements remain. A later session is separate and cannot silently inherit a prior observation.

For OpenXC7 Blink, explicitly authorize `blink-led-alternation` and add a
`board_camera` object to that plan item. For the tested framing, its value is
`{"role":"board","size":[1920,1080],"ld0_region":[1715,875,1760,921],"reference_region":[1638,183,1671,215]}`.
Review both regions against the current framing before approving the plan.
Coordinates use left, top, exclusive right, and exclusive bottom in image
pixels. The reference patch must contain a steady illuminated indicator.
APPLEPIE must allow automation for the mapped Board camera.

The runner retains six to eight verified JPEGs and their receipts after the
programmer reports DONE. It binds them to the bitstream and load log and
recomputes the alternating states at promotion. Allow time for repeated
captures and the separately observed cadence and dark indicators. The
camera-only command runs unattended and leaves the human test pending.

Raster startup can conditionally set the QSPI configuration register quad-enable bit even during a read-only asset boot. To load this firmware, separately authorize that effect using `--authorize-flash-register` and add the following exact `flash_register_authorization` object to the raster plan item: `{"kind":"conditional-flash-register-write","register":"configuration","mask":"0x02","effect":"set quad enable if clear; preserve other configuration/status bits","final_state":"quad enable may remain set; no asset or configuration-image writes or erases"}`. This is not permission for asset writes. Actual register state is not independently read back by this runner.

The runner deliberately has **no asset flash-writing or erase adapter**. It rejects plans containing a destructive test before board access, even if the user supplies `--authorize-physical`. The raster live-asset replacement test requires a separately authorized concrete address/content/erase/restoration plan and the existing supervised flash workflow. Its result remains pending in the volatile runner, but can be separately recorded from an actual supervised session as described below; historical results are not imported as fresh attestations. A recipe's maximum flash extent is not permission. Adding a new destructive adapter or write-capable target requires separate review and explicit authorization; do not broaden the volatile allowlist to bypass this requirement.

## Record an externally supervised destructive test

The recorder does not acquire a board lease, program, send commands, or authorize a test retrospectively. Obtain explicit operator authorization **before** executing the existing supervised workflow, hold the shared Basys 3 lease throughout, collect actual readbacks and human observations, and retain the original command transcripts and readback bytes. Record the structured evidence after the session. Do not invent missing evidence. The structured JSON files are normalized summaries of the actual retained evidence, not replacements for that evidence. The local operator explicitly confirms the provenance; this is not a signed remote attestation service.

Create a private evidence directory. All file references in the report are `{"path":"relative/file.json","bytes":123,"sha256":"actual lowercase SHA-256"}`; files must be regular, nonempty, distinct, and inside that directory. Use actual values, not the placeholders below. The recorder copies them into a new immutable attempt and revalidates them. Keep original raw hardware logs/readback bytes with the supervised session for independent review.

Prior authorization (`authorization.json`, retained before execution) has these exact keys:

| Field | Required value |
|---|---|
| `schema`, `target`, `test` | `1`, named board target, declared destructive test ID |
| `qualification_sha256`, `bitstream_sha256` | Exact successful clean-source software qualification and artifact hashes |
| `device` | `{"idcode":"0x0362d093","part":"xc7a35tcpg236-1","ftdi_serial":"actual serial","mode":"volatile-sram"}` |
| `operator`, `lease_id` | Actual consenting operator and shared lease identity |
| `authorized_at`, `expires_at` | Prior consent time and deadline, ISO 8601 with timezone, at most 3600 seconds apart |
| `firmware_review` | Exact firmware approval object described above; review boot effects and the separately supervised write scope |
| `operations` | Ordered concrete operations, not a maximum recipe extent; each `{"sequence":1,"kind":"flash-write","start":2359296,"length":16,"payload_sha256":"actual payload hash","effect":"actual purpose"}`; erase requires null payload and a recipe permitting erase |
| `initial_state`, `expected_final_state` | Specific initial state and agreed restoration/final state, including any intentional persistent changes |

The execution `report.json` has exactly `schema`, `authorization_sha256` (hash of prior authorization file), `qualification_sha256`, `bitstream_sha256`, `device`, `operator`, `lease_id`, `started_at`, `finished_at`, `operations`, `initial_state`, `final_state`, `restored` (boolean), `attestations`, `evidence`, `verdict` (`passed` or `failed`). Every actual operation must match its authorized sequence, range, payload identity and effect, plus `status` and a distinct `evidence` file identity. Passing requires all operations to pass and the authorized final state to be reached. Each attestation contains `phase`, `operator`, `observed_at`, `observation`, and `verdict`; raster requires four ordered actual human observations (`scene-replaced`, `scene-restored`, `font-replaced`, `font-restored`) within the execution window. Other declared destructive tests require an `observed` attestation.

The `evidence` object contains exactly seven file identities:

| Role | Structured JSON contents |
|---|---|
| `authorization` | The exact prior authorization object |
| `lease` | `lease_id`, `operator`, `device`, `acquired_at`, `released_at`, covering the full execution |
| `device` | `device`, `bitstream_sha256`, `configuration_done: true` |
| `execution` | `operations`, `verdict`, `initial_state`, `final_state`, `restored`, matching the report |
| `initial-readback`, `final-readback` | For raster: `assets: {scene: file identity, font: file identity}`, `index: file identity`, `expected_index: file identity`; reference the actual retained binary files, including each entire 65,536-byte index. Passing requires original asset bytes restored and both actual index digests equal the independently expected index digests. The recorder also reconstructs the final index from the original index bytes and authorized concrete writes/erases and rejects any other changes |
| `operator-observations` | Exact ordered attestation array |

Each operation evidence file is a JSON object with exactly `operation` (the authorized operation object), `status` (actual result), `log` (file identity of its distinct raw execution transcript), and `payload` (file identity of the actual bytes written, or null for erase). The recorder verifies and copies the raw transcripts, payloads and readback files, checks each write payload length and hash, and rechecks these files at promotion. These must come from the actual supervised workflow, not merely a copy of the authorized plan. The operator confirmation asserts that the evidence is genuine, including that actual addresses/payloads, readbacks and retained original evidence match these summaries. A failed completed session can be recorded but not promoted. A session interrupted before all required evidence exists cannot be recorded as a completed test; retain its raw failure evidence separately. The recorder cannot independently authenticate a human signature, read the hardware, or prove historical lease ownership from these records.

```sh
./fpga qualify-record-external --record /absolute/path/qualification.json \
  --report /absolute/path/report.json --confirm-supervised-evidence
```

The new `build/external-physical-qualification/basys3/<attempt>/external.json` can be combined with the exact same qualification's separate nondestructive session during promotion. No implicit merging or inheritance of observations occurs. Duplicate destructive records are rejected. All declared tests must independently pass for a complete physical baseline. Combined sessions must identify the same FPGA part, IDCODE, configuration mode and FTDI serial; a different device is rejected, even if each session separately passes. Native records missing complete verbose method evidence must be requalified, not retroactively supplemented.

## Compact baseline records

Explicitly promote a successful clean-checkout qualification (optionally with the exact corresponding physical session):

```sh
./fpga qualify-promote --record /absolute/path/qualification.json
./fpga qualify-promote --record /absolute/path/qualification.json --physical-record /absolute/path/physical.json
./fpga qualify-promote --record /absolute/path/qualification.json --physical-record /absolute/path/physical.json --external-record /absolute/path/external.json
```

The output is a new `baselines/<qualification-attempt>.json` alongside the recipe, for review and version control. Promotion requires reconstructible clean source, unchanged evidence and exact recipe hashes. It records source commit and input digest, recipe path and hash, immutable build manifest and bitstream identity, implementation metrics and report hashes, native/HDL results and log hashes, and separate physical evidence/status. A partial physical session can be promoted as pending, not passed. Failed physical evidence is not promoted. Commit the compact JSON, not the large logs, bitstreams, simulation caches, device snapshots or other generated outputs. Protect referenced artifacts under the [storage policy](storage-retention.md); baseline digests identify evidence, not a substitute for retaining it. These are local reproducibility records, not cryptographically signed assertions against a malicious operator or checkout.

Historical records have a distinct `record_kind: historical` and are never input to qualification or promotion. See the existing raster closeout for original observations and limitations. A historical baseline is not evidence of a fresh named build or current board state.

### UART evidence and observation deadlines

UART echo evidence must contain exactly `assertion`, `sent_hex`, `received_hex`, `baud`, and `format`. Execution and promotion share the same validator: the assertion must be `uart-echo`, the baud rate must be the integer `115200`, the framing must be `8-N-1`, and the transmitted and received bytes must both equal the prescribed `ANANA!` stimulus for a pass. Missing fields, contradictory settings, malformed payloads, extra bytes, and mismatched adapter verdicts cannot establish a pass.

Within the original authorized session duration, the runner reserves the lesser of two seconds or one quarter of the duration for cleanup and durable record finalization. Hardware operations and human observation use the earlier work deadline. If an observation times out, its result remains pending; subsequent unattempted tests also remain pending when the work window is exhausted. The session returns exit code 2 when pending tests remain and no failure occurred. Hardware authorization is never extended, and exceeding the original session deadline is still a failure.
