# Task #89 — partial legacy backend cleanup

Status: **blocked on experimental producer migration; not Nix-only completion.**

The task worktree was fast-forwarded to main at `9b210d9` (completed #88).
Before source edits, the supported storage preflight ran under the shared
maintenance lease. Internal available space was 33,053,204,480 bytes before
and 33,051,754,496 afterward; external space was 30,213,337,088 bytes throughout.
No eligible artifacts were reclaimed. Unreleased worktrees and an unsafe or
missing fixture attempt record were held. Both pools remained above 20 GB.

## Completed deletions

- Removed the retired monolithic kitchen-sink source and its compiler-test
  inventory entry; the linked machine, aliases, reusable components and historical
  evidence remain unchanged.
- Removed the unreferenced container build-directory helper.
- Removed obsolete named-attempt integration and its exclusive compiler and
  acceptance recording helpers from the retained experimental raster adapter.
  The active experiment's existing pack gate is unchanged. The canonical Nix
  acceptance implementation and its transform/resource checks are retained.

## Remaining live dependencies

The completed #84 task established explicit development modules, but its
`tools/fpgatool/docs/nix-t11-command-inventory.md` explicitly deferred these
producer migrations to T11. Removing the remaining scripts now would break
maintained commands. The following are outstanding:

| Caller | Required replacement |
| --- | --- |
| Raster `fpga/tool.py` and `demand_tool.py` | Immutable staged source and asset closure through the shared Nix development graph, preserving corrected timing and memory audits; publish exact accepted artifact and report identities. |
| Raster `fpga/reseed.py` | Reuse the exact mapped bundle with typed seed, timing-ripup and timing-weight options, and gate packing on the corresponding accepted route. |
| Amber `experiments/amber-components/build.py` | Preserve all parameterized overlays, static/boot/flash/runtime variants, padding selections, font/entrant/MMCM checks and required clocks through shared stages. |
| `experiments/entrant-bram-probe/build.py` | Explicit variant-specific transform selection and physical BRAM checks instead of copied and rewritten shell profiles. |
| Raster Vivado benchmark | Consume and validate the immutable Nix elaboration bundle rather than mutable legacy RTL handoffs. |
| `toolchain/build-font-demo-with-corrected-timing.sh` | Typed development recipes for both font variants, preserving route seed selection, corrected DB and final timing/BRAM gates. |
| Unregistered diagnostic and original demo sources | Verified explicit development modules and updated maintained command documentation. |
| Additive reference/checkpoint experiments | Verify shared-stage replacements preserve exact ownership and failure semantics before deleting direct experiment scripts. |

`run_raster_openxc7`, `build-pipelinec.sh` and the split raster scripts remain
live. The legacy final timing validator is also still called by the font
wrapper. Native simulation, test setup and shell callers still use the pinned
compiler checkout helpers; these are not dead code. The private Vivado backend
was left byte-identical because its execution scripts are part of the enrolled
private-input identity. Do not silently invalidate that enrollment to delete an
unused handoff branch.

No experimental replacement is claimed verified, and the final Nix-only
architecture acceptance criteria remain unmet. Do not retire the remaining
producers or weaken their acceptance gates merely to satisfy a reference audit.

## Verification

- 148 selected host tests passed: fpgatool, source build, raster timing,
  UART font mapping, Vivado backend/Nix/private identity, storage reclamation,
  Python source closure and CLI. Hardware commands in these unit tests were mocked.
- `./fpga targets --check`: all 21 targets validated against the Git-backed flake.
- Repository-wide executable reference search found no remaining references to
  the deleted helpers. Kitchen-sink source-name references are retirement guards
  or historical documentation.
- `git diff --check HEAD` passed. No physical hardware operations or new
  bitstream builds were performed. Compiler pins, timing database inputs,
  Asgard, and protected historical evidence were not modified.
