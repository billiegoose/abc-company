# Blink elaboration derivation — task #54

## Interface

The root flake exposes `packages.<system>.fpgatool--blink--elaborate` for the
existing Basys 3 Blink recipe (`auto-pipelined`, pinned-default OpenXC7 timing)
and `fpgatool--blink--elaborate-explicit` as a fixed-only software comparison
control. The latter is not a second production recipe. Both consume the
prepared board PipelineC package, filtered Blink source, board part and pin
constraints, and explicit pinned tool paths. The adapter executes in private
scratch with an explicit environment, one compiler job, a fixed Python hash
seed, and no mutable compiler checkout. Automatic elaboration runs the actual
OpenXC7 characterization sweep at seed 1; fixed-only elaboration skips that
sweep. Final board implementation is a separate stage in either case.

The output is a stage-manifest v1 bundle: `rtl/` (the exact ordered VHDL
closure and relative mapping script), `rtl-files.json`, `top.json`,
`clocks.json`, `clocks.py`, `pins.xdc`, `reports/` and `input-receipt.json`.
The manifest enumerates every payload file by relative path, format, size
and SHA-256, without hashing itself. The receipt records the selected board,
part, effective options, compiler revision and ordered patch hashes, actual
tool store identities, OpenXC7 and nixpkgs pins, source/adapter inventories
and constraints hash. Source/adapter inventory digests are SHA-256 over a
canonical JSON file-hash map, not NAR hashes. The derivation intentionally
excludes the recipe's routing seed, bitstream name and qualification policy.
The reviewed stage adapter is reused; the legacy positional shell path is
unchanged. Diagnostic logs are retained with private scratch aliases replaced;
log timing and other diagnostic text are not claimed to be reproducible.

The next mapping stage consumes `rtl-files.json` in its recorded order,
`top.json`, clock/constraint data, and validates artifact digests. The native
Yosys script under `rtl/top/` uses relative paths. It is not the prior native
shell script or an invitation to run an undeclared implementation step.

## Qualification performed

- Six publication contract tests and six existing isolated OpenXC7 stage
  adapter regressions passed on the host.
- Offline `nix flake check --no-build --all-systems` passed for x86_64-linux
  and aarch64-linux. This is evaluation, not realization.
- The retained December 4 Blink attempt
  `fpgatool_blink_20261204_050937_88c82535f52047af870ac82767091684`
  was used as a comparison reference. Its manifest SHA-256 is
  `6e408b9fbd639adac511f9d46c2326f4e40d8462d26877c4c03c22afb94e3c1c`.
  The ordered inventory and all 12 RTL hashes were checked against the
  original attempt manifest before creating the compact reference fixture.
  Replaying publication and independent verification of that retained RTL
  passed, including the 100 MHz clock and completed characterization record.
  This verifies the comparison machinery, not a fresh generated result.

## Initial execution gate (resolved by updated main)

The #53 storage admission rules prohibit cold realization on this host until
there is a verified tighter host allocation bound and a dedicated guest Nix
volume project quota. The existing Podman raw image has a 107,374,182,400-byte
logical capacity; host free space was approximately 47.8 GB during the resumed
run. The mandatory 20 GB reserve cannot accommodate the conservative cold
bound. The complete storage inventory was also unavailable because the UTM
data directory timed out. No capacity lease was asserted on incomplete
accounting. No second store, writable cache, quota change, cleanup, or board
operation was performed to bypass those gates.

After admission is possible, instantiate the following exact Linux outputs,
then realize their `.drv` paths using the shared-capacity Nix adapter from
#53. Transfer/instantiate the pinned input graph only under its own admitted
procedure. Use the same store for both invocations and compare their attempt
receipts (output paths, NAR hashes, closure and warm/cold decision):

```sh
nix eval --offline --raw .#packages.x86_64-linux.fpgatool--blink--elaborate.drvPath
nix eval --offline --raw .#packages.x86_64-linux.fpgatool--blink--elaborate-explicit.drvPath
nix eval --offline --raw .#checks.x86_64-linux.blink-elaboration.drvPath
```

`checks.x86_64-linux.blink-elaboration` depends on both actual bundles,
validates manifest/file hashes, compares the automatic output's exact ordered
RTL bytes against the retained supported-build reference, requires the
completed successful characterization history, imports and elaborates both
bundles with GHDL, and runs the existing native Blink counter-boundary test
through the pinned simulation environment. Any mismatch or skipped native
check fails the derivation. Repeat the identical admitted automatic build
and verify the warm cache path rather than inferring cache reuse from an
identical evaluated derivation path.

The initial comparison replay and evaluation were not implementation acceptance. The resumed live qualification below supersedes this initial blocker.


## Resumed live qualification — passed

Merged main `598275c` (quota-bounded storage policy), merge `0064148`.
The fresh shared inventory accounted for 79,472,263,168 bytes, with
47,589,556,224 bytes free and an 8,000,000,000-byte lease. The existing
project-quota Nix store was reused. Imported only 22 missing exact store
paths (68,359,136 export bytes) and subsequent small adapter updates under
the lease, with network disabled and monitored host allocation. No substitute
fetches, second store, quota changes, or board access were needed.

Two actual runtime failures exposed integration defects: a standalone Nix
stage adapter must protect its own store object rather than treating `/nix`
as its source root; Python multiprocessing requires writable `/dev/shm`.
The adapter now recognizes the independent package layout, and the execution
container explicitly mounts a bounded 64 MiB writable, non-executable tmpfs
at `/dev/shm`. The root filesystem remains read-only; network, memory, quota,
process and shutdown checks are unchanged. A live semaphore probe confirmed
this mount works. Both fixes have regression tests.

| Stage | Protected attempt | Realized output |
| --- | --- | --- |
| Automatic elaboration | `e5b51bcb893449798c2e781eb8cba618` | `/nix/store/4h060xqmbphq3lkjarhkyjjflhgh4lay-fpga-elaborate-auto-pipelined` |
| Explicit-register elaboration | `8c453a06a7094a89a53f5df77de65629` | `/nix/store/k4j7cbizrv02zz9yfg4wnifsv81aabra-fpga-elaborate-explicit-registers` |
| Qualification | `e5e1abd285da4931af111a3275aec6ef` | `/nix/store/392pbnsgm86jvfl5msg3llpmqlx1rpxj-blink-elaboration-check` |

Protected attempt directories reside under `~/.local/share/abc-company/fpga/evidence/nix/`.
The automatic stage manifest SHA-256 is
`7bb64084d05ae7cc8405e3783d9c0ed0420f46cb232fdce26ddbecfc441aaa32`;
the explicit stage manifest SHA-256 is
`be29ea2bfb3552f4aa6d5fd7623718cc057237a400365ad51d113c75db039964`.
The qualification closure SHA-256 is
`f2861bd66bee13c422ced58c6adb68c2d2f8f4aaeab3828ceae1312c9dd21eff`.

The cold automatic build succeeded, including actual characterization. Both
bundles contain 12 ordered VHDL files and the 100 MHz clock. The independent
qualification derivation verified the exact automatic RTL hashes against the
legacy fixture, verified both manifests, successfully imported and elaborated
both RTL closures with GHDL, and ran `test_half_period_and_repeated_toggle`
without skips. The check produced `Blink RTL equivalence, GHDL elaboration
and native counter boundary passed`. The explicit bundle was built by that
cold qualification and subsequently received its own protected root.

Repeating the identical automatic derivation
`/nix/store/wga6ji8ii53rh1j6gf8nrpcs5nhs4rrq-fpga-elaborate-auto-pipelined.drv`
produced warm attempt `510246d5397d44fe8c8fff06e589dab9` under the worktree's
`tools/fpgatool/build/nix-attempts/`. No build phase ran. Output path and
complete closure SHA-256 were identical to the cold attempt:
`7cbe7d5bb5af83aff03ecf4ff14ddca70d8c0dd2529f1b50eb0359f505b3c778`.
The cold operation high-water growth was 21,454,848 bytes; the warm operation
high-water growth was 4,882,432 bytes. This establishes real cache reuse,
not just stable derivation identity. The qualification was on x86_64-linux;
aarch64-linux was evaluated but not built.

Final host regression suites: 7 isolated stage tests, 25 Nix execution
admission tests, 6 publication tests, all passed. Failed live attempts retain
their diagnostics. An initial 1 GB root-registration reservation correctly
failed before writing; the subsequent adequately reserved warm registration
passed. The local semaphore-probe pre-create exception was reconciled under
the scratch lock with exact container absence verified.

## Review round 1 — independent elaboration controls

The stage constructor now takes `fixedElaboration` independently of
`synthesis`. Production Blink projects both values from its recipe, with
`fixed_elaboration` defaulting to false; the fixed-only comparison explicitly
sets it true. The supported combinations are automatic synthesis with
characterization, explicit-register synthesis with characterization (`--comb`),
and explicit-register fixed-only elaboration (`--comb --fixed-only`). Automatic
fixed-only elaboration is rejected. Both characterized modes record OpenXC7
and seed 1 and require a completed history; fixed-only receipts record null
characterization fields and reject a history. The qualification verifier also
reads the expected production modes from the recipe.

Constructor evaluation tests cover the exact command and receipt fields for all
three legal combinations and reject the illegal combination. Publisher tests
exercise explicit-register characterization, including absent/incomplete history,
and reject automatic fixed-only mode. The production recipe and its executed
command are unchanged. The revised publisher changes the store derivation
identities: the live evidence above remains historical evidence for the
previous identities, not a claim of a fresh realization of these review changes.
