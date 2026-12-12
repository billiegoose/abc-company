# Task #86: one coordinated human FPGA session

This is the single remaining human-session checklist from task #85. All 21 software targets and seven applicable automated physical assertions must be verified in the qualification matrix before starting. The 16 observations below cover 14 board targets. UART text capture has no physical test. Do not rebuild targets while the operator is waiting.

Protected evidence root: `/Users/billie/.local/share/abc-company/fpga/evidence/nix/task85-bd62bf1`. Verify `inventory.json` SHA-256 against the task #85 report, then stream-check every listed file’s size and SHA-256. Verify each selected bitstream and software record again immediately before use. Use protected paths; original worktree paths in historical records are provenance.

## Session admission and fixtures

Obtain the actual task #86 T3 thread link using the documented CLI. Follow the root and fpgatool AGENTS notification procedure: request participation in that thread, publish one concise ntfy notification with its actual link, and wait for the operator’s response. Announce one transition at a time and record the response before proceeding. A still image or command acknowledgement cannot establish temporal continuity.

Reconfirm APPLEPIE authorization and exclusive checkout for that session; identify Basys 3 FTDI serial `210183735787` and the actual matching UART (task #85 used `/dev/cu.usbserial-2101837357871`). Respect bounded operations and FIFO handoff. Camera authorization is separate and optional. Establish the initial SRAM configuration only when independently known; agree on the final SRAM image, flash assets, registers and restoration plan. If backup/allocation work needs capacity and board leases, acquire capacity first.

Have the Basys 3 switches/buttons, a monitor supporting all four VGA modes and 1080p60, and a compatible three-button USB mouse on the board HID port. The PIC24 supplies the internal PS/2 interface. Prepare the pinned SOJ v2 bridge, host programmer and UART environment before asking the operator to wait.

Use each item’s qualified source root. Copy its archived qualification directory into a mutable task #86 session directory, preserving the attempt-directory basename, then use that copy with the matching source root’s `./fpga qualify-physical` and `qualify-observe` commands. Keep archived originals unchanged. Both source roots have a verified standalone host runtime and pass `./fpga targets --check`.

## Exact bitstreams and observations

- [ ] **examples/blink / blink-visible**

  Qualified source: `/Users/billie/.local/share/abc-company/fpga/evidence/nix/task85-qualified-sources/2d4ff3a`

  Qualification to copy: `/Users/billie/.local/share/abc-company/fpga/evidence/nix/task85-bd62bf1/qualification/examples_blink_20261212_034644_eb8d07c747d3406bb7a4d3e93ff96cbb/qualification.json`

  Bitstream: `/Users/billie/.local/share/abc-company/fpga/evidence/nix/task85-bd62bf1/builds/examples_blink_20261212_034646_f5f640a6b7864ff5bfa9c8fb5d035843/blink.bit`

  SHA-256: `f3b0bd1133595ee1883c925487a25003e424cac3505ab6c59d99c1b9911f6de5`

  Action: Observe LD0 cadence over several complete cycles and inspect the other user LEDs and seven-segment display.

  Accept: Approximately one full cycle per second and all other user LEDs and segments dark.

- [ ] **examples/blink-vivado / blink-visible**

  Qualified source: `/Users/billie/.local/share/abc-company/fpga/evidence/nix/task85-qualified-sources/bd62bf1`

  Qualification to copy: `/Users/billie/.local/share/abc-company/fpga/evidence/nix/task85-bd62bf1/qualification/examples_blink_vivado_20261212_055352_d4d4835b3f5b47a8bd333599c381cc53/qualification.json`

  Bitstream: `/Users/billie/.local/share/abc-company/fpga/evidence/nix/task85-bd62bf1/builds/examples_blink_vivado_20261212_055354_7a8c1007144f4822810cac2967e19b2d/blink.bit`

  SHA-256: `d5b2cc60b26d5238ed98638d794985085a2b1a5e6a47633568309ee0e52e7ed6`

  Action: Observe LD0 cadence over several complete cycles and inspect the other user LEDs and seven-segment display.

  Accept: Approximately one full cycle per second and all other user LEDs and segments dark.

- [ ] **examples/vga-1080p-bars / monitor-pattern**

  Qualified source: `/Users/billie/.local/share/abc-company/fpga/evidence/nix/task85-qualified-sources/2d4ff3a`

  Qualification to copy: `/Users/billie/.local/share/abc-company/fpga/evidence/nix/task85-bd62bf1/qualification/examples_vga_1080p_bars_20261212_040257_ace2738913904676bf533bc1ce26cd19/qualification.json`

  Bitstream: `/Users/billie/.local/share/abc-company/fpga/evidence/nix/task85-bd62bf1/builds/examples_vga_1080p_bars_20261212_040259_353cec711d4f406ea5b4add6a102613f/vga_1920_1080_test_bars.bit`

  SHA-256: `3efb62bf80f190f778a31383b69fee5c5d177ce1060632246e1286129965cac5`

  Action: After authorized volatile configuration, inspect the actual monitor and its reported input resolution/refresh; observe several seconds of stable output, every color bar, four corners, edge-center ticks and center X. Report any cropping, distortion, flicker or loss of sync.

  Accept: Stable 1920x1080 at approximately 60 Hz, seven near-equal vertical bars (white, yellow, cyan, green, magenta, red, blue), black geometry markers at all corners and edge centers, and a centered X without distortion.

- [ ] **examples/vga-480p-bars / monitor-pattern**

  Qualified source: `/Users/billie/.local/share/abc-company/fpga/evidence/nix/task85-qualified-sources/2d4ff3a`

  Qualification to copy: `/Users/billie/.local/share/abc-company/fpga/evidence/nix/task85-bd62bf1/qualification/examples_vga_480p_bars_20261212_042255_221815d977f645948bee336d6b56721e/qualification.json`

  Bitstream: `/Users/billie/.local/share/abc-company/fpga/evidence/nix/task85-bd62bf1/builds/examples_vga_480p_bars_20261212_042257_fc6f59c521534cae8bcbff72368e1350/vga_test_bars.bit`

  SHA-256: `acd7472d47549dd45961f0aced70bc980a8fd1162df9bc5db90d583f5aa8a814`

  Action: After authorized volatile configuration, inspect the actual monitor and its reported input resolution/refresh; observe several seconds of stable output, every color bar, four corners, edge-center ticks and center X. Report any cropping, distortion, flicker or loss of sync.

  Accept: Stable 640x480 at approximately 59.52 Hz, seven near-equal vertical bars (white, yellow, cyan, green, magenta, red, blue), black geometry markers at all corners and edge centers, and a centered X without distortion.

- [ ] **examples/vga-600p-bars / monitor-pattern**

  Qualified source: `/Users/billie/.local/share/abc-company/fpga/evidence/nix/task85-qualified-sources/2d4ff3a`

  Qualification to copy: `/Users/billie/.local/share/abc-company/fpga/evidence/nix/task85-bd62bf1/qualification/examples_vga_600p_bars_20261212_042846_9b03f5980b5d4941b016d95dd04e9afd/qualification.json`

  Bitstream: `/Users/billie/.local/share/abc-company/fpga/evidence/nix/task85-bd62bf1/builds/examples_vga_600p_bars_20261212_042848_1bee92533f7f4ba7bdce35ab736b343b/vga_800_600_test_bars.bit`

  SHA-256: `f8e23fecdce5f61deea299105322f3dbef4b5df4380be00975313b4898da4f88`

  Action: After authorized volatile configuration, inspect the actual monitor and its reported input resolution/refresh; observe several seconds of stable output, every color bar, four corners, edge-center ticks and center X. Report any cropping, distortion, flicker or loss of sync.

  Accept: Stable 800x600 at approximately 60.32 Hz, seven near-equal vertical bars (white, yellow, cyan, green, magenta, red, blue), black geometry markers at all corners and edge centers, and a centered X without distortion.

- [ ] **examples/vga-720p-bars / monitor-pattern**

  Qualified source: `/Users/billie/.local/share/abc-company/fpga/evidence/nix/task85-qualified-sources/2d4ff3a`

  Qualification to copy: `/Users/billie/.local/share/abc-company/fpga/evidence/nix/task85-bd62bf1/qualification/examples_vga_720p_bars_20261212_043443_04f4ed888999445eb749c754c5c2853b/qualification.json`

  Bitstream: `/Users/billie/.local/share/abc-company/fpga/evidence/nix/task85-bd62bf1/builds/examples_vga_720p_bars_20261212_043445_b1eb6ffff59745c39afd9614673feafb/vga_1280_720_test_bars.bit`

  SHA-256: `ddfceb434994599ab6fd98345c0e05f136acb08e5f4acc18b7f1e5a99496b156`

  Action: After authorized volatile configuration, inspect the actual monitor and its reported input resolution/refresh; observe several seconds of stable output, every color bar, four corners, edge-center ticks and center X. Report any cropping, distortion, flicker or loss of sync.

  Accept: Stable 1280x720 at approximately 60 Hz, seven near-equal vertical bars (white, yellow, cyan, green, magenta, red, blue), black geometry markers at all corners and edge centers, and a centered X without distortion.

- [ ] **fpgatool/kitchen-sink-composed / controls**

  Qualified source: `/Users/billie/.local/share/abc-company/fpga/evidence/nix/task85-qualified-sources/2d4ff3a`

  Qualification to copy: `/Users/billie/.local/share/abc-company/fpga/evidence/nix/task85-bd62bf1/qualification/fpgatool_kitchen_sink_composed_20261212_044114_edb39ee843b64ed7821f71bd14d39634/qualification.json`

  Bitstream: `/Users/billie/.local/share/abc-company/fpga/evidence/nix/task85-bd62bf1/builds/fpgatool_kitchen_sink_composed_20261212_044116_8e7791b865b84b7ca85312b3335d98f5/kitchen_sink_composed_bars.bit`

  SHA-256: `18ea3590a4816aa9d460efdbdcae82a943ff51daa2be49d6711fd6d758c23fed`

  Action: With all switches off, observe the moving LED and segment pattern. Toggle switches SW0 through SW15 individually. Hold BTNL and BTNR to reverse direction, BTNU and BTND to change speed, and BTNC to pause; release BTNC to resume.

  Accept: One moving LED and segment with switches off; each switch inverts its corresponding LED and two segment positions. Left/right select opposite directions, up/down select approximately double/half speed, center pauses and release resumes.

- [ ] **fpgatool/kitchen-sink-composed / video-and-mouse**

  Qualified source: `/Users/billie/.local/share/abc-company/fpga/evidence/nix/task85-qualified-sources/2d4ff3a`

  Qualification to copy: `/Users/billie/.local/share/abc-company/fpga/evidence/nix/task85-bd62bf1/qualification/fpgatool_kitchen_sink_composed_20261212_044114_edb39ee843b64ed7821f71bd14d39634/qualification.json`

  Bitstream: `/Users/billie/.local/share/abc-company/fpga/evidence/nix/task85-bd62bf1/builds/fpgatool_kitchen_sink_composed_20261212_044116_8e7791b865b84b7ca85312b3335d98f5/kitchen_sink_composed_bars.bit`

  SHA-256: `18ea3590a4816aa9d460efdbdcae82a943ff51daa2be49d6711fd6d758c23fed`

  Action: Observe the 1080p test pattern while moving the mouse across both axes to the edges. Press and release left, middle and right buttons; exercise the board controls while the image is displayed.

  Accept: Stable 1920x1080 test bars and geometry markers, coherent cursor movement and click-color changes; board controls do not disrupt video.

- [ ] **fpgatool/led-chaser / controls**

  Qualified source: `/Users/billie/.local/share/abc-company/fpga/evidence/nix/task85-qualified-sources/2d4ff3a`

  Qualification to copy: `/Users/billie/.local/share/abc-company/fpga/evidence/nix/task85-bd62bf1/qualification/fpgatool_led_chaser_20261212_044438_04839ab686bf4683b1bdbd937fc67da5/qualification.json`

  Bitstream: `/Users/billie/.local/share/abc-company/fpga/evidence/nix/task85-bd62bf1/builds/fpgatool_led_chaser_20261212_044441_5efc6765682b45598cb42a59a9c35316/led_chaser.bit`

  SHA-256: `dd930fb8f42476e4ad6527b21709843e4c2e46da9c88d30c759500124d77b975`

  Action: With all switches off, observe the moving LED and segment pattern. Toggle switches SW0 through SW15 individually. Hold BTNL and BTNR to reverse direction, BTNU and BTND to change speed, and BTNC to pause; release BTNC to resume.

  Accept: One moving LED and segment with switches off; each switch inverts its corresponding LED and two segment positions. Left/right select opposite directions, up/down select approximately double/half speed, center pauses and release resumes.

- [ ] **fpgatool/mouse-demo / mouse-video**

  Qualified source: `/Users/billie/.local/share/abc-company/fpga/evidence/nix/task85-qualified-sources/2d4ff3a`

  Qualification to copy: `/Users/billie/.local/share/abc-company/fpga/evidence/nix/task85-bd62bf1/qualification/fpgatool_mouse_demo_20261212_044824_1d32920ffbaf40b0941bf14dbe517958/qualification.json`

  Bitstream: `/Users/billie/.local/share/abc-company/fpga/evidence/nix/task85-bd62bf1/builds/fpgatool_mouse_demo_20261212_044826_68b0763f7a6740c591bae06a87b97cdd/mouse_demo.bit`

  SHA-256: `9d7edfade3a7e005e23fb700fa32476e997e6f514684a64d1a1248318c67447c`

  Action: Observe the monitor, move the attached USB mouse in both axes to the screen edges, and press and release the left, middle and right buttons independently.

  Accept: Stable black 640x480 image with a movable cursor, bounded coordinates, and corresponding button-color changes.

- [ ] **raster-engine/runtime / cold-boot-display**

  Qualified source: `/Users/billie/.local/share/abc-company/fpga/evidence/nix/task85-qualified-sources/bd62bf1`

  Qualification to copy: `/Users/billie/.local/share/abc-company/fpga/evidence/nix/task85-bd62bf1/qualification/raster_engine_runtime_20261212_051902_4c03d3845b794d74b81189abdb130b60/qualification.json`

  Bitstream: `/Users/billie/.local/share/abc-company/fpga/evidence/nix/task85-bd62bf1/builds/raster_engine_runtime_20261212_051904_d939e6808f054097b13559e64ae4b412/raster-rounded-1080p60-basys3.bit`

  SHA-256: `5667c4388e686fc3dc969631862b133cbba3bf3bc444a92ab1528f7360ac8a78`

  Action: With authorized volatile configuration and a preloaded compatible RFV2 font and RDC2 scene, observe the physical 1080p60 monitor after cold boot. Do not write flash for this test.

  Accept: The intended scene and all text are visible without a fault indication. Human visual confirmation is required.

- [ ] **raster-engine/runtime / live-asset-replacement**

  Qualified source: `/Users/billie/.local/share/abc-company/fpga/evidence/nix/task85-qualified-sources/bd62bf1`

  Qualification to copy: `/Users/billie/.local/share/abc-company/fpga/evidence/nix/task85-bd62bf1/qualification/raster_engine_runtime_20261212_051902_4c03d3845b794d74b81189abdb130b60/qualification.json`

  Bitstream: `/Users/billie/.local/share/abc-company/fpga/evidence/nix/task85-bd62bf1/builds/raster_engine_runtime_20261212_051904_d939e6808f054097b13559e64ae4b412/raster-rounded-1080p60-basys3.bit`

  SHA-256: `5667c4388e686fc3dc969631862b133cbba3bf3bc444a92ab1528f7360ac8a78`

  Action: After separate authorization of the actual filesystem write plan, replace the scene and layout-compatible font independently and restore the original assets. Observe the monitor after each replacement.

  Accept: Both replacements are acknowledged without FPGA reset; the intended scene and font changes and restorations are visible.

- [ ] **tests/regression-suite/pypeline-parity-auto / parity-output**

  Qualified source: `/Users/billie/.local/share/abc-company/fpga/evidence/nix/task85-qualified-sources/2d4ff3a`

  Qualification to copy: `/Users/billie/.local/share/abc-company/fpga/evidence/nix/task85-bd62bf1/qualification/tests_regression_suite_pypeline_parity_auto_20261212_045609_024d747509e54a729c7d137958f1d128/qualification.json`

  Bitstream: `/Users/billie/.local/share/abc-company/fpga/evidence/nix/task85-bd62bf1/builds/tests_regression_suite_pypeline_parity_auto_20261212_045611_5c548731f9e64d7bb270804bfea130c1/pypeline-parity-auto.bit`

  SHA-256: `79f8ee8cea818b883f5227af82a8e8f9569144b2fe0e404b323d3281a2803836`

  Action: After authorized volatile configuration, observe the Basys 3 indicators.

  Accept: The seven-segment display stays dark. Verify cycle-level output with the recipe's GHDL fixture.

- [ ] **tests/regression-suite/pypeline-parity-auto-vivado / parity-output**

  Qualified source: `/Users/billie/.local/share/abc-company/fpga/evidence/nix/task85-qualified-sources/bd62bf1`

  Qualification to copy: `/Users/billie/.local/share/abc-company/fpga/evidence/nix/task85-bd62bf1/qualification/tests_regression_suite_pypeline_parity_auto_vivado_20261212_060102_bac9b2b4ff5948e6a7f43cce16b42166/qualification.json`

  Bitstream: `/Users/billie/.local/share/abc-company/fpga/evidence/nix/task85-bd62bf1/builds/tests_regression_suite_pypeline_parity_auto_vivado_20261212_060104_69eed21cdee145448bae8a1e09b08520/pypeline-parity-auto-vivado.bit`

  SHA-256: `498bd7171aad8978f0d67fb8a6ee1636e5884760c6d1ea4ee008d8e44f90fc23`

  Action: After authorized volatile configuration, observe the Basys 3 indicators.

  Accept: The seven-segment display stays dark. Verify cycle-level output with the recipe's GHDL fixture.

- [ ] **tests/regression-suite/pypeline-parity-registers / parity-output**

  Qualified source: `/Users/billie/.local/share/abc-company/fpga/evidence/nix/task85-qualified-sources/2d4ff3a`

  Qualification to copy: `/Users/billie/.local/share/abc-company/fpga/evidence/nix/task85-bd62bf1/qualification/tests_regression_suite_pypeline_parity_registers_20261212_045926_591c8d5c835a4e68bd8764d68d54c93e/qualification.json`

  Bitstream: `/Users/billie/.local/share/abc-company/fpga/evidence/nix/task85-bd62bf1/builds/tests_regression_suite_pypeline_parity_registers_20261212_045928_e51aef58e263426f9f93dc98f379843e/pypeline-parity-registers.bit`

  SHA-256: `d103cfa3f818902f35972445e2ed5372f33cb28af65d36445404742dd42b69b1`

  Action: After authorized volatile configuration, observe the Basys 3 indicators.

  Accept: The seven-segment display stays dark. Verify cycle-level output with the recipe's GHDL fixture.

- [ ] **tests/regression-suite/pypeline-parity-registers-vivado / parity-output**

  Qualified source: `/Users/billie/.local/share/abc-company/fpga/evidence/nix/task85-qualified-sources/bd62bf1`

  Qualification to copy: `/Users/billie/.local/share/abc-company/fpga/evidence/nix/task85-bd62bf1/qualification/tests_regression_suite_pypeline_parity_registers_vivado_20261212_063748_ecb1b87d890f42a9ad1532200547e49d/qualification.json`

  Bitstream: `/Users/billie/.local/share/abc-company/fpga/evidence/nix/task85-bd62bf1/builds/tests_regression_suite_pypeline_parity_registers_vivado_20261212_063750_e1155c10fd0440519b3451ead9b71210/pypeline-parity-registers-vivado.bit`

  SHA-256: `fd9b06d46cb665a1659969eed01ba8da9d9e10d64f396dfc80e7684af428a053`

  Action: After authorized volatile configuration, observe the Basys 3 indicators.

  Accept: The seven-segment display stays dark. Verify cycle-level output with the recipe's GHDL fixture.

## Raster replacement and restoration sequence

Before persistent operations, acquire and independently repeat a complete fresh flash backup, register readback and MFS1 journal audit. The task #85 backup is retained restoration evidence, not proof that today’s array is unchanged. Preserve the actual active scene/font payloads and journal identities. Prepare the concrete allocation and sector-effect plan from that readback; satisfy the existing plan-specific authorization gate. The maximum recipe extent `0x240000..0x3fffff` is not a concrete write plan. No configuration-region programming or unrelated erase is authorized. Preserve unrelated register bits; permit only the approved conditional CR[1] effect.

Fixtures are in `/Users/billie/.local/share/abc-company/fpga/evidence/nix/task85-bd62bf1/fixtures`. Check `fixture-receipt.json`: original and striped RFV2 fonts have compatible layout `0x89e0a996`; Amber and Breakout RDC2 payloads are 1920×1080 and compile identically with either font. These prepared originals are fixtures, not an assumed backup of the board’s current assets.

1. Install the authorized compatible assets, load the exact qualified raster bitstream, and obtain the cold-boot observation: intended scene/text, no first fault. Retain actual asset addresses and mailbox acknowledgements.
2. Replace only the scene with the other prepared RDC2 scene without FPGA reset. Record payload/address identities and publication generation; ask about the intended visible change and continuity.
3. Restore the actual original scene through the reviewed plan, verify its identity and acknowledgement, and obtain the restoration/continuity observation.
4. With the scene unchanged, replace only the font with the compatible striped RFV2 payload. Record its identity and publication acknowledgement; ask about changed text and continuity.
5. Restore the actual original font, verify its content and acknowledgement, and obtain the final text/continuity observation.
6. Independently verify the agreed final assets, affected sectors, journal and register state. Record any intentionally retained journal changes explicitly; do not claim whole-array equality when the agreed procedure appends journal records. Keep all fresh backups and concrete restoration artifacts.

## Machine assertions and closeout

Task #85 completed UART echo, composed kitchen-sink echo, SPI/DSPI/QSPI known-text reads and both fresh backup-bound SPI/QSPI save/reload/restore cycles. Do not ask the operator to repeat machine-verifiable assertions for identical retained files. Any changed bitstream requires renewed applicable qualification. A new flash cycle still requires its actual backup-bound exact plan; never retry an ambiguous save.

After the observations, restore the agreed SRAM image and flash/register state, verify restoration, release all owned broker/capacity leases, and retain machine acknowledgements plus the operator’s actual words with each artifact and stimulus identity. Protect the new records and commit the session result. Missing operator input remains pending; it is not an engineering failure or an inferred pass.
