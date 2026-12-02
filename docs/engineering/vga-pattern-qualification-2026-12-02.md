# Four VGA test patterns — fresh qualification, 2026-12-02

Task #12; build and qualification source commit `13e5a7bc99add7a76985e14f614a18f2c5654950`. Four separate maintained Basys 3 recipes, pinned OpenXC7/PipelineC, auto-pipelined synthesis, default seed 1, unchanged firmware and pixel rates. All implementation, behavioral and physical gates passed.

## Timing and implementation

| Resolution | Pixel MHz | Nominal refresh Hz | Required fabric MHz | Achieved MHz | Modeled hold violations | LUTs | FFs |
| --- | ---: | ---: | ---: | ---: | ---: | ---: | ---: |
| 640x480 | 25 | 59.52 | 100.000 | 220.46 | 0 | 105 | 36 |
| 800x600 | 40 | 60.32 | 40.000 | 208.90 | 0 | 109 | 37 |
| 1280x720 | 74.25 | 60 | 74.250 | 226.60 | 0 | 106 | 37 |
| 1920x1080 | 148.5 | 60 | 148.500 | 193.91 | 0 | 110 | 39 |

480p uses the existing 100 MHz fabric clock with a divide-by-four pixel enable. 600p uses a single MMCM; 720p and 1080p use the existing two-stage integer MMCM chains. The reported Fmax is modeled timing headroom, not a change to the actual operating rate or vendor timing signoff. The three registered checks ran afresh for each target: six native pattern tests, ten clock-planning tests, and one compiler elaboration test covering all pattern consumers. These do not claim full-frame HDL capture. Host regression: 79 tests passed.

## Fresh physical evidence

The operator explicitly requested interactive verification in T3 chat after the volatile-only scope was explained. Each mode used its own bounded physical session under the shared Basys 3 lease. Device detection and successful volatile configuration logs, exact programmed bitstream snapshots, authorization plans, and in-window human attestations are retained. The short operator responses below were affirmative replies to the corresponding resolution/refresh, stability, seven-color and geometry checklist; they are not independent instrument measurements. No camera was used and no flash operation was requested.

| Target | Exact bitstream SHA-256 | Operator reply | Baseline |
| --- | --- | --- | --- |
| `fpgatool/vga-480p-bars` | `5cab2913c31c43ae3ac44743163f52887d2d7f18dfcda78a591722ab0920b81e` | looks perfect | [Promoted baseline](../../tools/fpgatool/targets/vga-480p-bars/baselines/fpgatool_vga_480p_bars_20261202_173258_8c944dae092a4757b0ae42f09964a807.json) |
| `fpgatool/vga-600p-bars` | `013be953375f7ce18db746dd7e32399293e64d9313f3d566468bf4b6abf241bf` | perfection | [Promoted baseline](../../tools/fpgatool/targets/vga-600p-bars/baselines/fpgatool_vga_600p_bars_20261202_174004_b7a5d658064d4e01b3b59644efc8da7c.json) |
| `fpgatool/vga-720p-bars` | `0ae3992f86d911b8e87cbf20bc55d6cc8aa4a648e9e458c52ff4c21c98218397` | :thumbsup: | [Promoted baseline](../../tools/fpgatool/targets/vga-720p-bars/baselines/fpgatool_vga_720p_bars_20261202_174713_1320c5c8e1ad443eaabf4ea1f050d3cb.json) |
| `fpgatool/vga-1080p-bars` | `1c5b09f8ef865439075e1f2a7f0903cee7998b911ae14c5afc20f763f883e6e8` | yes it does! | [Promoted baseline](../../tools/fpgatool/targets/vga-1080p-bars/baselines/fpgatool_vga_1080p_bars_20261202_175543_2afac527311f4aa399b4c383177205c3.json) |

Full retained evidence paths below are relative to `tools/fpgatool/build/` in the Task #12 worktree. These ignored output trees are local evidence, not committed build products. The committed compact baselines bind their digests and attempt IDs.

### 480p

- Build: `basys3/fpgatool_vga_480p_bars_20261202_173258_211c2c1fae4a48a0ab54d31350cb66b5/build-manifest.json`
- Qualification: `qualification/basys3/fpgatool_vga_480p_bars_20261202_173258_8c944dae092a4757b0ae42f09964a807/qualification.json`
- Physical session: `physical-qualification/basys3/batch_20261202_181552_754ea112c43f46769f917ced438cc2bb/physical.json`
- Attestation timestamp: `2026-12-02T18:16:44.930859+00:00`

### 600p

- Build: `basys3/fpgatool_vga_600p_bars_20261202_174005_0f7cc61d9ee543908139bf041d6bab84/build-manifest.json`
- Qualification: `qualification/basys3/fpgatool_vga_600p_bars_20261202_174004_b7a5d658064d4e01b3b59644efc8da7c/qualification.json`
- Physical session: `physical-qualification/basys3/batch_20261202_181719_d29ad3edba234f728aba3497cbfd89a9/physical.json`
- Attestation timestamp: `2026-12-02T18:18:10.097797+00:00`

### 720p

- Build: `basys3/fpgatool_vga_720p_bars_20261202_174714_f5695d4c92a34946a6cc05ef343e4ba0/build-manifest.json`
- Qualification: `qualification/basys3/fpgatool_vga_720p_bars_20261202_174713_1320c5c8e1ad443eaabf4ea1f050d3cb/qualification.json`
- Physical session: `physical-qualification/basys3/batch_20261202_181819_6a1d958e1b6542a3aaae6c35ca4dc1c6/physical.json`
- Attestation timestamp: `2026-12-02T18:19:29.898000+00:00`

### 1080p

- Build: `basys3/fpgatool_vga_1080p_bars_20261202_175543_a9ff61623bbd476d8dbbfb9bc1036c54/build-manifest.json`
- Qualification: `qualification/basys3/fpgatool_vga_1080p_bars_20261202_175543_2afac527311f4aa399b4c383177205c3/qualification.json`
- Physical session: `physical-qualification/basys3/batch_20261202_181940_5d89be658a874f8e8a3d325f62c38a61/physical.json`
- Attestation timestamp: `2026-12-02T18:20:32.241883+00:00`

## Historical evidence and final state

The November 1 [historical checklist](../migrations/fpgatool-basys3-hardware-validation.md) is reference only. Its lower-resolution camera observations did not fully verify colors, and it does not identify these fresh bitstreams. No historical result was substituted for a current physical test.

All four promotions executed at the original clean source commit; the newly created baseline files were temporarily held in the ignored build directory between promotions to preserve the original clean-checkout gate, then restored unchanged. No verification guard was bypassed. The physical runner left 1080p running in volatile SRAM. Its board lease was released. The earlier build-capacity lease was reconciled and released after all four builds: 72,320,999,424 charged bytes, growth 1,189,576,704 bytes, 28,774,805,504 host free bytes (before the small physical snapshots). No existing retained evidence was deleted. Other tasks may subsequently acquire the shared leases.
