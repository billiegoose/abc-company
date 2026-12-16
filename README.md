# ANANA

**Anana Banana Computing Company**

*Experimental Systems Division*

ANANA maintains that computing equipment should remain comprehensible to the people operating it. Our engineering laboratory is therefore pleased to present a growing collection of programmable machines, display apparatus, and remarkably small computers.

## The engineering desk

The `fpga` desk is our supported interface for building, testing, simulating, and programming the company's FPGA designs. The first supported board is the Digilent Basys 3.

From the repository root:

```sh
./setup
./fpga test
./setup font
./setup raster-engine
./fpga test --project raster-engine
./fpga build examples/blink.py
./fpga sim examples/vga_test_bars.py --no-open
```

`./setup` prepares the native simulation and test environment. FPGA implementation uses the pinned Nix graph exclusively, with already provisioned offline inputs on Intel macOS. See the [target catalog](docs/targets.md) and [stage development guide](platform/fpgatool/docs/nix-developer.md). Provisioning is a separate capacity-admitted operation; ordinary builds do not download missing toolchains. See our [FPGA storage policy](platform/fpgatool/docs/storage-retention.md) for what we keep to reproduce qualified builds.

Tests and builds do **not** program a board. To load an existing bitstream into volatile FPGA configuration RAM, use `./fpga load PATH_TO_BITSTREAM`. To write a configuration persistently, use the separate, explicit `./fpga program PATH_TO_BITSTREAM` command.

The full command reference, board examples, host programming protocols, and toolchain recipes are documented in [the FPGA engineering manual](platform/fpgatool/README.md). The original `platform/fpgatool/fpgatool.sh` and `platform/fpgatool/test.sh` entry points remain available for compatibility and filtered test runs.

See the [workspace architecture](docs/architecture/README.md) for ownership, dependency boundaries and maintained documentation.

## Current departments

- **FPGA engineering** — `platform/fpgatool/`: host build/programming tools, examples and tests; `hardware/`: reusable hardware IP and board support; `toolchains/fpgatool/`: pinned compiler inputs.
- **Type foundry** — `projects/font/`: the company's Anana Regular lettering, font-making apparatus, and web and hardware editions. Prepare the foundry with `./setup font`; see [the foundry engineering notes](docs/engineering/anana-regular.md) for tests and exports.
- **Display apparatus** — `projects/raster-engine/`: a scene editor, reference rasterizer, and FPGA display engines. See [the display engineering notes](docs/engineering/raster-engine.md).
- **Reduction machinery** — `projects/asgard/`: THOR and RED2 models, language tools, and processor research, with its archives and thesis kept together. See [the reduction engineering notes](docs/engineering/asgard.md).
- **Corporate artwork** — `corporate_artwork/`: approved pineapple insignia and wordmark.
- **Plans** — `docs/plans/`: proposals and recorded migration decisions.

Additional departments will move into this workspace individually, with their tests passing before the next import begins.
