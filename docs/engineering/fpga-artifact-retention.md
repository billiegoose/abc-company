# FPGA artifact retention

Once a recipe can reproduce a physically qualified configuration from preserved
inputs, its bitstreams and intermediate outputs are disposable. Keep the
recipe and toolchain available so the configuration can be rebuilt on demand.

## Keep in the engineering record

- Record the source revision and all build inputs, including constraints,
  preparation scripts, and any scene, font, or memory initialization inputs.
  Capture any build-specific inputs that existed only in a staging directory.
- Preserve the exact toolchain and timing database through recoverable pins,
  patches, and snapshots. Record the build command, board and device, clocks,
  synthesis and routing options, seeds, and any post-processing steps.
- Keep a compact qualification record with the configuration payload hash,
  relevant resource and timing results including hold, and the physical test
  outcome. Use a fresh build to verify the recipe against the qualified payload
  before treating the original outputs as disposable. A timestamp in the
  bitstream header may change the whole-file hash without changing the
  configuration payload.

## Reclaim storage

Remove inactive generated outputs after the inputs and reproduction result are
recorded. This includes old bitstreams, generated HDL, netlists, routing and
packing intermediates, and bulk logs once their relevant results are captured.
Local copies can be kept as temporary caches and regenerated as needed.
For registered evidence, follow the [shared storage retirement procedure](../../tools/fpgatool/docs/storage-retention.md#eviction-and-retirement) before removing files.

If a historical build still depends on unique inputs or its reproduction is
unverified, preserve the material needed to recover and verify it before
pruning it. Historical paths in qualification records identify the original
run and may no longer exist. Use the recipe at the recorded revision when a
target has since changed or been retired.
