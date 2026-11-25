# Anana Regular import and validation manifest

Date: 2026-11-11  
Status: Software and export gate accepted; no physical FPGA operation required
for this source-only font import.

The font was renamed to Anana Regular on 2026-11-25; its current home is `libs/anana-regular/`. Original import identities and validation evidence below retain their historical names.

## History and source preservation

| Item | Identity |
| --- | --- |
| Source | `https://github.com/billiegoose/red2-font` via `../red2-font` |
| Selected source commit | `6169b83ac3462b72f48ab6889669a959285a54d7` |
| Destination | `libs/red2-font/` |
| Unsquashed subtree import | `2e177d2873071fa6fe9185765826cabdede50b92` |
| Original root tree / initial imported subtree | `30158bd2d18bcd5b0d03e0dded611daa47882867` |
| Baseline tag | `refs/tags/imports/red2-font/baseline` |

The original source commit is an ancestor of the monorepo. Its authorship,
messages, IDs, and ancestry are unchanged. The initial imported subtree's tree
ID matched the source root tree exactly. All four source refs were fetched into
`refs/archive/red2-font/*`, including local heads, remote-tracking refs, and the
local Codex checkpoint ref. These archive refs must be explicitly retained when
publishing; no remote push was performed by this migration.

The source working tree was clean before and after its tests; there was no
uncommitted source snapshot to import. Tests regenerate `example.png`, which
remained identical. The original checkout, ignored exports, and virtual
environment remain intact. A complete, verified recovery bundle and ref/status
inventories are under `.migration-backups/2026-11-11/red2-font-*`.

## Integration changes after the exact import

- Root `./setup red2-font` provisions a separate Python 3.14 environment with
  the exact font dependency versions captured from the source environment.
  Original FPGA setup remains the default `./setup` / `./setup fpga` behavior.
- The font environment and outputs are ignored explicitly. No generated font
  assets were silently installed into a consuming project.
- fpgatool's two font generators discover the in-workspace foundry, retain the
  standalone sibling fallback and explicit `--font-dir`, and have focused
  layout regression coverage. Current documentation uses the monorepo paths.
- No font compiler algorithm, artwork, existing ROM/fixture, FPGA design,
  compiler pin, or timing database changed.

## Acceptance evidence

| Check | Result |
| --- | --- |
| Source `.venv/bin/python -m unittest discover -s tests -v` | 90 passed |
| Imported equivalent full suite | 90 passed |
| Source and imported `generate_font.py --export woff2,ttf,bram,v2` | Both produced all 12 output files |
| Export comparison | BRAM/RFV2 and other deterministic files byte-identical; TTF/WOFF2 decoded tables equal after normalizing only head timestamps/checksum; manifests equal except artwork absolute path |
| `v2-reference` against existing fpgatool ROM data | All generated exported constants identical to the existing checked RFV2 fixture |
| New fpgatool font-source layout tests through its pinned `test.sh` | 3 passed |
| Root setup invoked by absolute path from `/tmp` | Passed, reused the font environment |
| `bash -n setup` and setup help | Passed |
| Source status after validation | Clean |

The source interpreter reported Python 3.14.8 and the newly provisioned font
interpreter reported 3.14.7; both suites and the cross-environment asset
comparison passed. Both used Aseprite 1.3.18.6-x64 and the dependency versions
recorded in `libs/red2-font/requirements.lock`.

Durable hashes, settings, and comparison results are in
[the validation evidence](evidence/red2-font-validation.json). Full transcripts
and disposable exports are under `.migration-backups/red2-font-*`.

Physical validation will be requested when a consuming target actually changes
its font payload or hardware. This checkpoint leaves those selections intact.
