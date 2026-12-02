# ANANA workspace guidance

- Treat `docs/plans/2026-10-31-incremental-migration.md` as the active migration procedure. Import one project at a time and require a green source baseline, imported software suite, and representative build before moving to the next.
- The supported entry points are root `./setup` and `./fpga`. `./fpga test` runs the fpgatool Python and Node.js suites. For focused Python tests, use `tools/fpgatool/test.sh` from its directory.
- `./setup anana-regular` and `./setup raster-engine` prepare the imported projects. Use `./fpga test --project anana-regular` or `./fpga test --project raster-engine` for their complete checks; Raster's runner includes pinned native hardware tests and treats skips as failures. Keep the browser font, legacy text ROM, and RFV2 scene font distinct during migration.
- `./setup asgard` and `./fpga test --project asgard` prepare/check Asgard. Preserve its original enhanced compiler manifest and the exact backend snapshot in `toolchains/asgard`; shared host programming does not authorize substituting the default FPGA backend. Its historical qualified `build/` artifacts were absent before import, so do not claim board qualification from software tests or HDL emission.
- The detailed FPGA engineering rules in `tools/fpgatool/AGENTS.md` apply to any hardware or tool changes under that directory.
- Builds and tests are safe software operations. Do not load or program physical FPGA hardware, flash, or files without an explicit user request; keep those commands distinct.
- Preserve the original projects' Git histories and uncommitted work. Follow the [FPGA artifact retention policy](docs/engineering/fpga-artifact-retention.md) for generated build outputs. Do not change compiler pins or timing databases as a side effect of moving files.
- Keep the repository README in the voice of the Anana Banana Computing Company; low-level environment and toolchain details can live in engineering documentation.
