# ANANA workspace architecture

This is the maintained ownership and navigation map after migrations #105 and #107–#110. Dated migration reports, plans, qualification YAML and engineering evidence describe their recorded revisions, not current operating instructions.

## Ownership and dependencies

```mermaid
flowchart TD
    CLI[Root fpga / setup] --> HOST[platform/fpgatool]
    HOST --> CONTRACT[platform/fpga_contracts]
    HOST --> NIX[nix: typed targets and stages]
    CONTRACT --> BOARD[hardware/boards]
    NIX --> BOARD
    NIX --> IP[hardware/python and components]
    NIX --> TC[toolchains/fpgatool]
    NIX --> FW[Raster firmware and explicit preparation inputs]
    FW --> IP
    FW --> BOARD
    FW --> FONT[Font exports]
    RASTER[Raster browser / HTTP / compiler] --> FONT
    RASTER --> HOST
    ATLAS[Filesystem visualizer] --> FONT
    HOST --> BROKER[Headless lab broker]
    APP[APPLEPIE] --> BROKER
```

Arrows represent principal ownership/consumption relationships, not an exhaustive import graph. The Nix stage DAG and host lifecycle dependencies are different graphs. Neither requires an FPGA or camera for software evaluation.

| Owner | Responsibility and maintained entry point |
| --- | --- |
| `platform/fpgatool` | [Host CLI, examples, simulation and qualification](../../platform/fpgatool/README.md) |
| `hardware` | [Compiler-visible IP, components, Basys 3 bindings](../../hardware/README.md) |
| `toolchains/fpgatool` | [Pinned compiler and implementation scripts](../../toolchains/fpgatool/README.md) |
| `nix` | [Typed target registry](../targets.md), schemas, stage graph and checks |
| `platform/fpga_contracts` | Shared exceptions and board configuration contract |
| `platform/lab_broker` | [Exclusive lab admission and durable activity](../../platform/lab_broker/README.md) |
| `apps/applepie` | [Native camera and operator application](../../apps/applepie/README.md), not a second broker |
| `platform/filesystem_visualizer` | [Flash Atlas](../../platform/filesystem_visualizer/README.md) |
| `projects/raster-engine` | [Display apparatus](../../projects/raster-engine/README.md): browser, shared scene model, HTTP, compiler, FPGA libraries, production firmware |
| `projects/font` | [Foundry](../../projects/font/README.md): artwork, generation and canonical exports |
| `projects/anana-i` | [Machine research](../../projects/anana-i/README.md) |

Asgard and its dedicated backend remain outside this migration.

## Build and authority boundaries

```mermaid
flowchart LR
    P[Prepare/source] --> E[Elaborate] --> M[Map] --> R[Route] --> A[Accept] --> S[Pack] --> Q[Software qualification]
    C[Independent components] --> L[Logical link] --> R
```

The typed registry selects the authoritative graph. Private Vivado uses a verified local installation boundary; logical linking is not proof of frozen physical implementation. Compilation consumes explicitly declared semantic inputs, not the host CLI or all tracked repository files. Host provenance, capacity admission, recovery and qualification are separate contracts. Physical effects require separate operator authorization and broker admission; historical qualification is tied to exact recorded artifacts.

Read the [target module guide](../../platform/fpgatool/docs/nix-target-modules.md), [developer workflow](../../platform/fpgatool/docs/nix-developer.md), [storage policy](../../platform/fpgatool/docs/storage-retention.md), [qualification contract](../../platform/fpgatool/docs/qualification.md), and [lab checkout contract](../../platform/fpgatool/docs/applepie-lease.md) for current procedures.

## Compatibility and retained research

- Root `./fpga` and `./setup` remain supported; source aliases select canonical recipes. `tools/fpgatool` retains the Asgard-facing launcher and lab documentation bridge. Historical storage paths remain recognizable without moving or deleting evidence.
- Python hardware package names `hardware` and `fpgatool_board` survive relocation. Compiler source manifests remain explicit. Historical replay translates only the previously reviewed RTL source names, not machine hashes or admission verdicts.
- Raster retains legacy browser routes and generator imports; `fonts` points to canonical foundry exports. Font artwork symlinks and publication commands remain compatible. Flash Atlas consumes the canonical WOFF2.
- Amber Components retains preparation and simulation replay, legacy staging sources and qualification dependencies. Its retired board build actions are historical. Entrant BRAM remains a supported Nix-backed reproducer. Additive strict-preservation replay and Nix development fixtures remain active. Multi-font switching and X-program analysis retain documented reproduction commands. No experiment is moved merely because it is outside production.

## Records

The [phase-one audit](repository-migration-phase-one.md), [hardware relocation](repository-migration-phase-two.md), [Raster layout record](../engineering/raster-source-layout-2026-12-16.md), and [font organization](font-project-organization.md) preserve individual migration decisions. See [engineering records](../engineering/) and [historical migration evidence](../migrations/) for recorded artifact identities and observations. Do not rewrite historical paths or promote an old physical result to current HEAD.

The [final migration closeout](repository-migration-closeout.md) records the refreshed dependency audit, cache isolation and regression results, including outstanding failures.
