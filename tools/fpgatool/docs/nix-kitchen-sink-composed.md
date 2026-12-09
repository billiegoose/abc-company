# Composed kitchen sink: implementation and qualification evidence

Task #72 introduces `fpgatool/kitchen-sink-composed`, separately from the maintained monolithic `fpgatool/kitchen-sink-demo`. The root flake exposes `fpgaMachines.kitchenSink.bars` and `.black`. Both link independently synthesized user I/O, UART transport, echo policy, pixel generator and mouse artifacts before whole-device route, acceptance and pack. The platform owns the oscillator, clock generation, external pins and shared integration. No independent partial bitstreams or incremental place-and-route are claimed.

## Measured implementation comparison

All three implementations target the Basys 3 XC7A35T-1, with 100 MHz system and 148.5 MHz pixel requirements. The historical monolithic result is a qualified reference, not a controlled same-day benchmark.

| Metric | Historical monolithic | Composed bars | Composed black |
|---|---:|---:|---:|
| System modeled Fmax (MHz) | 179.244 | 195.389 | 191.865 |
| Pixel modeled Fmax (MHz) | 166.445 | 184.060 | 204.583 |
| LUTs | 780 | 685 | 620 |
| FFs | 543 | 598 | 595 |
| Hold violations | 0 | 0 | 0 |
| Pads | 68 | 68 | 68 |
| Global clock buffers | 5 | 5 | 5 |
| MMCMs | 2 | 2 | 2 |
| BRAM / DSP | 0 / 0 | 0 / 0 | 0 / 0 |

Historical source: `b491042c77ecfd7ba76a4ffc83b1a213b93e5b54`, baseline `fpgatool_kitchen_sink_demo_20261204_045059_6caa62165c274331adecf1ae7b72ab54.json`; bitstream SHA-256 `03752365dca62ae3901bee401d43035063c772e9cc160889c622e3f0aa08b415`. Historical implementation took approximately 517 seconds (elaboration 307.0, map 95.84, route 75.19, acceptance 1.22, pack 36.26).

| Observed composed operation | Seconds | Attempt ID |
|---|---:|---|
| Link/map bars, existing component outputs | 26.46 | `a77bc2936cd04b708c2ff5f8b7adb2c4` |
| Route bars | 60.98 | `b6f8ac819b7141a392dfe366d8ab3c4c` |
| Accept bars | 18.20 | `73ac2081a2204f09a7c1fef4d95fe8a4` |
| Pack bars | 40.73 | `6b9169cfdb8744639468b371da010c0d` |
| Replace bars with black, complete implementation | 88.36 | `ba4a834c5699491a9693f978efb45215` |
| Repeat bars, warm | 18.73 | `0e68fa8075cf4449a315d580aaa3505f` |
| Final registered accept/pack | 42.07 | `725d9aa6b920497385d3941b4b7a119f` |
| Canonical CLI build with new behavioral proof | 255.50 | `9e366f1836934ed5b1460b09d936bd09` |

The first four operations total 146.37 seconds, excluding original component synthesis, with separate adapter invocation overhead. This is **not a fully cold end-to-end speedup**. The warm repeat had no build log and returned the same output; the black replacement had nine new derivations and no component synthesis. A completely empty component cache was not timed. The fully cold comparison criterion remains unfulfilled and is explicitly deferred until a controlled, capacity-admitted benchmark can measure both implementations from equivalent cache conditions, including all component synthesis and final implementation stages. No explicit waiver of that criterion is recorded. Three ordinary stage-attempt directories are not in the protected evidence directory; their timings are recorded observations, not a claim of independently replayable protected wall-clock receipts. The protected pack, black, warm and registered attempts are retained under `$HOME/.local/share/abc-company/fpga/evidence/nix/`.

Four identical independently synthesized artifacts are reused by the actual bars and black linked maps:

| Component | SHA-256 of mapped netlist |
|---|---|
| User I/O | `5867f55b25591120eaa88b851097f69f1ef2a6e83cc359c63ec742d41eff20c6` |
| UART transport | `65c636350ef5cd05c6b290b9accdd63eaa9890b7fec23668f9e67283cdda60f3` |
| Echo policy | `9e3c988b1a80e8b3a333262ea9f4cccb9ca38906135d0080b601b7b8e9c3f42c` |
| Mouse | `d1cee494f1d880a03a3437afeabc304d956127f19bd48853216caf1f922554cf` |

Bars map SHA-256: `ecafae2efc62e2e6894489c08ec5b9e108317490daf3978339db2b575120ddb9`. Black map SHA-256: `04c8fe4ad43e6c336f07b9b26a058d9ad45940e4959a23edef9a5a3f0f874c5a`. The link receipts bind both the component store paths and digests. Route/accept/pack are conventional whole-device operations, not partial reconfiguration.

## Canonical software qualification

Clean source commit `4089aa658d231be18c442caf8dcbc8b5ae80c1cd` produced:

- Implementation attempt: `tools/fpgatool/build/basys3/fpgatool_kitchen_sink_composed_20261209_042410_9e366f1836934ed5b1460b09d936bd09/build-manifest.json`.
- Qualification: `tools/fpgatool/build/qualification/basys3/fpgatool_kitchen_sink_composed_20261209_042837_35a6f736480a428593630ad93fd6c083/qualification.json`, SHA-256 `69a408121f090c487e5610a672c62ae7cbe09586ccf32c784d8c70f87bec7f9e`.
- Final registered bitstream SHA-256 `c2f9a9e3d01cc9ca6725daa4a1d890821f304cbd30390fd9fbb95d03bac9a33a`, 2,192,113 bytes, configuration SHA-256 `09ae8d001156628546fafd050c05cb849073a6b3392a8aa4cbc3ef245f72f217`.
- Realized bitstream `/nix/store/y32fdkzpl6dlh59is802crn75rjgjsbl-fpga-kitchen-sink-bars-bitstream`; behavioral proof `/nix/store/4h0kiyil33z1av6gh3a85x4nzyr2wp5n-fpga-kitchen-sink-behavior-proof`.
- `verify_qualification` independently replayed the record: build passed, behavioral passed, physical pending.

The mapped integration smoke covers 19,964 oscillator cycles, one UART echo at the production divisor, switch/LED inversion, display activity, horizontal sync, bars versus black RGB and artifact reuse. It uses a digital clock model, not a complete production-rate VGA frame. Dedicated bound regressions add eleven UART frames and standalone mailbox checks, user-I/O vectors, coarse and mapped video geometry and frame-wrap boundary cases, PS/2 packets, parity, signed movement, mouse buttons and cursor geometry, RGB/sync alignment and platform lock recovery. The behavioral proof binds the exact input paths to the actual linked-map receipt, checks its realization closure and NAR identity, and is exported alongside the implementation artifacts. These simulations do not substitute for board observations.

## Physical status and restoration

Physical adapter registration is restricted to the reviewed composed bars recipe, volatile programming, exact board identity and explicit USB-UART selection. The supervised physical session below completed the hardware test and restored the production raster. The standard physical-batch command does not yet provide an automatic restore transaction; the supervised session therefore retains its own exact evidence rather than pretending to be a promoted standard batch.

A byte-verified protected backup of the complete canonical build and qualification directories is retained at `$HOME/.local/share/abc-company/fpga/evidence/kitchen-sink-composed-72-4089aa6/`, with SHA-256 inventory and original absolute path identities. The original directories remain in place for canonical replay. The backup does not itself rewrite or relocate the absolute references inside qualification records. Promotion requires the original clean source commit; this documentation-only commit is not a replacement for that source identity.

## Supervised physical qualification — 2026-12-09

The operator authorized a volatile test of the retained composed bars artifact and restoration of the production staged-VBI raster. The original clean source revision `4089aa658d231be18c442caf8dcbc8b5ae80c1cd` was temporarily checked out, and canonical software qualification replay passed immediately before physical activation. The task branch was restored afterward.

APPLEPIE checkout and bounded operations admitted the load and restoration on FTDI adapter `210183735787`, Artix-7 IDCODE `0x0362d093`. Configuration DONE was verified for both loads. The programmed composed artifact was SHA-256 `c2f9a9e3d01cc9ca6725daa4a1d890821f304cbd30390fd9fbb95d03bac9a33a`. At 115200 baud, 8-N-1, the physical UART returned exactly `414e414e4121` for transmitted `414e414e4121` (ANANA!). The operator subsequently reported: “vga, mouse, switches, buttons, 7-segment all working perfectly!” This establishes successful functional observations across all five peripheral categories, not independent confirmation of every individual switch, mouse-button, direction, speed, or pause/resume subcase. Accordingly the detailed manual recipe assertions remain pending in the supervised evidence. No camera evidence was requested or collected.

The production raster bitstream `de4af5aec4acc95be1b27c010c3532db666c79c3bbbf102c78301ecc566fd1c2` was restored to volatile SRAM, with separate operator authorization for its conditional quad-enable register update if needed. Whether that conditional update occurred was not measured. No configuration-flash programming or asset writes were requested. APPLEPIE check-in succeeded and no unresolved operation was reported. The compatibility lock was held during each hardware operation, not continuously across the intervening human observation; the broker checkout was retained. The supervised record is not a standard `qualify-physical` batch and is not a promoted qualification baseline.

Retained physical evidence: `$HOME/.local/share/abc-company/fpga/evidence/kitchen-sink-composed-72-physical-4089aa6`, seven payload files, 4,390,902 bytes. `supervised.json` SHA-256 `cf2d7376640f9401044aba7b6dad9d3fa1dea3de2c0f204f82014e4e7ee6503a`; `inventory.json` SHA-256 `15e5dca22dc6a7da24ee85ffca67f4684810ceda1f4ab5ed8c6b12fed0573357`. This contains exact programmed and restored bitstream snapshots and both programmer transcripts.

The merge at `9737d2e` preserved the mapped, routed and behavioral-proof derivations but changed acceptance and packing derivations. The merged-source rebuild was not attempted after capacity admission refused its proposed reservation and the Podman VM was unreachable. The host reserve was not bypassed and the shared quota was not changed. Physical results bind only the explicitly identified historical qualified artifact, not an unrealized merged-source bitstream. A fully cold component-cache comparison, merged-source requalification and formal detailed physical promotion remain outstanding.

## Operator-accepted task closeout

The operator confirmed that the physical kitchen-sink validation is sufficient for task #72 and rejected the earlier blocked disposition. The task is complete: the composed architecture, software qualification, actual component reuse, board-level functional test, and verified production restoration have been demonstrated. The historical artifact identity and original supervised evidence remain unchanged. The operator accepted closure of this milestone without additional board access. This acceptance does not waive the outstanding qualification or cold-comparison criteria for downstream work, and does not confer production-cutover eligibility.

## T25 cutover handoff — qualification prerequisite NOT SATISFIED

**Task #72 is operator-accepted; T25 cutover is not authorized by this record.** Keep `fpgatool/kitchen-sink-demo` on its existing authoritative implementation. Do not redirect its alias, retire the monolithic implementation, or designate the composed target as its definitive replacement on the basis of task status, the supervised functional observation, or a passing software-only qualification.

Before T25 may cut over the kitchen-sink consumer, require all of the following:

1. A clean, reconstructible candidate source revision with the intended current acceptance and packing derivations realized, accepted and bound to the exact proposed bitstream. Replay the canonical implementation and behavioral qualification using `verify_qualification`.
2. A standard physical qualification session for that exact qualification and bitstream, with all required recipe assertions explicitly passed: `echo-bytes`, `controls`, and `video-and-mouse`. Obtain the operator's detailed observations under fresh authorization and record the agreed final board state and restoration evidence. Do not transfer the historical observations to a different artifact or infer unreported subcases.
3. Successful standard `qualify-promote` promotion against the original clean candidate revision and a retained, hash-verified definitive qualification bundle. Verify that its implementation, behavioral and physical aggregate statuses are all passed, with the expected recipe, artifact, board and source identities. A partial or missing record, mismatched identity, failed replay, or unavailable evidence leaves this prerequisite unsatisfied.

The present supervised evidence has `status: partial`, `controls` and `video-and-mouse` pending, and is not consumable by standard promotion. Its tested artifact predates the changed acceptance/pack derivations at `9737d2e`. It is valid historical functional evidence but cannot discharge any missing definitive prerequisite above. There is no promoted composed baseline claimed by this task. The T25 implementer must enforce this prerequisite before any alias or consumer cutover; this report does not implement T25 or introduce a bypass in the existing qualification validators.

The controlled fully cold benchmark is also deferred, not passed or waived. Complete it under admitted capacity, or obtain an explicit criterion-specific operator waiver before claiming that comparison requirement satisfied. Neither the observed cached timings nor the operator's acceptance of #72 is evidence of a fully cold speedup.
