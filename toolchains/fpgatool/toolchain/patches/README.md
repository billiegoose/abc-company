# OpenXC7 patches

The shared toolchain is pinned in `../flake.nix`, `../flake.lock`, the root
`flake.lock` and `../../toolchain.lock.toml`. See
[the December 2026 upgrade record](../../../../platform/fpgatool/docs/openxc7-upgrade-2026-12.md).

- Removed `openxc7-xdc-pullup-normalization.patch`: upstream nextpnr
  `12b4fb47e13de471fe434ef957baebbf2c090545` handles XDC pull selection and
  validation, including the `PULLUP true` constraints used by maintained targets.
- Removed `openxc7-mmcm-fasm-with-tests.patch`: upstream supplies the unused
  counter, filter/table, power-register and multiplier-range fixes with tests.
  Its fractional/fine-phase power handling is more complete than the old patch.
- Retained and rebased `openxc7-route-checkpoint.patch` and
  `openxc7-freeze-routing-tiles.patch` for the opt-in frozen-route experiment.
  They are not part of the production nextpnr package. Checkpoints remain
  before LUT routing legalization and after hold fixing and resource checks.
- Retained `openxc7-font-v2-timing-probe.patch` and its raster-only selection
  unchanged. The upgrade does not repair or qualify the alternate raster path.

The shared `nextpnr-patched` package name remains an alias for upstream nextpnr
so existing Nix stages continue to use one authoritative toolchain.

# PipelineC patches

`pypeline-boolop-instance-names.patch` disambiguates compiler-generated BoolOp
truthiness comparisons from source comparisons sharing the same source span.

`pypeline-red2-enhancements.patch` adds priority-preserving lowering for pure
runtime elif chains and software comparison operator lowering. Apply it **after**
the BoolOp patch. The current pair targets upstream
`2fe880d19852b8df0df1aae00f469c8be6fe8ce1`. The previous pair, based on
`d991e1f931a2303e3daa4f6256755f3ab47dd9c3`, remains available at fpgatool commit
`fa94add` for reproducing the original LUT experiments.

Asgard's `scripts/setup_pipelinec.py` consumes this pair through its fpgatool
submodule and verifies patch and compiler file hashes. The RED2 patch is not
automatically applied by fpgatool's board build script. That build retains its
independent PipelineC pin in `toolchain.lock.toml`.

The pair replaces Asgard's former combined `red2-enhancements.patch`; do not
apply that combined patch as well. Updating the fork's default branch does not
update either project's pinned compiler.

The upstream port drops the old name-resolution compatibility hunks because
upstream already has the resulting lookup order, including support for injected
design parameters. Priority selection, clock-enable gating, and software
comparison changes are retained.

`../tests/check_red2_compiler.py` compares 31 native/VHDL trace rows and requires
both simulations to reach `sim_finish`. It covers overlapping predicates,
disabled parent enables, pre-chain values, aggregate writes, BoolOp instance
names, and signed/mixed-width software comparisons. With NVC installed:

```sh
python toolchain/tests/check_red2_compiler.py \
  --compiler /path/to/enhanced/PipelineC --out /tmp/red2-compiler-check
```

Pass `--nvc-command 'podman run ... nvc'` to use a container with the output
directory mounted at the same absolute path used by the runner.

`pipelinec-shared-wire-reader-order.patch` sorts the reader-instance set at
the point of direct shared-global wire VHDL emission. The pinned simulation
and development runtime overlays that module (including its source and patch
in the runtime cache key). This preserves the actual connections and the
original integrated JTAG RTL manifest across Python hash seeds; it does not
change the production compiler pin or the Nix stage implementation.
