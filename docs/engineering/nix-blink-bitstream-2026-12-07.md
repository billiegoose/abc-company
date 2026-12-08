# #56 — Acceptance-gated Nix Blink bitstream

Qualified on x86_64-linux in the existing offline, quota-bounded Podman Nix
store. The task branch was fast-forwarded to merged #55 (`839ae29`) before
implementation. No board access, provisioning, garbage collection, quota
change, or vendor timing signoff was performed.

## Publication contract

`packages.x86_64-linux.fpgatool--blink` and `fpgatool--blink--bitstream`
identify the same package. The graph is elaborate → map → route → accept →
pack. Acceptance is an independent derivation exposed as
`fpgatool--blink--accept`, reusing the existing native route acceptance
logic, not merely checking router exit status. Pack requires the accepted
receipt and the exact mapped and routed bundles. It validates inventories,
manifest identities, recipe digest, route seed and FASM identity before
running the native pack stage, then validates the device identity before
publishing `blink.bit`, frames, FASM, acceptance, packing log, and receipts.
The result is implementation-only, with `physicalQualification: not-performed`.
The graph assertions also establish route-seed invalidation and unchanged
upstream mapping identity. Both Linux architectures are evaluated; only
x86_64-linux was realized.

| Stage | Derivation hash prefix | Output hash prefix |
| --- | --- | --- |
| Elaborate | `fnsysggcxgb6s6yiyqk66yfjj7br6bbn` | `zzw88p39f9dwq1kzj7kkqs0bn40nlbp2` |
| Map | `71hgmzmfjyvvvz0ijfw2kfsplk618h88` | `3nbfi4kfvj50zhql47bf40qr5y5mzf6d` |
| Route | `gjlbdq7i3663n3wbg167d02w4ci947k8` | `z8k5zs815garxknxdjv1fhgr50ha84df` |
| Accept | `dx6a9b6l7pw0y6627mgbx4h68frl6lbz` | `r3xz8aznpgv3jrbkm94g172dz74dif0k` |
| Pack | `52ibzmvr2a0dp74xps6nm9y35mgj5zai` | `qws6drh2jyvf2dl59ygc6zh3ig0qm3jy` |

Final route seed 1; pinned-default timing; board clock achieved 247.096619
MHz against 100 MHz, zero modeled hold violations, 65 endpoints on 34 nets,
33 covered FFs, no exceptions. Mapped resources: 11 LUTs, 33 FFs, zero BRAM
and DSP. Device `xc7a35tcpg236-1` identity passed. These are modeled OpenXC7
results, not vendor or physical qualification.

## Measured cost, storage and cache reuse (including review round 1)

Protected evidence directories are under
`~/.local/share/abc-company/fpga/evidence/nix/`. The protected cold and warm
runs below request the exact same derivation, not merely equivalent commands.
Elapsed values are shell wall time for the bounded adapter including probes,
cleanup and root registration. The build-window estimate is the difference
between completion timestamps of the cache probe and build log, not isolated
compiler CPU time. The operation growth is the adapter's conservative
high-water host allocation/free-space metric, not the artifact byte count.

| Run | Wall seconds | Build window, approx. seconds | Operation growth, bytes | Protected evidence ID |
| --- | ---: | ---: | ---: | --- |
| Cold acceptance + pack (upstream warm) | 46.792 | 18.75 | 41,676,800 | `4f6a29910f9c4ceeaeccd5152915077e` |
| Warm complete bitstream, protected | 24.516 | none | 3,117,056 | `e55fa9b499b446b387871134c0aed097` |
| Independent five-stage rebuild + comparison | 164.955 | 120.92 | 31,387,648 | `a23753e5a0d74ae6b82f1a8721fc5b9e` |
| Integrated implementation regression check | 59.214 | 20.95 | 1,082,880,000 | `e8637d8d48ca43958c8bc17773549473` |

Cold acceptance + pack realized only the two receipt derivations, acceptance,
and pack. Elaborate/map/route were exact #55 cache hits. Protected warm run
had no build phase, same output and same complete closure SHA-256
`aea4b3354d68d394de58f0f37bde7dd223f79253c4185da0c57b334d920c26ef`.
The ordinary warm run also had no build phase (10.076 seconds,
1,069,056 bytes operation growth; local attempt
`50fae75a9c0e472c98e7f62e46a24994`). Pack output NAR size 7,849,152 bytes;
bitstream file 2,192,113 bytes. The comparison result NAR is 8,128 bytes.
For context, #55's protected cold elaborate+map and route-only build windows
were approximately 58.16 and 18.43 seconds; the corresponding warm probes
had no build phase. See [#55 evidence](nix-openxc7-map-route-2026-12-07.md).
Individual compiler-stage timings inside the independent combined build were
not instrumented; the measured aggregate is reported rather than invented
per-stage timings.

Admission: initial conservative retained/cache inventory 80,185,806,848
bytes, host free 44,674,539,520 bytes, 8,000,000,000-byte shared lease,
6,000,000,000-byte successful operation reservations, existing guest quota
26,904,088,576 bytes. The first pack attempt exposed an unnecessary offline
`diffutils` dependency; byte-equivalent database comparison now uses Python.
A subsequent 4 GB protected warm registration was denied by the existing
capacity guard; it was retried within the original 8 GB lease at 6 GB and
passed. No policy bypass or quota change occurred. The large host free-space
fluctuations are conservatively included in operation high-water readings.

## Independent configuration reproducibility

`checks.x86_64-linux.blink-reproducibility` changes only the elaboration
derivation name and threads its distinct output through new map, route,
accept and pack derivations. The cold realization log confirms all five
stages actually ran. This is an independent execution against the same
pinned tool closure, not a second machine or a cache-hit comparison.
The comparison derivation is
`0fzfiph9g016188wmy2ddn45pmk06fy1-blink-reproducibility-check.drv` and output
`dhindddv9cf44amx45xgzg1awyxngc4z-blink-reproducibility-check`.

All 27 compared intermediate artifacts were raw-byte equal, including
ordered RTL, pin/clock inputs, mapped/routed JSON, FASM and frames.
Canonical JSON SHA-256 for map:
`c562e7080057fbda256431ac7d6b708a3b6731f7f64e422acf5a0efac8a1e327`;
route: `336fb7d73c104d8e3406c50c3160dbc3f9991d84ef1237eef6b63d46e422da06`.
FASM: `495b044f7e3f69cef04a49364f3d483ebcc8ea0a81ed74d6879603ce42772ff1`.
Frames: `e19f0dbd9117d0f590988f038b8946622d7bae10f9670afa9277c3292924e2fa`.
Acceptance evidence also matched after excluding path-specific identities.
The entire 2,191,960-byte post-sync configuration packet stream matched:
`fb38698f14dfaffd514e13b52c4205a35b16ca37ea44b053c3c6b437becb1a96`.
Full bitstream hashes differed, as expected from the packer's pre-sync
wall-clock header timestamp (02:04:17 vs 02:13:27 UTC on December 8).
No configuration packet was removed by the comparison. Full file SHA-256:
`5a9719cb2c7ddbd77995363d975a1c2630be6f942983c7907b2cf8d9799f2d66`
and `d76cb69eb8773e66bc2b5087820c60ec5fc83969f7e3e0f63de7ad6bc6881c03`.

## Negative graph execution — review round 1

The opt-in diagnostics `checks.x86_64-linux.blink-implementation.rejectedHold`
and `.rejectedClock` mutate and reseal the actual successful route bundle.
They use the production accept and pack constructors. Both were executed
under the same bounded adapter, not simulated by a Python-only test.

| Defect | Failed acceptance derivation hash | Dependent pack derivation hash | Protected failed attempt |
| --- | --- | --- | --- |
| Injected hold violation | `3yxrv6rgnbl2d56l0j0kwd7hmc5pl0a3` | `a1rsfg2sc24qgg5kcwlfkk4lv37ijh26` | `3433cde45c8d4bbba43290b3e204bf55` |
| Missing board clock | `598i298pw5c8xfm4h1gz0nwpcqlzsrr0` | `bsfwl5q9snbbfr7nq5dgv48d7ysb8c57` | `0f09c4b2914048e7a4865cd735807f28` |

The hold case failed specifically with `acceptance.TimingError: Routed hold
 timing failed`. The clock case failed with `acceptance.TimingError: Required
clock role board: expected exactly one match, found 0 ([])`. Nix reported
one failed dependency for each pack derivation. Neither pack builder ran.
Read-only guest probes confirmed both expected pack outputs were absent on
disk and invalid in the Nix store:

- `/nix/store/nl6wqqx6kxjan3lx1a99khczbckc02lp-fpga-blink-bitstream`
- `/nix/store/3ncjznl7v4myrvkf3r0a7dh41y66mx4f-fpga-blink-bitstream`

Both failed attempts have verified container cleanup, no successful GC root,
and retained `build.log`, `attempt.json`, and `publication-probe.log`.
The clock attempt also retains the combined `negative-results.json`.
The diagnostic paths are deliberately excluded from ordinary flake checks.

The integrated implementation check passed with the actual acceptance
artifact and fixture tests for rejected route evidence, stale acceptance,
incorrect device identity, and configuration comparison. These are separate
from the live negative graph executions above.
