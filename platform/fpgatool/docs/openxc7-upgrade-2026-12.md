# Shared OpenXC7 upgrade (task #103)

The shared build graph uses `toolchains/fpgatool/toolchain/flake.nix` and its lock;
the root flake follows that input. `toolchains/fpgatool/toolchain.lock.toml` carries
the same OpenXC7 identity for host tooling. All three locks were updated together.

| Input | Previous revision | New revision |
| --- | --- | --- |
| openXC7/toolchain-nix | `9ab9e2d7f549e6665ccd2a3a94f75f1dafacf29f` | `4d553f85479ca7da47dd46194a992a35a83df425` |
| openXC7/nextpnr | `93b4a52731d006e1504fd6a455a5d820820e080f` | `12b4fb47e13de471fe434ef957baebbf2c090545` |
| openXC7/prjxray | `3bfaec761e45dcb27ee8d474f33f9a853fb7789b` | `5b7b4ce06e7e3c15cc8eea73ad9d31f39bfe7f48` |
| openXC7/prjxray-db | `517d66a383676cb971177ea92b0ff3b6ea6e8690` | `6ce4c9ce5126517ca7c688994629e4d2496575c7` |

The new toolchain revision was upstream main on 2026-12-13, committed
2026-12-07. It also pins prjxray to
`5b7b4ce06e7e3c15cc8eea73ad9d31f39bfe7f48` and prjxray-db to
`6ce4c9ce5126517ca7c688994629e4d2496575c7`. The nixpkgs, PipelineC and
Asgard dedicated compiler/backend identities are unchanged. Build stages,
implementation seeds and acceptance requirements are unchanged.

## Patch disposition

- Removed `openxc7-xdc-pullup-normalization.patch` and its production wiring.
  Upstream `xdc.cc` implements pull selection, Boolean validation and conflict
  rejection. Maintained constraints use `PULLUP true`, which this supports.
  Upstream also supports KEEPER. Its handling of disabled pull properties is
  not the old patch's imperative clear operation; maintained targets do not
  use that extension.
- Removed `openxc7-mmcm-fasm-with-tests.patch` and its production wiring.
  Upstream `fasm.cc` programs unused output counters, puts the filter lookup
  in TABLE, holds FILTREG1_RESERVED at 0x8, checks the multiplier before indexing,
  and selects POWER_REG for integer, fractional and fine-phase configurations.
  Upstream's documented valid multiplier range is 2..64, replacing the local
  1..64 check. Maintained target clock configurations remain within this range.
- Retained and minimally rebased the opt-in `openxc7-route-checkpoint.patch`
  and `openxc7-freeze-routing-tiles.patch`. They are still absent upstream.
  Checkpoint emission remains before LUT routing legalization and after hold
  fixes and resource-limit checks. Existing upstream fstream inclusion replaces
  the redundant patch include. This does not qualify frozen-route continuation.
- Retained the raster-only `openxc7-font-v2-timing-probe.patch` and its selection
  unchanged. Source inspection during patch review found its generator context
  differs from current upstream; the alternate timing path is not validated.
  No raster build, timing closure, calibration or repair was attempted.
- PipelineC and Pypeline patches are unrelated to this dependency upgrade and
  remain unchanged, including those consumed by Asgard.

`nextpnr-patched` remains the public package name used by existing Nix stages;
it now selects upstream nextpnr directly. The PipelineC clock-hook compatibility
front end, pure-Python FASM package and single-die Basys 3 database remain in use.

## Compatibility

The new upstream default router is Router2. Its completion marker is a checksum
and `Router2 time`, emitted after `checkRoutedDesign`, rather than Router1's
`Routing complete.`. Acceptance recognizes either unambiguous transcript and,
for Router2, additionally requires its final negotiation iteration to report
zero wire/resource overuse, timing-ripup failures and architecture binding
failures. Final setup/report agreement, modeled hold evidence, actual endpoint
connectivity, clock coverage and resource limits remain mandatory. Incomplete,
ambiguous and nonlegal Router2 transcripts are covered by rejection tests.
No implementation setting or acceptance threshold was relaxed.

The historical strict-additive manifests keep their original decoder-lock hash
as provenance, independently of the current production pin. Actual direct and
warm replay still require that exact original lock and reject the upgraded
shared decoder before running an audit. Replay of that experiment belongs at
its original source revision; its original evidence and rejection gates are
unchanged. No second toolchain installation or new experiment was introduced.

## Validation

Software qualification completed on 2026-12-13/14. All ten OpenXC7 examples,
the composed kitchen sink and the unchanged Vivado Blink example passed their
existing implementation and behavioral acceptance checks. All upgraded OpenXC7
artifacts passed setup, modeled hold, endpoint connectivity and applicable
clock, device, resource and pin checks. No target hardware or route seed changed.

- `./fpga targets --check`: 21 registrations validated.
- `./fpga test`: 723 Python tests (four Darwin-only skips in Linux), plus all
  12 Node tests passed. The Darwin module passed all seven tests on the host.
- Focused acceptance/stage tests: 26 passed, including Router2 rejection cases.
- Historical strategy regressions: 11 passed, including refusal to replay with
  the upgraded decoder. No historical continuation audit was rerun.
- Nix `architecture` and `compiler-compatibility` checks passed. The retained
  `nextpnr-route-checkpoint` package built; both patches applied without fuzz.
- `./fpga qualify --target ...`: all 12 targets below passed. Kitchen sink also
  passed its bound UART, video, user-I/O and integrated bars/black HDL proofs.

The default local Vivado receipt predates the already-merged staged Tcl adapter.
A separate task receipt was explicitly enrolled after reviewing that existing
change, and selected with `FPGATOOL_VIVADO_RECEIPT`. Its identity is
`44b2b6bb27a3c63d48b8395df065d88af44ba628e00ca8b44a66ec4a3a9ff4ac`.
The original receipt, vendor installation and Vivado scripts were unchanged.
The interrupted attempts and one guest free-space-probe timeout were retried
through normal guarded entry points; no monitoring threshold was relaxed.

Fresh physical qualification completed for all twelve artifacts on 2026-12-14. Both Blink
artifacts and all four VGA bars artifacts passed actual operator observations.
The composed kitchen sink passed exact UART echo (`414e414e4121`, 115200
8-N-1), all switch/button/LED/segment controls, and stable 1080p video with
mouse motion, edges and all three mouse buttons. The operator confirmed both
kitchen-sink checklists: "Pass: all controls match" and "Pass: video and mouse
match". Exact observations and artifact identities are in target-local
`qualification.yaml` files.

The operator authorized a bounded one-hour session of volatile loads, UART
checks and read-only flash backups, with conditional CR[1] quad-enable permitted,
then explicitly renewed that scope for another hour. The initial design was
unspecified (operator: "doesn't matter"); the agreed final state is the new
kitchen sink (`ef68ae7b...`). The session was interrupted by exhausted agent
credits and intentional board unplugging while the operator moved the laptop.
The operator confirmed no files changed and no hardware fault. The 1080p image
was freshly reloaded before its passing observation.

The broker granted exclusive checkout. USB enumeration identified Digilent
FTDI `210183735787`; configuration checks identified XC7A35T IDCODE
`0x0362d093` and reported DONE. SPI, DSPI and QSPI reads passed their exact
ten-byte UART assertions, with
transport flags `01`, `05` and `19`. Independently read flash at `0x3e0000`
matched the complete 497-byte ebook fixture (SHA-256
`2ae1cecec05d341a7580d9c39e9413cd60fb874b111e4644975bfb0af35f6d80`).
Two complete 4,194,304-byte backups matched SHA-256
`49cd54b150840658c5b77c750f1584be8f3fec177726c135151d61fdf2bdc05b`.
The journal audit accepted 66 committed records with no overlap of the final
sector. That sector held the old BCD 0067 record `a5006798` and otherwise erased
bytes. SR/CR were `0002`: quad enable was already set. Both read-only
preflights accepted the same original array and registers. The operator then
explicitly approved both exact array-write plans ("Approve both exact plans"):

- SPI: `4634853a4aca99b0032a0d0e6f96b4b6731ef943c6ff2b658cc13149cc6acf76`.
- QSPI: `f46ebd7fe468f7fea3b2e923116ad1880ed901718c717929f1014d13238e3385`.

Both approved cycles passed under broker admission, each within its bounded
1,820-second operation. Each sent `Q14SAVE!` exactly once, saved BCD 2468
(`a52468b3`), independently verified the exact full-array mutation, reloaded the
same volatile firmware and verified persistence. SPI save/reload flags were
`01`/`01`; QSPI flags were `39`/`19`. Written and reloaded arrays had SHA-256
`6c2d498664e64fbddeb446fd458e759296b377317e4faa5441c2008491404b6a`.
Each recovery restored the final sector's original bytes and independently
verified the entire original 4 MiB array against
`49cd54b150840658c5b77c750f1584be8f3fec177726c135151d61fdf2bdc05b`.
SR/CR stayed `0002` throughout; no configuration-register update was needed.
No configuration-image programming or camera access occurred.

The agreed kitchen-sink bitstream was finally restored, its exact SHA-256
`ef68ae7bf3cb28f536b979291c43a93960da40ca7176cd3a3d28a6d0c7e24fe9`
and FPGA `isc_done 1`/`done 1` verified. The checkout was released, with no
unresolved broker operation. All applicable implementation, behavioral and
physical checks passed; no human observations remain pending. Target-local
`qualification.yaml` records bind these results to the exact artifacts below.

| Target | Exact bitstream SHA-256 |
| --- | --- |
| `examples/blink` | `43e69700bef206ee3e91b3d4c37b8365850d4377d6dbc485e1a33c6762c609f4` |
| `examples/blink-vivado` | `2b0ac77483978f13ca21be75f08d13e95196cdcd05893d3087996b480db85a72` |
| `examples/flash-dspi-read` | `e95ecfed2d44d7b173996ff8f32ba79f12e56388682100f026ef3799932177b7` |
| `examples/flash-qspi-read` | `68e85e7012b67e2ab73959a188931be2462b8cca2fd3ca18c200ad8857b40497` |
| `examples/flash-qspi-write` | `012dac477ddeb1764402d58caec6390f77f4900ea597fbb034c61e1a3678f19d` |
| `examples/flash-spi-read` | `f33911251cf1046918ded4b572da81a3131c8942d1a01c62d7aa13c24819c5dd` |
| `examples/flash-spi-write` | `077304d0cd3bd40a1bea8d7731e2356d9340a41da03eba507afae6ed1acaedd3` |
| `examples/vga-1080p-bars` | `7f2e7b84f04a0c76993d5da4bd475e8407886e36bf083d762bac97d7d6074dec` |
| `examples/vga-480p-bars` | `f3c39edc84ded990b95bc071561950b36f1f11ab734dea9be8f9fe9a2ae9ee89` |
| `examples/vga-600p-bars` | `85ad9dc2e52b24c9f0dd30bbdd6cd14e82096daad96869130196f891b9331f49` |
| `examples/vga-720p-bars` | `df6527769784b393e34a88e1be9ed9de07e65672eb47b23f4b13e83b4f1ec523` |
| `fpgatool/kitchen-sink-composed` | `ef68ae7bf3cb28f536b979291c43a93960da40ca7176cd3a3d28a6d0c7e24fe9` |

Acceptance is limited to the maintained `examples/*` targets and composed
kitchen sink. Raster qualification is not an upgrade gate. No known runtime
failure under the new toolchain is claimed without a build or observation.
