# #55 — Independently cached OpenXC7 mapping and routing

The root flake exposes `packages.x86_64-linux.fpgatool--blink--map` and
`packages.x86_64-linux.fpgatool--blink--route` (also evaluated for aarch64-linux).
These consume the #54 elaboration ABI and reuse the isolated #48/#52 stage
runner and mapping transformations, rather than a second implementation flow.
Packing and final target admission remain subsequent work (#56).

## Dependencies and payloads

| Stage | Effective inputs | Published payload |
| --- | --- | --- |
| Elaborate | Immutable source, compiler, synthesis strategy, characterization tools/DB, board constraints | Ordered VHDL, Yosys handoff, clocks, pins |
| Map | Elaborated bundle, pinned Yosys/GHDL/plugin, ordered transform options and implementation | `netlist.json`, `reports/mapping/`, `reports/map.log`, clock and pin handoff |
| Route | Mapped bundle, pinned router, X-Ray DB, explicitly selected chipdb/model, final seed, optional pin audit | `routed.json`, `top.fasm`, `reports/timing.json`, `reports/route.log`, optional package pins, clock and pin handoff |

Each stage verifies the previous manifest, artifact digests and receipt before
copying the required immutable inputs into isolated scratch. The published
manifest identifies the actual upstream store path and its manifest digest,
constraint digests, effective options, tool identities and artifact inventory.
Successful routing publication means the router completed, not that timing or
bitstream acceptance has passed. The separate Blink check replays the existing
`generic_route_acceptance` without replacing its logic.

The final route seed does not enter the elaboration or mapping constructors;
characterization still uses its own fixed seed. A compiler or characterization
DB change invalidates elaboration and downstream. Mapping options invalidate map
and downstream. Final-only router, chipdb or timing-model changes affect route.
The graph check compares real derivation identities. Board constraints remain
in the elaboration bundle because characterization can consume them. The
RFV2-corrected database constructor reuses the existing patch and generation
script; its identity was evaluated, but corrected DB realization and raster
qualification were outside this Blink exercise. Default pins and tools are
unchanged.

## Local realization evidence

Existing offline Linux Nix store in the quota-bounded Podman guest; task #53
adapter, protected roots, no board, no garbage collection, no provisioning or
quota changes. Initial inventory 79,908,573,184 bytes, free 44,959,420,416
bytes, 8,000,000,000-byte lease, guest project hard quota 26,904,088,576 bytes.
Graph import used only missing registered host derivation/source objects.
The first route attempt exposed an unnecessary offline diffutils dependency;
it is now conditional on the optional pin audit.

| Stage | Derivation | Output |
| --- | --- | --- |
| Elaborate | `fnsysggcxgb6s6yiyqk66yfjj7br6bbn` | `zzw88p39f9dwq1kzj7kkqs0bn40nlbp2` |
| Map | `71hgmzmfjyvvvz0ijfw2kfsplk618h88` | `3nbfi4kfvj50zhql47bf40qr5y5mzf6d` |
| Route seed 1 | `gjlbdq7i3663n3wbg167d02w4ci947k8` | `z8k5zs815garxknxdjv1fhgr50ha84df` |
| Route seed 2 | `izhb0p7ggsxyggn6vfpsmdal3kpxi4b0` | `8ji75555jahg0ck29mgav6nn9anicy4g` |

Cold map rebuilt elaboration, receipt and map. Cold seed 1 rebuilt route only
(its receipt was already realized by the unsuccessful attempt). Cold seed 2
rebuilt only the route receipt and route. All three subsequent warm attempts
had identical closure hashes to their corresponding cold attempts and no build
phase. These were registered Nix closure probes, not script-level skip flags.

Evidence IDs in `~/.local/share/abc-company/fpga/evidence/nix/`:

| Stage | Cold | Warm |
| --- | --- | --- |
| Map | `af3907e3b569443eae5fadc71faddacb` | `17cba89cad0c41f7bfd496b562f015a0` |
| Route seed 1 | `bfcff183bba6453b8a75785129121e6e` | `238ee5be2e2643808fe1c697c947fd45` |
| Route seed 2 | `22525163e9334711bbe31f606a7dc2ef` | `7de36c860c18479d9ac0faa1c08677ed` |

Both routes use mapped manifest SHA-256
`fef58c7ac7be52f9588819549da832f2e3e3dbd676904f84f623fd80068bbb56`.
The native timing checker reports 247.096619 and 239.062866 MHz against 100
MHz, zero modeled hold violations, 65 detailed endpoints across 34 nets and
33 covered FFs without exceptions. Mapped resources: 11 LUTs, 33 FFs, no BRAM
or DSP. FASM digests differ as expected: seed 1
`495b044f7e3f69cef04a49364f3d483ebcc8ea0a81ed74d6879603ce42772ff1`;
seed 2 `f31c7b15054ac0d775de837b1a951effe7a4c0bfcbea83ae5b389e30aebfbbe8`.
This is modeled timing, not vendor signoff or physical qualification.

The `checks.x86_64-linux.blink-implementation` derivation also realized
successfully (`pb368ql4jb9iwf2hqvxsyzwjjf7fzv65-blink-implementation-check.drv`,
output `4mjp6gaq3cckdyihfq3712kp205fvav3-blink-implementation-check`),
reusing the existing map and seed-1 route. Its protected evidence ID is
`eeb3ac3b6a1f4967ad4b47e0cbb99aa9`, including both acceptance reports and
capacity release receipt. Regression: five bundle tests, 33 OpenXC7 tests,
five final-timing tests, and offline flake evaluation on both Linux systems.

## Review round 1

Acceptance replay now reconstructs transform evidence using the shared
`transforms.evidence_files()` contract and restores the package-pin CSV when
verification is enabled. The check source includes the shared transform
modules, memory-contract checker, and canonical Basys 3 constraints. Replay
also checks the complete mapping options, pin-audit selection, and unchanged
clock and pin handoff. Three additional regression tests exercise the real
acceptance logic with sealed synthetic bundles: normalization, missing or
false normalization evidence, and optional pin verification (including missing
CSV rejection). The updated default Blink implementation check realized in the
bounded offline guest, with protected evidence ID
`08e62866205d4ba5a2e1d78495d3c8fe`. All 46 focused tests and both Linux flake
evaluations passed. No new physical or transformed-route qualification is
claimed.
