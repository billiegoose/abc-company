# Raster Engine import and validation manifest

Date: 2026-11-11

Status: Software, native simulation, and representative routed-build gate
accepted. The baked target passed a user-authorized physical display check on 2026-11-12.

## Source and history

| Item | Identity |
| --- | --- |
| Source | `https://github.com/billiegoose/raster-engine` via `../raster-engine` |
| Original source tip | `77d0dc9873ea8ce93c2060c4d0b4eab0a3bd861f` |
| Destination | `projects/raster-engine/` |
| Unsquashed subtree import | `551b8cef7369a3499f0a9a9ef8ac1065e25b747b` |
| Source root / initial imported tree | `5c3b10ff010cad2fa32c07c09003b6d0318bcb76` |
| Active-work snapshot | `d0c2396` |
| Baseline tag | `imports/raster-engine/baseline` |

The initial tree IDs matched, and the original source tip remains an ancestor.
All six source refs, including four local Codex checkpoints, are retained under
`refs/archive/raster-engine/*`. No refs have been pushed remotely; retain these
archive refs explicitly when publishing. The active-work snapshot preserves
23 modified and 10 new files, including the RFV2 asset, adapters, shared-file
reload work, tests, and architecture notes. Every included source file was
compared byte for byte with the original checkout before integration changes.

Verified bundles, ref/status inventories, the binary working-tree diff,
untracked sources, and an archive/hash inventory of 185 source build artifacts
are saved under `.migration-backups/2026-11-11/`. Original source and artifacts
remain in place. The unrelated `apps/a-liar` work is not part of this import.

## Baseline and font boundaries

See [the preflight investigation](raster-engine-preflight.md) for the initially
failing plain Python discovery and the exact dependency diagnosis. A configured
source baseline passed **126 Bun tests, 50 software tests, and 61 native test
invocations**. The last count includes repeated imported base classes and five
host format tests, rather than 61 distinct hardware cases.

The legacy Python text oracle is now pinned in
`testdata/legacy_font_oracle` with original/adapted hashes and provenance from
fpgatool `c2fcd49580c83e70840f1673914bc290a805a1cb`. Only its private import
plumbing changed; its column data and renderer algorithm did not. A retained
`imports/raster-engine/legacy-font-oracle` tag identifies that history.

The browser web font, Python legacy ROM/Unicode data, baked RX01 engine, and
active RY04/RFV2 scene engine remain distinct. No production artwork, generated
font, ROM, hardware source behavior, compiler pin, or timing database was
changed by the integration work. The scene target's isolated timing database
is not selected for the baked representative build.

## Workspace integration and current results

- `./setup raster-engine` installs Bun dependencies using the existing lockfile.
- `./fpga test --project raster-engine` runs Bun, host Python software, and the
  distinct hardware classes in a pinned child environment. Selected skips
  fail the runner; imported base-class aliases are not executed repeatedly.
- The root `./fpga test` default remains the fpgatool suites. Font checks are
  also available through `./fpga test --project anana-regular` after font setup.
- Tooling and programmer commands prefer the workspace launcher before a
  standalone PATH fallback. Font source tools locate `libs/anana-regular`.
- Existing fpgatool-local source staging is retained as an explicit transitional
  build interface, with separate action directories. It is not shared-library
  extraction or compiler unification.
- Imported Bun suite: **126 passed**. Host software suite: **52 passed**, with
  zero skips, including two new workspace integration tests.
- Focused fpgatool CLI regression suite, including project dispatch: **49 passed**.
  Programmer calls in those unit tests are mocked; their status messages are
  not evidence of physical operations.
- Amber baked export: **103,180 bytes**, SHA-256
  `f214872aad2ac3c8b2dcb89ecb1bfc83ed2e6e4fc434632b37be4aec3961f8d3`.
- Amber scene export: **8,896 bytes**, SHA-256
  `4104c8583fdb26a28623cecdcd608b9f861b68699b9314dccaf724d4f69b5002`.
- Both exports are byte-identical between the original active source and the
  imported project. No checked consumer font was regenerated during comparison.

## Completed native and routed gates

- The imported runner passed all **32 distinct native hardware tests**, with
  zero skips. It covers the original 61 source invocations without repeatedly
  running imported base classes or the five format tests already run on host.
- `python3 fpga/tool.py build` completed the baked target's bitstream with the
  unchanged normal timing database and PipelineC pin. Preliminary routing passed
  at 157.26 MHz; the authoritative final pin-constrained route passed at
  **156.84 MHz against 148.5 MHz**.
- The mapped-memory audit found 37 BRAM36 blocks, including 36 run-bank blocks,
  with no payload parity lanes or unsupported native cascades.
- The review bitstream is `out/migration/raster-engine/raster_rom.bit`, SHA-256
  `2121841db78943bc5f3746a6d9f5906f9a33b48a5a83b4c12665d6e01f2160d3`.
  The exact baked scene and a labeled software-reference PNG are in the same
  directory. The reference PNG is not a hardware capture.
- [Validation evidence](evidence/raster-engine-validation.json) records source,
  bitstream, final-report, programmer-shim, and chip-database hashes. The entire
  validated build is archived at
  `.migration-backups/2026-11-11/raster-validated-build.tar.gz`.

Full transcripts and disposable export files are retained locally under
`.migration-backups/raster-*`. This gate permits starting Asgard's source
baseline. The active RFV2 scene design's full routed/physical qualification is
separate; a baked-engine build does not qualify that design.

On 2026-11-12, after explicit user authorization, the baked bitstream and amber
RX01 scene were tested on Basys 3. The user confirmed the display matched the
reference. The full 4 MiB flash was backed up first; the touched legacy data
was restored afterward. Full-flash readback is byte-identical to the backup,
and the reset command to restart the existing flash configuration succeeded.
See [physical evidence](evidence/raster-board-validation-2026-11-12.json).
This does not qualify the dynamic RFV2 scene/font path.
