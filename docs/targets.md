# FPGA target migration status

Registry snapshot: 2026-12-11, including task #82 compiler parity and task #83 UART simulation migration. Qualification columns track historical milestones, not fresh exact-artifact qualification against HEAD.

Validate the complete registry without building hardware:

```sh
./fpga targets --check
./fpga targets --check --json
```

The check compares the working-tree modules with the offline Git-backed flake. Newly created Nix files must be visible to Git (`git add -N -- <file>`). Do not use a repository-wide `path:` flake reference for this check: it includes ignored build artifacts.

## Application and example targets (16)

| Target | Legacy only | Nix implemented | Nix behavioral | Nix physical | Nix only |
|---|:---:|:---:|:---:|:---:|:---:|
| `examples/blink` | — | Yes | Yes | Yes | — |
| `examples/blink-vivado` | — | Yes | Yes | — | — |
| `examples/flash-dspi-read` | — | Yes | Yes | — | Yes |
| `examples/flash-qspi-read` | — | Yes | Yes | — | Yes |
| `examples/flash-qspi-write` | — | Yes | Yes | Yes | Yes |
| `examples/flash-spi-read` | — | Yes | Yes | — | Yes |
| `examples/flash-spi-write` | — | Yes | Yes | Yes | Yes |
| `examples/vga-1080p-bars` | — | Yes | Yes | — | Yes |
| `examples/vga-480p-bars` | — | Yes | Yes | — | Yes |
| `examples/vga-600p-bars` | — | Yes | Yes | — | Yes |
| `examples/vga-720p-bars` | — | Yes | Yes | — | Yes |
| `fpgatool/kitchen-sink-composed` | — | Yes | Yes | Yes | Yes |
| `fpgatool/led-chaser` | — | Yes | Yes | Yes | Yes |
| `fpgatool/mouse-demo` | — | Yes | Yes | — | Yes |
| `fpgatool/uart-echo` | — | Yes | Yes | Yes | Yes |
| `raster-engine/runtime` | — | Yes | Yes | — | — |
| **Subtotal (16)** | **0** | **16** | **16** | **6** | **13** |

## Regression and simulation targets (5)

| Target | Legacy only | Nix implemented | Nix behavioral | Nix physical | Nix only |
|---|:---:|:---:|:---:|:---:|:---:|
| `tests/regression-suite/pypeline-parity-auto` | — | Yes | Yes | — | Yes |
| `tests/regression-suite/pypeline-parity-auto-vivado` | — | Yes | Yes | — | Yes |
| `tests/regression-suite/pypeline-parity-registers` | — | Yes | Yes | — | Yes |
| `tests/regression-suite/pypeline-parity-registers-vivado` | — | Yes | Yes | — | Yes |
| `tests/uart-text-capture` | — | N/A | Yes | N/A | Yes |
| **Subtotal (5)** | **0** | **4** | **5** | **0** | **5** |

## Overall migration

| Total targets | Legacy only | Nix implemented | Nix behavioral | Nix physical | Nix only |
|---|:---:|:---:|:---:|:---:|:---:|
| **21** | **0** | **20** | **21** | **6** | **18** |

All registered regression and simulation targets now have Nix execution paths. Board implementation and physical qualification do not apply to the UART capture fixture. Retained ad hoc workflows and final legacy orchestration removal still require their own closeout. All four parity targets passed exact-artifact software qualification under their current IDs in task #82; physical observations remain pending. See [the compiler parity qualification record](engineering/nix-compiler-parity-2026-12-11.md).

## Retired targets

The standalone `fpgatool/kitchen-sink-monolithic` registration was retired by #81. The composed kitchen sink remains canonical and retains all compatibility aliases. Historical artifacts and independent source-level tests are preserved.

The standalone `fpgatool/fault-reporter-demo` board realization is retired. The fault-reporting implementation and its component tests are retained.

The four `fpgatool/uart-font-{binary,aa,rfv2,rfv2-packed}` board demos are no longer registered. Font rendering is maintained by `raster-engine/runtime`; the standalone anti-aliased demo was experimental. Shared rendering code and source-level tests are retained where still useful. UART text capture remains a simulation fixture under `tests/uart-text-capture`.

## Evidence and interpretation

- The UART fixture uses an independently executable Nix capture check and simulator package. It retains a nonblank pixel-difference assertion, not exact text comparison. See [task #83 evidence](engineering/nix-simulation-2026-12-11.md).
- Nix-only means named CLI dispatch cannot fall back to legacy; it does not imply physical qualification.
- Both Blink backends passed named Nix software qualification in #81. The earlier Blink wrapper failure was a missing worktree-local Python environment. Vivado uses an explicitly enrolled alternate private-input receipt; the original receipt was not overwritten.
- All six standard targets migrated in #81 passed named Nix software qualification. UART echo additionally passed the automated exact-artifact volatile-board echo assertion. Human VGA and mouse observations remain pending. See [task #81 evidence](engineering/nix-standard-targets-2026-12-11.md).
- All five flash demos passed Nix software qualification. SPI and QSPI write also passed exact-artifact automated save/reload/restore qualification at `5c31d64` on 2026-12-11. The three read targets still lack Nix physical qualification evidence in this inventory. See the [automated hardware results](../tools/fpgatool/docs/flash-automated-write-results-2026-12-11.md).
- Sources: [Nix dispatch](../tools/fpgatool/nix_targets.py), [private Vivado dispatch](../tools/fpgatool/vivado_nix.py), [consolidation evidence](../tools/fpgatool/docs/nix-consolidation-74.md), [Vivado migration](engineering/nix-vivado-integration-2026-12-09.md), and retained local qualification records.
