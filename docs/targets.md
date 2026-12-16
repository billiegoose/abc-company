# Maintained FPGA targets

The sole authoritative build registry is [`nix/targets/default.nix`](../nix/targets/default.nix). All 21 canonical targets use Nix: 17 OpenXC7 board targets, three private Vivado board targets, and one HDL simulation fixture.

```sh
./fpga targets --check
./fpga targets --check --json
./fpga describe raster-engine/runtime
./fpga build-prod --target examples/blink
./fpga qualify --target examples/blink
```

The registry check compares the local evaluation with the offline Git-backed flake. Make new source files visible to Git before evaluation. Do not use a repository-wide `path:` flake reference, which includes ignored outputs.

## Canonical inventory

| Target | Implementation | Historical physical record |
| --- | --- | --- |
| `examples/blink` | OpenXC7 | [Passed (recorded artifact)](../nix/targets/examples/blink/qualification.yaml) |
| `examples/blink-vivado` | Private Vivado | [Passed (recorded artifact)](../nix/targets/examples/blink-vivado/qualification.yaml) |
| `examples/flash-dspi-read` | OpenXC7 | [Passed (recorded artifact)](../nix/targets/examples/flash-memory/dspi-read/qualification.yaml) |
| `examples/flash-qspi-read` | OpenXC7 | [Passed (recorded artifact)](../nix/targets/examples/flash-memory/qspi-read/qualification.yaml) |
| `examples/flash-qspi-write` | OpenXC7 | [Passed (recorded artifact)](../nix/targets/examples/flash-memory/qspi-write/qualification.yaml) |
| `examples/flash-spi-read` | OpenXC7 | [Passed (recorded artifact)](../nix/targets/examples/flash-memory/spi-read/qualification.yaml) |
| `examples/flash-spi-write` | OpenXC7 | [Passed (recorded artifact)](../nix/targets/examples/flash-memory/spi-write/qualification.yaml) |
| `examples/vga-1080p-bars` | OpenXC7 | [Passed (recorded artifact)](../nix/targets/examples/vga/1080p/qualification.yaml) |
| `examples/vga-480p-bars` | OpenXC7 | [Passed (recorded artifact)](../nix/targets/examples/vga/480p/qualification.yaml) |
| `examples/vga-600p-bars` | OpenXC7 | [Passed (recorded artifact)](../nix/targets/examples/vga/600p/qualification.yaml) |
| `examples/vga-720p-bars` | OpenXC7 | [Passed (recorded artifact)](../nix/targets/examples/vga/720p/qualification.yaml) |
| `fpgatool/kitchen-sink-composed` | OpenXC7 | [Passed (recorded artifact)](../nix/targets/fpgatool/kitchen-sink-composed/qualification.yaml) |
| `fpgatool/led-chaser` | OpenXC7 | [Passed (recorded artifact)](../nix/targets/fpgatool/led-chaser/qualification.yaml) |
| `fpgatool/mouse-demo` | OpenXC7 | [Passed (recorded artifact)](../nix/targets/fpgatool/mouse-demo/qualification.yaml) |
| `fpgatool/uart-echo` | OpenXC7 | [Passed (recorded artifact)](../nix/targets/fpgatool/uart-echo/qualification.yaml) |
| `raster-engine/runtime` | OpenXC7 | [Passed (recorded artifact)](../nix/targets/raster-engine/runtime/qualification.yaml) |
| `tests/regression-suite/pypeline-parity-auto` | OpenXC7 | [Passed (recorded artifact)](../nix/targets/tests/regression-suite/pypeline-parity-auto/qualification.yaml) |
| `tests/regression-suite/pypeline-parity-auto-vivado` | Private Vivado | [Passed (recorded artifact)](../nix/targets/tests/regression-suite/pypeline-parity-auto-vivado/qualification.yaml) |
| `tests/regression-suite/pypeline-parity-registers` | OpenXC7 | [Passed (recorded artifact)](../nix/targets/tests/regression-suite/pypeline-parity-registers/qualification.yaml) |
| `tests/regression-suite/pypeline-parity-registers-vivado` | Private Vivado | [Passed (recorded artifact)](../nix/targets/tests/regression-suite/pypeline-parity-registers-vivado/qualification.yaml) |
| `tests/uart-text-capture` | HDL simulation | Not applicable |

The December 12, 2026 records cover 23 passed physical checklist items across the 20 board targets. Each identifies its original source commit, Nix input fingerprint, bitstream SHA-256, date and observations. They do **not** qualify arbitrary rebuilds or HEAD. Software qualification is a separate exact-input operation; see [qualification](../platform/fpgatool/docs/qualification.md). The UART capture check compares stimulated and blank 1920×1080 frames, not exact text; no board image is produced.

## Compatibility aliases

| Alias | Canonical target |
| --- | --- |
| `fpgatool/kitchen-sink-demo` | `fpgatool/kitchen-sink-composed` |
| `kitchen-sink-demo` | `fpgatool/kitchen-sink-composed` |
| `kitchen-sink-composed` | `fpgatool/kitchen-sink-composed` |
| `kitchen-sink` | `fpgatool/kitchen-sink-composed` |
| `raster-engine` | `raster-engine/runtime` |

Blink and both parity modes select their explicit Vivado counterparts with `--backend vivado`. Backend selection is not a build-engine switch. The composed kitchen sink is the only maintained kitchen-sink realization.

## Retired registrations

The December 11 migration baseline contained 22 registrations; retiring `fpgatool/kitchen-sink-monolithic` leaves the 21 above. Five earlier retirements remain outside that baseline: `fpgatool/fault-reporter-demo` and `fpgatool/uart-font-{binary,aa,rfv2,rfv2-packed}`. Their useful shared source-level tests and historical findings remain; none is a maintained board registration. Raster runtime replaces the standalone font demos.

## Development and research

Use [explicit Nix development modules](../platform/fpgatool/docs/nix-development-recipes.md) for unregistered sources, and [individual flake stages](../platform/fpgatool/docs/nix-developer.md) for tracked edits and cached development. The retained entrant BRAM experiment uses the same staged graph. Independent additive checkpoint research and the separately pinned Asgard environment do not supply alternative named-target dispatch.

Build outputs and execution receipts are disposable caches, not permanent qualification archives. See [storage policy](../platform/fpgatool/docs/storage-retention.md).
