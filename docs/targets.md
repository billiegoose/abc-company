# FPGA target migration status

Registry snapshot: 2026-12-11, based on `5c31d64` and the successful automated flash write qualification. Qualification columns track historical milestones, not fresh exact-artifact qualification against HEAD.

Validate the complete registry without building hardware:

```sh
./fpga targets --check
./fpga targets --check --json
```

The check compares the working-tree modules with the offline Git-backed flake. Newly created Nix files must be visible to Git (`git add -N -- <file>`). Do not use a repository-wide `path:` flake reference for this check: it includes ignored build artifacts.

## Application and example targets (17)

| Target | Legacy only | Nix implemented | Nix behavioral | Nix physical | Nix only |
|---|:---:|:---:|:---:|:---:|:---:|
| `examples/blink` | — | Yes | Partial | Yes | — |
| `examples/blink-vivado` | — | Yes | Partial | — | — |
| `examples/flash-dspi-read` | — | Yes | Yes | — | Yes |
| `examples/flash-qspi-read` | — | Yes | Yes | — | Yes |
| `examples/flash-qspi-write` | — | Yes | Yes | Yes | Yes |
| `examples/flash-spi-read` | — | Yes | Yes | — | Yes |
| `examples/flash-spi-write` | — | Yes | Yes | Yes | Yes |
| `examples/vga-1080p-bars` | Yes | — | — | — | — |
| `examples/vga-480p-bars` | Yes | — | — | — | — |
| `examples/vga-600p-bars` | Yes | — | — | — | — |
| `examples/vga-720p-bars` | Yes | — | — | — | — |
| `fpgatool/kitchen-sink-composed` | — | Yes | Yes | Yes | Yes |
| `fpgatool/kitchen-sink-monolithic` | Yes | — | — | — | — |
| `fpgatool/led-chaser` | — | Yes | Yes | Yes | Yes |
| `fpgatool/mouse-demo` | Yes | — | — | — | — |
| `fpgatool/uart-echo` | Yes | — | — | — | — |
| `raster-engine/runtime` | — | Yes | Yes | — | — |
| **Subtotal (17)** | **7** | **10** | **8** | **5** | **7** |

## Regression and simulation targets (5)

| Target | Legacy only | Nix implemented | Nix behavioral | Nix physical | Nix only |
|---|:---:|:---:|:---:|:---:|:---:|
| `tests/regression-suite/pypeline-parity-auto` | Yes | — | — | — | — |
| `tests/regression-suite/pypeline-parity-auto-vivado` | — | Yes | Yes | — | — |
| `tests/regression-suite/pypeline-parity-registers` | Yes | — | — | — | — |
| `tests/regression-suite/pypeline-parity-registers-vivado` | — | Yes | Yes | — | — |
| `tests/uart-text-capture` | Yes | — | — | N/A | — |
| **Subtotal (5)** | **3** | **2** | **2** | **0** | **0** |

## Overall migration

| Total targets | Legacy only | Nix implemented | Nix behavioral | Nix physical | Nix only |
|---|:---:|:---:|:---:|:---:|:---:|
| **22** | **10** | **12** | **10** | **5** | **7** |

All remaining test targets are included in migration scope: the legacy build pipeline cannot be removed until their required build/simulation paths are migrated too. The two Vivado parity fixtures have historical Nix qualification evidence under their former IDs; the new IDs must be requalified.

## Retired targets

The standalone `fpgatool/fault-reporter-demo` board realization is retired. The fault-reporting implementation and its component tests are retained.

The four `fpgatool/uart-font-{binary,aa,rfv2,rfv2-packed}` board demos are no longer registered. Font rendering is maintained by `raster-engine/runtime`; the standalone anti-aliased demo was experimental. Shared rendering code and source-level tests are retained where still useful. UART text capture remains a simulation fixture under `tests/uart-text-capture`.

## Evidence and interpretation

- Nix-only means named CLI dispatch cannot fall back to legacy; it does not imply physical qualification.
- Blink passed supervised physical testing; its named behavioral wrapper failed. Blink Vivado has implementation replay but no confirmed complete named behavioral qualification.
- UART components have Nix synthesis and behavioral checks, but the named UART echo target has no Nix dispatch.
- All five flash demos passed Nix software qualification. SPI and QSPI write also passed exact-artifact automated save/reload/restore qualification at `5c31d64` on 2026-12-11. The three read targets still lack Nix physical qualification evidence in this inventory. See the [automated hardware results](../tools/fpgatool/docs/flash-automated-write-results-2026-12-11.md).
- Sources: [Nix dispatch](../tools/fpgatool/nix_targets.py), [private Vivado dispatch](../tools/fpgatool/vivado_nix.py), [consolidation evidence](../tools/fpgatool/docs/nix-consolidation-74.md), [Vivado migration](engineering/nix-vivado-integration-2026-12-09.md), and retained local qualification records.
