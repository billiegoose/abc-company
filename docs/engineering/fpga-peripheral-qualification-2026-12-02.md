# Six peripheral targets — qualification status

Yardmaster task 11. These are candidate recipes, not promoted physical baselines.

| Target (fpgatool/) | Synthesis | Required clocks (MHz) | Native gate | Physical requirements |
|---|---|---|---|---|
| blink | automatic | board 100 | blink-native | LD0 cadence, other indicators dark |
| led-chaser | automatic | board 100 | led-chaser-native | LED and segment motion, all switches, direction, speed, pause |
| uart-echo | automatic | board 100 | uart-echo-native | exact bounded UART echo |
| mouse-demo | automatic | board 100 | mouse-demo-native | 640x480 monitor, mouse motion and click colors |
| kitchen-sink-demo | automatic | board 100, pixel 148.5 | kitchen-sink-native | exact UART echo, controls, 1080p pattern and mouse |
| fault-reporter-demo | explicit registers | board 100 | fault-reporter-native | initially blank display, first code sticky across later writes |

All start with the pinned-default OpenXC7 timing model and route seed 1. Historical `build/basys3/fault_reporter_demo/build.log` explicitly records `--comb`; the blink and UART recipes already used automatic pipelining. The remaining automatic choices are starting hypotheses, not recovered definitive build settings. The mouse-only video uses a pixel enable in its 100 MHz domain. The kitchen-sink design declares a separate 148.5 MHz domain derived from the board oscillator by two MMCM stages. The board profile and XDC are included in the named build's source identity. All recipes require device identity and zero modeled hold violations.

The historical November checklist records earlier physical success for five designs but does not identify these new artifacts. The fault reporter has retained historical implementation evidence, not a new physical qualification. Neither is accepted as fresh qualification.

## Host-only development verification

- 28 distinct native component tests passed against the existing patched native runtime, using explicit workspace import paths and the normal simulator scalar-type caching. This is a smoke test, not a retained pinned qualification invocation. Blink and chaser initialize simulator counters near production boundaries; UART drives actual serial pin values through the echo implementation at divisor 868. The kitchen-sink suite exercises components, not a whole-board HDL simulation.
- 30 host qualification contract tests passed, including the reviewed six-target allowlist, mandatory behavioral identities, and rejection of unsupported assertions and flash scopes.
- 13 recipe and 9 named dispatch tests passed. Dispatch tests use mocks, not new routed bitstreams.

## Outstanding gates

Fresh named builds, exact behavioral qualification records, final route acceptance and device/package checks are pending for every target. Start with the specified seed; if a route fails, retain the evidence and choose at most two additional explicitly documented seeds (2 and 3) after fresh capacity admission. Do not waive timing gates or substitute historical bitstreams.

The shared build-capacity lease is held by task 3; task 11 has requested coordination and must not remove it. Acquire and admit a new lease before setup downloads or expensive tests/builds. Run `./fpga qualify --target fpgatool/<name> --capacity-owner-sha256 <owner-digest>` for each target, preserving each attempt and its immutable manifest.

Once all eligible exact artifacts are available, review their firmware effects and obtain explicit operator authorization for a single bounded volatile physical batch with the actual FTDI serial and UART port, exact hashes, interactive observations and final state. The plan permits no flash operation or camera access. Record actual observations during the exclusive board session and promote only qualifying clean artifacts. Until then all six physical statuses are pending and there are no new definitive bitstream hashes to report.
