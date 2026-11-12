# Asgard migration — 2026-11-11

Software import accepted; hardware acceptance remains open.

## History and recovery

Original clean checkout: `../asgard`, commit
`01b217b9bbfbee7ece81e514c6c1f49cb9050fe2`. Unsquashed import:
`c2b6bc0da266ddd6bdc36dc7becfadca871f4601`, initial tree
`ded9f29007f80f37fb6b10700da6595c0bc6c7ba`.

Preparation commit `70d2e25ca54458fa59e8378b5647db0db70f14f0` was made in
an isolated clone and merged unsquashed at `15c6e0b`. It adds the missing pytest
root import path and removes a stale assertion for an HDL placeholder task
that upstream deliberately deleted. It does not change the processor.

All original refs, including stash and checkpoint trees, are retained beneath
`refs/archive/asgard/`; former submodule refs beneath
`refs/archive/asgard-fpgatool/`. Tags `imports/asgard/baseline`, `prepared`, and
`fpgatool` identify their source commits. Verified bundles, ref inventories,
original target artifacts and logs live in ignored `.migration-backups/2026-11-11/`.
Archive refs need explicit publication in addition to ordinary branches/tags;
no remote publication has been performed.

## Integration and pins

Use root `./setup asgard` and `./fpga test --project asgard`.
The host programmer is shared; native backend recipes remain an exact vendored
snapshot of former submodule `ad377479db8a70b027fdb096bfb8f0df308524bc` in
`toolchains/asgard`. Its toolchain tree remains
`32bf283fd6c079a2414590a218fccf07fc42c83f`; provenance records all 19 file hashes.
The enhanced frontend still uses Asgard's original manifest, three patches and
nine verified compiler fingerprints. A managed upstream cache replaces the
sibling-checkout requirement. A cold network bootstrap succeeded.

Processor/library `src/` tree remains exactly
`26f1410fb20e657d15f4ef049f86a74fdbc7da9a`.
No compiler pins, timing databases, model semantics or FPGA behavior changed.

## Validation

Raw source had 1,329 passes, one stale assertion failure and 12 collection
errors. Prepared source passed 1,417 tests; imported root entry point passed
1,419, including two workspace integration guards. Shared launcher checks
passed 50 tests. Source and imported wheels have 43 identical payload files;
installed `thor`, `abs`, and `con` each evaluate `(+ 2 3)` to 5 from outside the
checkout. The enhanced Syn CLI also evaluates it to 5.

The stronger `scripts/check_syn.py --frontend-only` gate emitted 213 VHDL
files (46,503,489 bytes), then ran native parity checks. Fifteen scalar cases,
five failure-atomic unsupported-operation cases, and four structural checks
passed. Fibonacci failed at commit 212/address 11. Original source and prepared
source reproduce the exact failure with the same verified compiler:

- Actual: `0x50a00000000000000000001`, integer 1, `closure_slot=True`.
- Expected: `0x50200000000000000000001`, integer 1, `closure_slot=False`.
- PC 10; frame stack pointer 12.

Likely cause: the detached scalar EP copy in Synth retains the closure-slot
flag (`ep_atomic_hi` mask 133169151). The Concrete implementation clears it;
upstream commit `d68e6f49897636d9ae081ba94de0379649dfd424` changed scalar
reconstruction there without porting the optimization to Synth. This is a
source diagnosis, not a validated fix. Preserve the failing case, repair and
validate it as a separate processor change before accepting hardware gates.

Generated HDL and its hash manifest are preserved in
`out/migration/asgard-frontend/`; wheel artifacts in `out/migration/asgard-*`.
Logs and the diagnostic script are under `.migration-backups/`. HDL emission is
not mapped-core or physical qualification. Historical mapped outputs were
already absent from the source checkout; available target artifacts were
backed up without claiming they qualify this build.

## Remaining acceptance

1. Fix the preexisting native Fibonacci mismatch separately and run the complete
   native gate without skips, preserving all compiler fingerprints.
2. Produce and audit a representative mapped build with the preserved profile.
3. Request physical validation only after those gates pass. No FPGA has been
   loaded, programmed or flashed during this migration.

See [validation evidence](evidence/asgard-validation.json) and
[the active procedure](../plans/2026-10-31-incremental-migration.md).
