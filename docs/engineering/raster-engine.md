# Raster Engine in the ANANA workspace

From the workspace root:

```sh
./setup
./setup raster-engine
./fpga test --project raster-engine
```

The project test command runs the complete Bun suite, host Python software
checks, and the distinct native hardware tests in the pinned Podman/Nix
environment. Selected tests must execute; a skipped test fails this entry point.
Imported base TestCase aliases are not run repeatedly. For focused groups:

```sh
python3 projects/raster-engine/scripts/test.py --software
python3 projects/raster-engine/scripts/test.py --hardware
```

Plain host discovery is useful during development but is not the native FPGA
gate. Python 3.12 and the patched PipelineC runtime come from the existing FPGA
environment; the host reference simulator needs only Python and Bun. No
compiler pin or timing database is changed by selecting a test group.

Run the editor from `projects/raster-engine` with `bun run dev`. The server's
FPGA programming service now locates the workspace `fpga` launcher directly;
it no longer requires a sibling checkout or a PATH symlink. Actual board
operations remain distinct from setup, builds, exports, and tests.

## Build and asset boundaries

From `projects/raster-engine`, the existing baked target is built with:

```sh
python3 fpga/tool.py build
```

Its RX01 image contains pre-rendered pixel runs. The separate `--dynamic scene`
target consumes an RY04 scene and an independent RFV2 font. The browser web font
and legacy reference text ROM remain their existing assets; the legacy text
tests use the frozen independent column oracle documented in
`testdata/legacy_font_oracle/provenance.json`. Migration does not unify the fonts.

The in-workspace fpgatool is selected before any standalone PATH fallback.
The existing source staging under `tools/fpgatool/build/raster-engine-source/`
is intentionally retained until the separately gated workspace build-source
interface is introduced. Staging copies generated inputs, not tracked tool
sources, and separates simulation and synthesis actions.

The scene target retains its specialized isolated font timing database. That
recipe must not become the default for the baked target, other demos, or
Asgard. Consult the import manifest for the exact builds tested and pending
physical qualification; a successful native simulation does not establish fit
or routed timing.
