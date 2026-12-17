# Historical Raster regression scenes

These are immutable editor-source inputs, recovered without normalization from
commit `5d8b3549276e69a62bc6c8205628ba994dd9b1e6` (the parent of the December 13
Amber artwork edit `63b29d3b`), under `projects/raster-engine/scenes/`.

| File | Original Git blob | SHA-256 |
| --- | --- | --- |
| amber-components.json | `33d37bbc628d4b1afb0907f14f78b20275b458f0` | `139e1999bab274e4d1ab74be388e3ee9960435152f6724d75751e1e8b3537e95` |
| paint.json | `daa0f5318bc4fd98a5d26c2afc0d6c06a867d3a3` | `7a6a3c6975a3939fedf17768389040b1d291b2baef692998ab38369e1275581e` |
| breakout.json | `77f273301aa3bf788fef94e868c205d4ce04e434` | `d6fce5456c88b8dbe28c00174592a5ab4ace4e68ca8f4e34c491f36739fb00fe` |

Amber's existing RDC1 expectation is independently recorded in
`docs/engineering/raster-filesystem-handoff-2026-11-28.md`; Paint's RDC2
expectation is recorded in `docs/engineering/raster-moving-endpoint-retirement-2026-12-01.md`.
Breakout preserves the existing expanded-radius regression corpus.

Use these inputs for historical binary, pixel, geometry and timing regressions.
Editable artwork and editor smoke checks belong in `scenes/`. Do not update
these fixtures or their expected values merely because a demo changes.
