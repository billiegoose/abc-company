# Shared OpenXC7 upgrade (task #103)

The shared build graph uses `tools/fpgatool/toolchain/flake.nix` and its lock;
the root flake follows that input. `tools/fpgatool/toolchain.lock.toml` carries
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

Validation is in progress. The 21-target registry check passes. Software,
compiler/HDL and exact implementation results will be recorded here after
execution. Physical qualification must bind new bitstreams and actual operator
observations in target-local `qualification.yaml`; previous records continue to
identify their historical artifacts until fresh qualification is completed.

Acceptance is limited to the maintained `examples/*` targets and composed
kitchen sink. Raster qualification is not an upgrade gate. No known runtime
failure under the new toolchain is claimed without a build or observation.
