# Six peripheral targets — qualification record

Task #11 rerun on December 4, 2026 UTC. The six named builds and behavioral
checks passed from clean source revision `b491042c77ecfd7ba76a4ffc83b1a213b93e5b54`. All six
configurations target the Basys 3 XC7A35T (`xc7a35tcpg236-1`, IDCODE
`0x0362d093`). The recipes resolve to `boards/basys3/pins.xdc`, including
the 100 MHz input at W5 and the package pins for each design's peripherals.
The resolved options, pinned toolchain, and XDC identity are retained with
each build manifest.

## Implementation and behavioral gates

| Target (`fpgatool/`) | Synthesis | Required → routed clocks (MHz) | LUTs / FFs | Routed pins | Native tests |
|---|---|---|---:|---:|---:|
| blink | auto-pipelined | board 100.0 → 247.10 | 11/33 | 29 | 1 |
| led-chaser | auto-pipelined | board 100.0 → 144.36 | 251/215 | 50 | 2 |
| uart-echo | auto-pipelined | board 100.0 → 181.95 | 67/68 | 31 | 1 |
| mouse-demo | auto-pipelined | board 100.0 → 163.21 | 293/148 | 17 | 6 |
| kitchen-sink-demo | auto-pipelined | board 100.0 → 179.24, pixel 148.5 → 166.44 | 780/543 | 68 | 25 |
| fault-reporter-demo | explicit-registers | board 100.0 → 258.67 | 27/99 | 34 | 2 |

All six used the pinned-default OpenXC7 timing model and seed 1. The implementation
gates accepted every required clock and found zero modeled hold
violations. No seed sweep was needed. None of the mapped designs used BRAM
or DSP blocks. The supplemental audit matched every routed port's direction
and I/O site to the declared interface, XDC, and the pinned Project X-Ray
package map. The audit transcript is
`task11/pin-review.jsonl`, SHA-256
`6e8382c8e1a8f1d9f10a8b1d0e61aad014841c37c61765c22285c09607e152be`.
Fault reporter exports five button inputs from the shared board
module. Its application consumes BTNC. The reviewed routed tops contain
only the documented peripheral pins.

Blink and UART echo preserve their existing automatic synthesis recipes.
The automatic flow also produced passing LED chaser, Mouse and Kitchen
sink builds. The historical fault-reporter synthesis log specifies
`--comb`, which the fault reporter recipe declares as `explicit-registers`.
Mouse produces 640×480 video at a 25 MHz pixel enable within its 100 MHz
domain. Kitchen sink drives the chaser and echo at 100 MHz and uses a
100 → 135 → 148.5 MHz MMCM chain for 1080p video and PS/2. The synthesis
sweep retained the cursor's two-stage pipeline.

The first Blink attempt routed and packed but failed provenance after a
qualification adapter commit landed during the build. The stable checkout
rerun supersedes that attempt. Its accepted record below identifies a
fresh bitstream. The historical November checklist describes earlier
behavior without identifying these fresh artifacts.

The six clean qualification runs completed 37 native test invocations
across 28 distinct tests. Kitchen sink uses component checks for the
chaser, UART, mouse, VGA, and clock generation. Its full-board behavior is
covered by the physical procedure. The full `./fpga test` run executed 448
Python tests with five macOS-only skips and passed all 12 Node tests. The
eight-test Darwin compression suite passed on the host, including those
five cases. The focused host qualification, recipe, and broker suites
also passed (34, 13, and 33 tests respectively).

## Board procedure

The six target recipes carry the instructions and expected observations that
`qualify-physical` displays. Prepare the Basys 3 USB-JTAG/UART connection, VGA
monitor and a compatible three-button USB mouse on the board's HID port.
Review the exact successful build and qualification evidence and obtain the
operator's approval for the selected part, FTDI serial, hashes, effects, time
window and final volatile image. Use the [authorization plan schema](../../tools/fpgatool/docs/qualification.md)
and [APPLEPIE checkout](../../tools/fpgatool/docs/applepie-lease.md). The
physical runner acquires the shared `basys3.lock` and holds an APPLEPIE
operation through programming, stimulus and observation. These six designs
use volatile configuration only. Record the initial board state, the
operator's actual observations and the agreed final state.

| Target | Observe during the authorized session |
|---|---|
| Blink | Watch multiple complete LD0 cycles (about 0.5 seconds on and 0.5 seconds off). Confirm the other LEDs and seven-segment display remain dark. |
| LED chaser | Start with all switches off. Observe movement of one LED and one segment. Flip each switch on and off and observe the corresponding LED and segment pair. Left and right select opposite directions. Up and down change the normal 100 ms step to about 50 and 200 ms while held. Hold center to pause and release to resume. |
| UART echo | The runner verifies the UART device belongs to the authorized JTAG adapter. It sends six bytes, `ANANA!`, at 115200 baud, 8-N-1, and requires precisely the same six bytes back. |
| Mouse demo | Confirm 640×480 with a black background and a white cursor at rest. Move in both axes to each edge. Hold left, middle and right separately to check red, green and blue, then release each to recover white. |
| Kitchen sink | The runner performs the same automatic UART check. Confirm the chaser controls, the stable 1920×1080 color bars and geometry markers, and the same edge movement and button colors as Mouse demo. Keep the VGA image in view while exercising the board controls. |
| Fault reporter | Observe the dark display after fresh configuration without pressing center. Set SW15–SW0 to `0xABCD`, then press and release center. Check all four digits and inactive decimal points. Set `0x1234` and press center again. Confirm the original code persists. |

The automatic UART assertions retain the transmitted and received bytes.
The operator exercises the front-panel controls and observes live VGA output.
The current Blink recipe runs a bounded LD0 alternation assertion using
authorized APPLEPIE Board camera captures under the load's shared checkout
and board reservation. It retains human checks for the approximately 1 Hz
cadence and for the dark user LEDs and display. Use the current framing to
review the camera regions before authorizing a new attempt. [Camera authorization and evidence](../../tools/fpgatool/docs/qualification.md#physical-qualification)

## Exact retained artifacts

Paths are relative to `tools/fpgatool/build/` in Task #11 worktree
`yardmaster-abc-company--38bca9c3d25fc2a1`. Preserve these build and
qualification directories, their matching software matrix records, and
the audit and test transcripts under `task11/`. The artifact digests are
full-file SHA-256. The configuration hashes cover the Xilinx .bit header’s
2,192,012-byte data field (tag `e`). Preserve the original outputs until
a fresh build reproduces the recorded payload. Each manifest identifies the pinned toolchain, mapping
and routing reports, final configuration and exact bitstream. The
qualification records identify and validate the native transcripts.

| Target | Bitstream SHA-256 | Configuration payload SHA-256 | Physical status |
|---|---|---|---|
| uart-echo | `a41da56e7c9c6a6bd902897187294eb3bf041125f20b22aead34c990dd4d036c` | `cd318f96d7105e5349fcf3d5241bfc9c96ffda7e1f07c453e649b897764c97f8` | Passed on Basys 3 |
| led-chaser | `f7642ef6dabe34776b7fd1eb0677c1088b996505f3643c0601538ad6699a8ebd` | `dbd38ba06dde4e7dac6e3a79d6d1e8d11fe735a1cb7aaad4cdc2f6cb8c1754c5` | Passed on Basys 3 |
| mouse-demo | `9b4b02451683fc6f305bab131587cc55a6a2b2d7c9cadee2ae76376c55f30a2a` | `ac8ea5a93c22dc483cba987bcaae415bc352109557749da19656862fc5bfdd9c` | Failed visible cursor-edge check |
| kitchen-sink-demo | `03752365dca62ae3901bee401d43035063c772e9cc160889c622e3f0aa08b415` | `d80f60c8d79f8eeccd506244c1c469a42765b593b175a77321c42e37399c22b7` | Passed on Basys 3 |
| fault-reporter-demo | `527df2f344983cd36a57cd780e625e0fba750c569b6051e813aafd7a15a14053` | `f9823e09a8dfb7da1d26baa2c2c12480a24cd1bff351215828342219e0a7c9dc` | Passed on Basys 3 |
| blink | `31267f3e3e9a7514882ccff407d710670f354170168c6d33308eadfa727c546f` | `724d179364c7d46c8369b8bb82f163c68a5315dbf96307c9e67b6ad98e82039e` | Passed on Basys 3 |

- `uart-echo` build `basys3/fpgatool_uart_echo_20261204_044324_3e295a3e33714d3289f9ba38d4e3dd75/build-manifest.json`
  and software qualification `qualification/basys3/fpgatool_uart_echo_20261204_044324_ddbc81921c34454b83667bf97f00386a/qualification.json`.
- `led-chaser` build `basys3/fpgatool_led_chaser_20261204_043916_e46a816249984757856dcf75c3fef328/build-manifest.json`
  and software qualification `qualification/basys3/fpgatool_led_chaser_20261204_043915_5a19256c112940d0acda20b185da4449/qualification.json`.
- `mouse-demo` build `basys3/fpgatool_mouse_demo_20261204_044639_cd67b96cba1a4a029b682f51000ff556/build-manifest.json`
  and software qualification `qualification/basys3/fpgatool_mouse_demo_20261204_044639_3c1ce90215d8439cb6194ba9882a78d6/qualification.json`.
- `kitchen-sink-demo` build `basys3/fpgatool_kitchen_sink_demo_20261204_045100_47cab101e0d44bc4b1149dbd8a2aeaa1/build-manifest.json`
  and software qualification `qualification/basys3/fpgatool_kitchen_sink_demo_20261204_045059_6caa62165c274331adecf1ae7b72ab54/qualification.json`.
- `fault-reporter-demo` build `basys3/fpgatool_fault_reporter_demo_20261204_050017_989ad1d2f29c483fbe48746b9991e92c/build-manifest.json`
  and software qualification `qualification/basys3/fpgatool_fault_reporter_demo_20261204_050017_398be63fcf224088bef562b8e95bae8d/qualification.json`.
- `blink` build `basys3/fpgatool_blink_20261204_050937_88c82535f52047af870ac82767091684/build-manifest.json`
  and software qualification `qualification/basys3/fpgatool_blink_20261204_050937_087a283ef3eb4b4e837825c3ebe7b8c3/qualification.json`.

The shared build capacity lease was reconciled and released. It admitted
a 5 GB peak and 3 GB retained growth. The final inclusive charge was
68,640,382,976 bytes, up 998,400,000 bytes. Host free space at release was
70,271,918,080 bytes. The exact inventory and reservation are retained
in `task11/capacity.json` and `task11/capacity-inventory.tsv`.

## Physical disposition

The approval request identified the exact artifacts, UART port, stimulus,
and final SRAM state. ntfy accepted the original request as `FLv4KewGXMeE`.
The operator approved UART Echo only and enabled APPLEPIE after the broker
authorization request (`kX4rPkdcPitu`).

UART Echo passed on December 4, 2026 from 14:52:20.560518 to
14:52:25.899161 UTC, within its 60-second authorization. The shared APPLEPIE
operation and `basys3.lock` covered device detection, the volatile load and
the UART assertion. Detection verified XC7A35T IDCODE `0x0362d093` on adapter
`210183735787`, and the programmer reported configuration DONE. The runner
sent and received exactly `414e414e4121` (`ANANA!`) at 115200 baud, 8-N-1.
The initial SRAM configuration was unknown. As approved, the tested UART
Echo image was left running in SRAM. APPLEPIE accepted check-in and the
shared board lock was released.

Preserve `physical-qualification/basys3/batch_20261204_145220_9ad726ba2ee74370adde286c9a5d1d12/`
with the UART Echo build and software qualification. Its `physical.json`
SHA-256 is `aed3e6c2f09ba425e4f79dd66504ed2efe19c74d395a2086b1a2e4f21bd14a61`.
The runner retained the authorization, programmed snapshot and device
transcripts in that directory. [Promoted UART Echo baseline](../../tools/fpgatool/targets/uart-echo/baselines/fpgatool_uart_echo_20261204_044324_ddbc81921c34454b83667bf97f00386a.json)

### Interactive qualification

The operator approved the 540-second plan on adapter `210183735787`. At
the start the operator saw a blank VGA screen and LD0 and LD5 illuminated.
They connected the mouse for the VGA checks. The programmer identified the
XC7A35T and confirmed configuration DONE for each load. Both sessions used
the shared APPLEPIE operation and `basys3.lock`.

| Target | Observed result |
|---|---|
| LED Chaser | The operator confirmed the moving LED and segment, all 16 switch checks, direction, speed, and center pause/resume. [Promoted baseline](../../tools/fpgatool/targets/led-chaser/baselines/fpgatool_led_chaser_20261204_043915_5a19256c112940d0acda20b185da4449.json) |
| Mouse Demo | Movement and buttons worked. The operator estimated the cursor center traveled two pixels beyond the visible right edge and one pixel beyond the visible top edge. The physical edge gate failed and the cause remains unverified. The native tests still pass coordinate clamping. |
| Kitchen Sink | The runner received all six `ANANA!` bytes in order at 115200 baud, 8-N-1. The operator confirmed the front-panel controls and reported the 1080p pattern and cursor checks appeared pixel-perfect, including at the edges. [Promoted baseline](../../tools/fpgatool/targets/kitchen-sink-demo/baselines/fpgatool_kitchen_sink_demo_20261204_045059_6caa62165c274331adecf1ae7b72ab54.json) |
| Fault Reporter | On the fresh authorized load, the operator confirmed startup blanking, the first `AbCd` capture, retention after the second `0x1234` input, and all decimal points off. [Promoted baseline](../../tools/fpgatool/targets/fault-reporter-demo/baselines/fpgatool_fault_reporter_demo_20261204_050017_398be63fcf224088bef562b8e95bae8d.json) |
| Blink | The operator confirmed LD0 blinked about once per second while the other user LEDs and seven-segment display stayed dark. [Promoted baseline](../../tools/fpgatool/targets/blink/baselines/fpgatool_blink_20261204_050937_087a283ef3eb4b4e837825c3ebe7b8c3.json) |

The first session ran from 20:13:12 to 20:22:10 UTC on December 4. The
window closed during Fault Reporter and left its verified SRAM image
running. The operator's first confirmation of blank startup and sticky
`AbCd` arrived after check-in. The operator authorized a fresh 240-second
session for Fault Reporter and Blink. That session ran from 20:24:48 to
20:27:22 UTC and recorded both passing observations within the window.
Blink remained running in SRAM as agreed. The broker accepted check-in
and released the shared board lock.

Preserve both exact-artifact session directories under
`physical-qualification/basys3/`:

| Session directory | `physical.json` SHA-256 |
|---|---|
| `batch_20261204_201312_d06ac2d53e3f498483fff3bf6c89e2ff` | `655b9988bd890420ff8f2023af184810511e8c77bb60b6361624f6bc7618da34` |
| `batch_20261204_202448_a4eac21835c2496ba94f0f5b68c8e311` | `acce9b31740d88b9077621a4fc400690728c253341a91ff849d0c050fd284367` |

### Blink camera cross-check

Immediately afterward, the operator authorized Board camera observation.
A separate APPLEPIE checkout took six verified 1920×1080 JPEGs while the
qualified Blink image was still running, then checked in. LD0 alternated
on and off across all six. The LD0 patch's mean 8-bit luminance was about
250 when lit and 110 when dark. A steady indicator stayed near 255 in
all six frames. The operator's live confirmation supplies the frequency
check for this baseline.

The promoted Blink record uses the recipe at its original build revision.
The later camera assertion was verified on retained frames and simulated
qualification sessions. A fresh current-recipe run requires a new build
record, an authorized load and camera scope.

Preserve `task11/blink-board-camera/` with the session. It contains the
original frames, capture receipts, measured image regions, and the state
measurements in `ld0-observation.json` (SHA-256
`9125292bc910fe43e5456b40b9fefe288ec44f9dc8a7cd91fabc4aa5251377f9`).
