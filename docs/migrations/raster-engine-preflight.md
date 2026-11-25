# Raster Engine source preflight

Date: 2026-11-11

This records source-baseline investigation before importing Raster Engine.
The original sibling checkout is intentionally left unchanged.

## Preserve the distinct font consumers

| Consumer | Existing representation | Migration policy |
| --- | --- | --- |
| Browser editor | Copied RED2 TTF/WOFF2, coverage manifest, and preview-only missing-glyph mapping | Preserve existing assets; do not regenerate implicitly. |
| Python reference text rasterizer | Legacy ASCII row ROM plus separately generated Unicode/box-drawing data | Preserve ROM contents and placement semantics; use a matching independent oracle. |
| Baked FPGA target | RX01 pixel-run image produced by the reference rasterizer | No separate font loader; do not describe this target as an RFV2 font consumer. |
| Active scene FPGA target | RY04 scene program and a separate RFV2 font, including uncommitted adapters and shared file-service reload work | Preserve the active work, its asset binary, and qualification status; validate it separately from the baked target. |

The user confirmed that the browser font may have advanced independently of
the FPGA work. Migration is not authorization to unify these representations,
update artwork, change kerning, or replace selected font binaries.

## Initial tests and dependency mismatch

- Source commit: `77d0dc9873ea8ce93c2060c4d0b4eab0a3bd861f`, plus the existing
  modified and untracked FPGA work.
- `bun test`: **126 passed**, zero failures.
- Plain host `python3 -m unittest discover -p 'test_*.py' -v`: 88 discovered,
  five failures, two import errors, 36 skips. This is not a green baseline.
- The optional text oracle reads the moving sibling fpgatool checkout. Its
  descriptor format changed from validity bit 18 / width shift 10 to bit 19 /
  width shift 11. Its font data and advances also changed. Updating only masks
  would not restore an independent oracle for Raster's retained legacy ROM.
- Selecting the historical oracle at fpgatool
  `c2fcd49580c83e70840f1673914bc290a805a1cb`, before that format change, makes
  all **15 unmodified text tests** pass against Raster's original production
  modules. All **50 host software tests** pass with that dependency selection.
  The diagnostic copy changes only where tests find their historical dependency;
  it does not change their assertions or Raster's source/ROM files.
- The two import errors arise when native FPGA tests are discovered without
  Pypeline: one module references a conditionally imported `WIDTH` in a default
  argument; another imports Pypeline unconditionally. Native tests require the
  pinned runtime, and skipped tests must not substitute for running that suite.

## Preservation and remaining gate

Verified Git bundles, all source refs, a binary working-tree diff, an archive of
untracked sources, and an archive/hash inventory of **185 existing build
artifacts** are retained under `.migration-backups/2026-11-11/raster-engine-*`.
The working-tree diff was rehashed after testing and remains unchanged.

The native hardware tests passed **61 invocations with zero skips** against the
original Raster source mounted read-only, using the already validated fpgatool
PipelineC pin and Nix simulation environment. That invocation includes imported
base TestCase aliases and five host format tests; the imported runner selects
the distinct hardware classes once. This completes the configured source
baseline, permitting the unsquashed import. A permanent
import must make the legacy oracle dependency explicit, expose software and
native test modes, and compare representative outputs/builds without upgrading
fonts or changing compiler/timing profiles. Physical validation will be requested
only with a specific built target and defined expected behavior.
