# Moving-endpoint experiment retirement — Yardmaster task 3

Date: 2026-12-01. Source retirement and all registered regression acceptance checks complete. The initial native timeout was resolved by exhaustive method-level continuation at unchanged source commit `05f890a`. No physical hardware access, programming, flash operations, synthesis or routing performed.

## Custody and disposition

Accepted the moving-endpoint removal and experimental simulation review assignments from Task 1. Verified the original archive SHA-256 `b872a2194ec30e5e16b13479837c0cb852bf6572eb3a2d4c2ab1859df7e82ceb`, ZIP integrity, and exact byte counts and SHA-256 hashes of all 195 assigned entries (193 raster review, two simulation review) against immutable stash `8fa21de1fdca4b9bf198c8fa372fdb6976dba23b`. Verified all seven supplemental generated row-analysis files against their independent archive and stash `5be7b4db541fa7566b66117ded4a02078e298f63`. Both archives remain at `/Users/billie/.yardmaster/handoffs/be602cbd-c89f-4026-821b-46a39c80bf84/task-1-0n97zmdt/`. The original and supplemental manifests are in Task 1's integrated engineering records. Task 1 already reconciled the shared checkout with operator authorization; Task 3 verified the disposition of the assigned untracked paths rather than repeating deletion or applying the stash. No archive, stash, historical output or other agent's files were removed.

The archived endpoint-bank hardware prototypes, scheduling experiments, associated test registrations, qualification drivers, stress fixtures and generated analysis reports are archive-only. The nine mixed tracked raster modifications are not imported: fixed-entrant experimental capture and engine changes, fixed-bank/frontier/scanout modifications, palette-reader injection, optional verification callback, associated tests/registry and tool options do not justify overriding the qualified baseline. Existing production equivalents in the firmware overlay remain unchanged. The structural synchronizer audit and experimental word-level HDL translation remain available for future independent review in the archive, not maintained recipe options.

The [build-infrastructure owner](https://app.t3.codes/threads/a04b34df-91f8-4044-8cca-ed382e1b1441/mcp%3A677120a8-f3f6-48b6-a9d4-e46d9a453347) explicitly agreed with archive-only retention of the generic timing/cache options, synchronizer audit and word-level translation. The [production qualification owner](https://app.t3.codes/threads/a04b34df-91f8-4044-8cca-ed382e1b1441/mcp%3Af995c80e-d982-424b-a0ad-ccc356235fdd) agreed with removal of analysis-only code and excluding the archived palette injection and render-row callback, subject to preserving compiler/oracle helpers and the combined runtime regression. Neither owner performed additional changes or builds in responding.

## Maintained dependency boundary

Removed the obsolete immutable endpoint-bank simulator, profile/geometry simulation, experimental window and merge sort, stress-scene generation, report generation and frontier measurement CLI from `scripts/analyze_endpoint_banks.py` and `scripts/analyze_endpoint_frontier.py`. These files retain their existing import names to avoid consumer churn. The endpoint record and direct `solid_specs`, `visual_text`, `reference_endpoints` oracle functions, and bounded `frontier_cycles` admission algorithm retain their existing implementations. The compiler must retain its real frontier admission check; the pixel reference must remain independent of successor hardware. The unrelated X-program analysis is retained.

Keep the canonical `firmware/fpga` overlay and common production dependencies, specifically moving scanout, scene lease, packet memory and palette memory. The qualified rounded asset loaders, exhaustive readback and boot checks, diagnostic modules, historical Amber qualification tools, corrected timing database, mapping transformations and pinned toolchain remain intact. Preserve Task 2's combined runtime scene regression and Task 7's maintained recipe during integration; their changes do not overlap these source edits. Historical missing checkpoints and original 32AA investigation remain documented in Tasks 1 and 2 rather than being reconstructed or claimed present.

Restored the independent rounded-pixel reference tests, first-fault tests, and scanout/lease tests to the regression runner. The latter execute in a fresh native subprocess with the production firmware package overlay preceding the common package, without changing the legacy test suite's import resolution. The native selection allowlist covers both groups and skips remain failures. No existing registered test was removed. Corrected the pre-existing origin-security test fixture: it previously requested retired `demand` format and expected an obsolete third backend argument. The unchanged shared checkout reproduced that failure. The corrected test uses `rounded`, the actual two-argument backend interface and still asserts trusted HTTP 200, foreign HTTP 403 and exactly one backend invocation. The HTTP implementation is unchanged.

## Verification evidence

- Production preparation: `python3 projects/raster-engine/scripts/prepare_raster_engine.py yardmaster_task3_preparation_check` succeeded. Recursive static local FPGA import traversal found 51 modules byte-identical to the retained canonical staging directory `raster_engine_20261130_234213_8a5aff77`; top SHA-256 `f2fdd570e9e931c31d54e9025ddc93e525557e8b48b60e1466f321dc22205260`. This is source closure equivalence, not a new elaboration, synthesis or bitstream build.
- Compared newly compiled RDC2 files and independently generated RGB444 pixels directly against Task 2's retained qualified combined-regression fixtures in worktree `yardmaster-abc-company--12979b5ba8e1e431`, under `tools/fpgatool/build/basys3/runtime_scene_reload_1796139496/`. Both scenes matched every byte, including all 4,147,200 reference pixels. Paint: 9,472 bytes, SHA-256 `f3ca1cf4800a904d0a47aa0a8d9cb8337063a0a6889f4a0527af4b16e213ec51`; frame `f166d60f6d4af9d8e883256bbcc1356956c0775311e95b3c7c7c364fbe958b93`. Amber Components: 10,940 bytes, SHA-256 `69f2d7383b1caeaa3d4c053e4c1587cdf4529b04dd5b5325d0cdb40031b8053e`; frame `bbe6948eab1eb58815a8775328455f3fa5e24ed0895242e897d45f69dd7a68e0`. This preserves the actual reference inputs to Task 2's completed exact HDL run; no new HDL execution is claimed.
- Focused compiler, format, reference and analysis software suite: 28 passed, including qualified RDC1 binary identity and rejection boundaries.
- Focused pinned native regression: three first-fault tests and nine production overlay scanout/lease tests passed, zero skips.
- Complete regression command `python3 -u projects/raster-engine/scripts/test.py`: all 138 Bun tests and 85 Python software tests passed after correcting the stale origin fixture. Native execution completed 66 tests with no reported failures/errors/skips, but reached the 1,200-second wall-clock timeout during `fpga.test_demand_producer.DemandProducerHardwareTests.test_amber_representative_rows_meet_the_scanline_budget`. This is an incomplete native run, not a pass. Do not remove, skip or weaken the expensive test to satisfy the gate.
- All four definitive production bitstreams were independently rehashed and match the Task 2 closeout record. Shared main was clean at final review. `git diff --check` passed.

## Initial capacity reservation and timeout history

Held the host build-capacity lease from 17:33:25Z to 18:00:42Z. Initial inclusive retained/cache 70,579,048,448 bytes, free 55,758,274,560 bytes, peak allowance 2,000,000,000 bytes and retained growth allowance 500,000,000 bytes. Reused the verified clean pinned PipelineC checkout and copied private Bun dependencies from the identical lockfile installation. Nix unpacked an existing pinned environment input during the focused run. The timed-out full native run left a host Python process and Podman container active; stopped only the positively identified Task 3 container and verified both host descendants exited. Final inclusive retained/cache 70,735,933,440 bytes, free 55,545,327,616 bytes; retained growth 156,884,992 bytes. Both configured limits satisfied. Released the lease and notified Task 18 to proceed with independent admission. No second reservation will be attempted while Task 18 owns capacity.

Retain `tools/fpgatool/build/yardmaster-task3-full-regression-v2.log` (SHA-256 `2573b5322ee8677d203fdf247aedacd5466d8ffce4d168239cc4dcde213d3a0b`) and `tools/fpgatool/build/yardmaster-task3-capacity-record.txt` in the Task 3 worktree. The earlier `yardmaster-task3-full-regression.log` records the stale origin-fixture failure. Preserve the staging check and logs before retiring the worktree.

The initial native run was incomplete. The following resumed qualification closes that gate without altering any source or test.

## Completed native regression (resumed qualification)

Resumed from the clean commit `05f890a` after Task 18 released capacity. Reverified the original regression log SHA-256, the pinned compiler `b5a81c92f22ae613ffb1bfcad30db7410922f2c7`, and the registered test inventory. Used the existing native runner with its supported `--hardware --native-test` selection, bounded supervised subprocesses and fresh interpreters. The original 66 completed tests and the nine resumed batches cover every one of the 181 declared native test methods in all 33 registered classes exactly once. No missing, extra, duplicate, failed or skipped tests. This is exhaustive split execution, not a single uninterrupted run. All 138 Bun and 85 Python software tests had already passed at the identical source commit.

| Log | Native passes | SHA-256 |
|---|---:|---|
| `yardmaster-task3-full-regression-v2.log` | 66 | `2573b5322ee8677d203fdf247aedacd5466d8ffce4d168239cc4dcde213d3a0b` |
| `yardmaster-task3-resume-assets-staged.log` | 7 | `93c938027292140d3680aac6d60c602775b62e269882cc9a9e0ea448d1d73b55` |
| `yardmaster-task3-resume-codepoint-palette.log` | 18 | `f6aba2ca0be33f126635d0ac2f34da8acc0ce1d00b5182cf72eb8fb96e3c53e9` |
| `yardmaster-task3-resume-engine-loader.log` | 12 | `faa3d94a7c4c6f0ffac38e4645fdc9d3378e48714bdde4309adebf9e5854c98b` |
| `yardmaster-task3-resume-entrant-descriptor.log` | 27 | `0c256f7f4e52c4ee184a1869bfdf0cd4368827ddcd51e457a43b8f4b68839084` |
| `yardmaster-task3-resume-flash-assets.log` | 6 | `dc690d51f7aab791b44c40a9351124cab083068d15eb2c3392e4bfe9c5ad4d0a` |
| `yardmaster-task3-resume-font-fault.log` | 9 | `f8d49b2c25215b242cc1ec05aa5c54e988a8f75350204137d52b74c36d284a07` |
| `yardmaster-task3-resume-geometry-memory.log` | 19 | `28b04b62e53a7a5e42fa8d301717334d71c74963d869d34e52792913cf724dd9` |
| `yardmaster-task3-resume-overlay.log` | 9 | `8bea95c8efd74ef41f22c06bfd6e9a144102599b6a9ee1d395d62f98c2192e9d` |
| `yardmaster-task3-resume-producer.log` | 8 | `a472342c84b8842a36f46c54ce766b3ebc62c34a123c8b928d06d54ed8522628` |

The expensive Amber producer regression passed all 13 selected rows (worst 698 clocks against 2200). Dense banked packed text passed at 1259 clocks against 1468; full-capacity banked distinct boundaries passed at 1185 clocks. Maximum-length RDC2 VBI replay completed in 25862 renderer clocks.

Coverage manifest: `tools/fpgatool/build/yardmaster-task3-native-coverage.json`, SHA-256 `bef4f4b89efcdaa30c241b878d275742ca7b760ceb9dcb087261cc0d4c70723f`. Retain it with all listed logs. The initial partial run and all nine subsequent batches are represented.

Resumed capacity record (conservatively includes the entire new Vivado allocation):

```text
Owner: task 3 / mcp:276d5db8-4dfc-4458-bee4-b0fbc1956b8e
Worktree: /Users/billie/.t3/worktrees/abc-company/yardmaster-abc-company--0011ba3d51ae4a9c
Acquired UTC: 2026-12-02T03:08:17Z
Scope: complete outstanding registered native regression; no physical operations
Conservative inclusive allocation R=97519734784; free F=25406308352; peak P=2000000000; durable D=500000000; cap=110366486528; reserve=20000000000
Admission passed. Release only after all owned test descendants exit and storage is reconciled.
Final conservative inclusive allocation R=97564864512; free F=25350840320; retained delta=45129728; cap=110366486528; reserve=20000000000
All resumed test batches exited successfully; released UTC: 2026-12-02T03:46:50Z
```

All acceptance checks for this source retirement are now satisfied. Existing qualified HDL results and physical qualification remain preserved; no new HDL or physical run was necessary for the source-equivalence verification. No push or merge performed.

## Main integration — 2026-12-02 UTC

Merged main `7fae5cc` in `e9b8b92`, resolving the origin-security test and regression registry conflicts. Preserved the RDC2 mock response, Task 32 asset publication/recovery tests and Task 3 independent oracle, first-fault and isolated production overlay tests. The registry is the exact union of both parents (14 software registrations, 32 common native classes and one overlay class). Merged subsequent main `0494e6b` (Task 9 OpenXC7 profiles) without conflicts.

Final merged host regression: 143 Bun tests, 103 Python Raster software tests, 17 OpenXC7 acceptance tests, 13 recipe tests and nine Raster build-target tests passed. No reported failures or skips. Both original qualified RDC2 binaries and all 4,147,200 reference pixels reproduced exactly. The merged firmware preparation succeeded; its 51-module local FPGA closure contains 47 byte-identical modules relative to the previous qualification and four host compiler/font modules (`demand_compile`, `font_v2`, `rounded_format`, `scene_compile`) changed exactly as integrated main specifies. The production top hash remains `f2fdd570e9e931c31d54e9025ddc93e525557e8b48b60e1466f321dc22205260`. The initial overly strict all-module identity assertion was corrected by comparing changed modules against main. The alternate-font check initially compared separate FontImage objects by identity; actual byte comparison passed against the canonical RFV2 export, and explicit/default scene-selected compilation produced the identical 11,220-byte RDC2 asset, SHA-256 `771eccde9cfb163b3867a54f67f6c9c65a055c148afacdc8c4943ae2f10f197b`. No additional production code changes were necessary.

Retained merge regression logs:

- `yardmaster-task3-merge-software.log`: SHA-256 `70e24cf3744026eb1952ee468e4930d38c155fef05f16716daec1dd36265e0ee`.
- `yardmaster-task3-merge-final-software.log`: SHA-256 `3b3f21a2e91ad26a12fdb1cd8c70bf8159e9290943e1cc6053b1874c04190ccb`.
- `yardmaster-task3-merge-tooling.log`: SHA-256 `72f6d76976f23b4804883855fc2f88cb8811f98934be72b7b7fd0a09000d087a`.

The original exhaustive 181-method native regression remains valid evidence for the pre-merge source commit `05f890a`, not a fresh native run on the merged tree. Task 18 held the shared capacity lease throughout merge verification; no competing native simulation, synthesis, routing, or physical operation was launched. A fresh native regression requires independent capacity admission after lease release.

## Final integration qualification — 2026-12-02 UTC

The previously outstanding native regression gate is CLOSED. After Task 18 released its capacity lease, integrated main `a3f4255` at `91b7dc2` and ran the complete 181-method native regression at that source commit using the pinned PipelineC revision `b5a81c92f22ae613ffb1bfcad30db7410922f2c7`. All twelve bounded batches passed. The interrupted harness delivery after the first four batches was recovered from successful complete logs; no native test failure occurred. Independent enumeration of all 33 registered classes and log method identifiers found 181 expected and 181 completed methods, with zero missing, extra, duplicate or skipped tests. The coverage audit resolves the overlay test module through the same fallback ordering as the native runner.

Integrated subsequent main `7b4e27d` (Task 10 qualification tooling) at `2797dd7` without conflicts. Verified byte-identical Raster scripts, FPGA source, production firmware, scene fixtures, shared examples and toolchain files relative to `91b7dc2`; the fpgatool.py delta only adds qualification CLI dispatch and parser choices, leaving the native execution helpers unchanged. Final integrated host regression passed 143 Bun, 103 Raster Python, 17 OpenXC7 acceptance, 13 recipe, nine Raster build-target and 29 qualification tests (314 total). Together with the freshly executed 181 native methods, this closes all 495 regression checks without failures or skips. All four definitive bitstreams retain their registered hashes. The earlier exact RDC2 and 4,147,200-pixel reference comparisons remain valid because subsequent main increments do not change their inputs. No new physical qualification or bitstream synthesis was performed.

Final retained evidence:

- `yardmaster-task3-postmerge-native-coverage.json`: SHA-256 `578fdbadf9c2d2070f63705430b6a9628c00dd54477b8efd9d2e9643427c7628`.
- `yardmaster-task3-postmerge-capacity-record.txt`: SHA-256 `08179b0c2074a54ae912ba47da39371100376d3c7999d3aae09ecf1d6955cecb`.
- `yardmaster-task3-postmerge-final-host.log`: SHA-256 `de44beb756f0756ba51ff5b5bc92ded4bfea3473d51f1076959a3f12f8ce8ede`.
- `yardmaster-task3-postmerge-final-tooling.log`: SHA-256 `36c105d459470ee95e5da434d9faef36702ad85d552b6d81d9252fa8da1c369b`.

The coverage manifest records the SHA-256 and method count of each of the twelve native batch logs. Capacity admission began at 92,120,432,640 allocated bytes and 34,955,886,592 host free bytes. Final allocation was 92,307,943,424 bytes and host free space was 31,471,132,672 bytes, within the 110,366,486,528-byte cap and 20,000,000,000-byte reserve. All native processes and containers exited, and Task 3 released its exclusive lease at 2026-12-02T17:21:23Z. The earlier capacity blocker is resolved.
