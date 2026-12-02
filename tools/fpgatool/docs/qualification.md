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

Every check executes afresh; a failed build does not suppress independent behavioral checks, and a failed check or target does not suppress later checks or targets (subject to capacity). The final matrix is retained at `build/qualification-matrices/software/<attempt>/matrix.json`. Individual `build/qualification/<board>/<attempt>/qualification.json` records contain the source inventory/digest, recipe, exact build/bitstream evidence, native/HDL check IDs and evidence hashes, and pending physical requirements. A failed or incomplete software gate returns 1. Physical pending is normal here and does not change the software-only exit status. An empty board behavioral list is `not-applicable`, not a behavioral pass; an empty simulation check list is a failure. Unknown check IDs fail closed.

| Check | Scope |
|---|---|
| `vga-test-bars-native` | Native pattern geometry, color and sync tests |
| `raster-runtime-font-native` | Runtime font and RAM publication controller tests |
| `raster-runtime-scene-native` | Reload acknowledgment and staged scene loading tests |
| `raster-runtime-exact-hdl` | Exact scene replacement/ownership/pixel regression with cold font publication and unchanged font storage |
| `uart-text-hdl-capture` | Stimulated and no-UART 1080p HDL captures with frame count, dimensions and changed pixels; not a pixel-exact text comparison |

Neither blink nor UART echo currently declares a native check; the UART text receiver is a different hardware implementation and must not be presented as proof of the echo demo. Do not confuse exact scene replacement HDL with exact hot font replacement HDL. The earlier separately qualified hot font evidence is historical, not a new result.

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
      "uart_port": null
    }
  ]
}
```

The plan can contain up to 16 distinct board targets and authorize at most 600 seconds. For UART echo supply the actual UART device path and matching FTDI serial. The UART assertion requires a uniquely matching FTDI USB adapter and sends exactly `ANANA!` at 115200 8-N-1, then compares the received bytes, including rejection of extra bytes during the bounded read. If adapter enumeration cannot identify that exact device, stop; do not guess another port.

```sh
./fpga qualify-physical --plan /absolute/path/to/authorized-plan.json --authorize-physical --interactive
```

All items are preflighted before any physical action. The shared atomic `basys3.lock` is held for the whole batch, including detect, volatile loading, stimulus, and human observation. The runner snapshots and hashes the exact bitstream, detects the selected adapter's XC7A35T, checks configuration DONE, and logs both transcripts. Initial board state is unknown unless independently established; the final authorized volatile configuration is left running and recorded. On failure the record explicitly preserves uncertainty. Do not break a stale lease. This is cooperative locking with the other documented board users, not protection against unrelated processes.

Manual and VGA tests require an interactive terminal. Observe the actual board/monitor and enter a JSON line such as `{"verdict":"passed","observation":"LD0 alternated approximately once per second, with all other LEDs and segments dark."}` only when that is what was observed. A timeout, omitted response, or unattended manual test is pending, never a pass. The operator identity, observed time, actual observation, test ID, exact bitstream SHA-256 and selected device are retained. No camera is used. Unattended human-only items are not loaded. Each session has a new `build/physical-qualification/basys3/<attempt>/physical.json`; exit 0 means every declared physical test passed, 1 means failed, and 2 means pending requirements remain. A later session is separate and cannot silently inherit a prior observation.

Raster startup can conditionally set the QSPI configuration register quad-enable bit even during a read-only asset boot. To load this firmware, separately authorize that effect using `--authorize-flash-register` and add the following exact `flash_register_authorization` object to the raster plan item: `{"kind":"conditional-flash-register-write","register":"configuration","mask":"0x02","effect":"set quad enable if clear; preserve other configuration/status bits","final_state":"quad enable may remain set; no asset or configuration-image writes or erases"}`. This is not permission for asset writes. Actual register state is not independently read back by this runner.

The runner deliberately has **no asset flash-writing or erase adapter**. It rejects plans containing a destructive test before board access, even if the user supplies `--authorize-physical`. The raster live-asset replacement test requires a separately authorized concrete address/content/erase/restoration plan and the existing supervised flash workflow. Its result remains pending in this volatile runner; historical physical results are not imported as fresh attestations. A recipe's maximum flash extent is not permission. Adding a new destructive adapter or write-capable target requires separate review and explicit authorization; do not broaden the volatile allowlist to bypass this requirement.

## Compact baseline records

Explicitly promote a successful clean-checkout qualification (optionally with the exact corresponding physical session):

```sh
./fpga qualify-promote --record /absolute/path/qualification.json
./fpga qualify-promote --record /absolute/path/qualification.json --physical-record /absolute/path/physical.json
```

The output is a new `baselines/<qualification-attempt>.json` alongside the recipe, for review and version control. Promotion requires reconstructible clean source, unchanged evidence and exact recipe hashes. It records source commit and input digest, recipe path and hash, immutable build manifest and bitstream identity, implementation metrics and report hashes, native/HDL results and log hashes, and separate physical evidence/status. A partial physical session can be promoted as pending, not passed. Failed physical evidence is not promoted. Commit the compact JSON, not the large logs, bitstreams, simulation caches, device snapshots or other generated outputs. Protect referenced artifacts under the [storage policy](storage-retention.md); baseline digests identify evidence, not a substitute for retaining it. These are local reproducibility records, not cryptographically signed assertions against a malicious operator or checkout.

Historical records have a distinct `record_kind: historical` and are never input to qualification or promotion. See the existing raster closeout for original observations and limitations. A historical baseline is not evidence of a fresh named build or current board state.
