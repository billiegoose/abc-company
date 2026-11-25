# fpgatool import and validation manifest

- Date: 2026-10-31
- Monorepo branch: `migration/fpgatool`
- Source: `https://github.com/billiegoose/fpgatool.git` (`../fpgatool` local sibling checkout)
- Destination: `tools/fpgatool/`

## History and source preservation

| Item | Identity |
| --- | --- |
| Original source `main` | `ec25f192a5c17a1f004a627468968611812c97a5` |
| Original source root tree / imported subtree | `b2020a1328e05dd7d9b26d5dbafdd09bf67bd083` |
| Unsquashed subtree import commit | `8559d8f19a7939171a495350dd35d72c39af46e4` |
| Active dirty source snapshot | `99639f4c98e2be6729ee0ba9e58eb0daa31a9f62` |
| Previous ANANA source tip | `5fb9daa3740056a98b2cf262542210924ec14f06` |

The original source SHA is a merge ancestor of this migration branch. Its commit ID, authorship, messages and ancestry are unchanged. The committed subtree was verified to have the exact same tree ID as the selected source tip, before local edits were copied in.

Retained source refs (they must be explicitly pushed/preserved when publishing the migration):

- `refs/archive/fpgatool/heads/main` — `ec25f192a5c17a1f004a627468968611812c97a5`
- `refs/archive/fpgatool/heads/codex/vga-monitor` — `a4e45c89109df4fc96c8664930068574d02ec380`
- `refs/archive/fpgatool/remotes/origin/codex/pypeline-register-reannotations` — `ad377479db8a70b027fdb096bfb8f0df308524bc`
- `refs/archive/fpgatool/stashes/0`, `/1`, `/2` — preserved original stash commits
- `refs/tags/imports/fpgatool/baseline` — original source tip

Verified complete Git bundles were created locally at `.migration-backups/abc-company-before-fpgatool.bundle` and `.migration-backups/fpgatool-before-import.bundle`. They are ignored by Git and must be retained separately; they do not include uncommitted files. The source checkout itself remains intact.

Active dirty tracked files and new files were captured in the follow-up snapshot commit, not silently lost or attributed to the historical source commit. Excluded source `.DS_Store` and ignored `.venv`, `.fpgatool`, build caches, and other non-source outputs. The original sibling checkout and its stash entries were not modified.

## Acceptance evidence

| Check | Result |
| --- | --- |
| Original `../fpgatool/test.sh` | Pass, complete Python suite |
| Original Node filesystem-visualizer suite | 12 passed |
| Imported `tools/fpgatool/test.sh` before launcher customization | Pass, complete Python suite |
| Imported Node filesystem-visualizer suite | 12 passed |
| Root `./setup` | Pass, prepared pinned Pypeline runtime |
| Root `./fpga test` | **244 Python tests + 12 Node tests passed** |
| Root `./fpga build examples/blink.py` | Pass, emitted `tools/fpgatool/build/basys3/blink/blink.bit` |
| Root `./fpga sim examples/vga_test_bars.py --no-open` | Pass, captured 640×480 frame in `tools/fpgatool/build/basys3/vga_test_bars/sim/frame.png` |
| Root `./fpga --help` from `/tmp` | Pass |

The `./fpga test` transcript is locally retained as `.migration-backups/fpgatool-root-tests.log`. No bitstream was loaded/programmed and no physical hardware tests were performed during this migration.

Later demo checks are recorded in the [2026-11-01 build investigation](fpgatool-demo-build-investigation.md)
and the recovered [Basys 3 hardware checklist](fpgatool-basys3-hardware-validation.md).
Those distinguish the prior agent's physical observations from independently
verified compiler blockers and remaining timing qualification.

## Continuation on 2026-11-11

The working tree contained the documented QSPI/reset, filename-reader parser,
and filesystem-console timing fixes plus their regression tests. Before further
migration, all **99 source/toolchain input hashes and all five bitstream/report
pairs** in the retained build manifest were independently checked: no mismatches.
The manifest is now retained in source control as
[the build evidence](evidence/fpgatool-demo-builds.json), rather than existing
only under an ignored build directory. This verification does not constitute a
new physical-board test.

The complete root `./fpga test` suite was rerun on 2026-11-11 and passed
**245 Python tests and 12 Node tests**. The transcript is retained locally as
`.migration-backups/fpgatool-2026-11-11-tests.log`. Together with the verified
saved routed-build evidence, this closes the software checkpoint for the
pending demo fixes without rebuilding or overwriting qualified artifacts.

Before continuing, verified recovery bundles, a binary working-tree diff, and an
archive of untracked work were saved under `.migration-backups/2026-11-11/`.
The unrelated in-progress `apps/a-liar/` work remains outside the migration
commits. Original sibling repositories and qualified artifacts remain intact.

## Explicitly deferred

- Importing Anana Regular, Raster Engine, or Asgard.
- Lifting the current fpgatool source-location restriction for future project targets and introducing the workspace target registry.
- Extracting shared hardware from `tools/fpgatool/examples/hardware/` or board facts from `tools/fpgatool/boards/`.
- Reconciling Asgard's differing compiler pins/patches or vendoring PipelineC.
- Qualifying new routed/physical FPGA builds. The verified blink build is a build-flow smoke test, not a blanket hardware qualification.
