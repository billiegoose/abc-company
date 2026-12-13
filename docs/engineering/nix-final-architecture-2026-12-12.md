# Final Nix architecture verification — 2026-12-12

Task #90 verifies the consolidated Nix architecture following the implementation migration and retirement of the legacy backend. This report records software evidence and its qualification boundaries; it does not establish new physical qualification.

## Architecture and ownership

The root `./fpga` launcher is the supported entry point. The Nix target registry owns canonical target identities, aliases, backend selection, stage graphs and qualification contracts. Target-local qualification YAML preserves historical physical observations. The registry contains 21 targets: 17 OpenXC7 implementations, three private Vivado implementations and one simulation target. The formerly separate monolithic kitchen-sink registration is represented by aliases of the composed implementation.

The implementation graph separates preparation, elaboration, mapping or component synthesis and composition, routing, acceptance and packing. Acceptance gates bitstream publication. Independently mapped components can be reused, but logical composition is not a claim of physical placement preservation. The corrected raster timing database is an explicit graph dependency. Private Vivado execution remains bounded by its verified installation identity and execution receipt. Independent incremental implementation research and the Asgard compiler workflow remain separate from the supported production path.

Ordinary Nix operations use the shared automatic build guard and interrupted-execution recovery. Explicit maintenance retains its separate ownership requirements. Ordinary private Vivado enrollment and builds use the same measured-space guard as OpenXC7. Physical FPGA operations remain subject to APPLEPIE authority and operator authorization. Flash recovery inputs and irreplaceable research evidence are not ordinary reproducible caches.

See `tools/fpgatool/docs/nix-developer.md`, `tools/fpgatool/docs/nix-target-modules.md`, `tools/fpgatool/docs/build-attempts.md`, `tools/fpgatool/docs/storage-retention.md` and the generated target inventory for operational details.

## Passing verification

- All 22 exported Nix checks passed. At implementation commit `e1ec2e96`, 18 derivation identities matched previously passing checks exactly. Machine generation, raster preparation, target modules and UART text HDL capture were freshly realized successfully.
- The architecture check retained identical cold and warm derivation/output identities. Independent pack reproducibility passed.
- All 21 canonical targets received successful fresh software qualification during task #90: 17 OpenXC7 implementations, three private Vivado implementations and UART text HDL capture. These are observations at their respective recorded source identities, not a claim that every target was rebuilt at the final documentation commit.
- Following the storage-policy changes, fresh OpenXC7 Blink, Vivado Blink and production raster builds passed software qualification without an explicit predicted-capacity reservation.
- The complete regression launcher passed at `e1ec2e96`: 706 tests, 702 passed, four platform-specific skips, no failures. The skipped tests require Darwin/APFS compression semantics; the separate native compression suite passed earlier in the task, and real compressed exports independently demonstrated byte preservation.
- Retained project suites passed: font (93 tests), Asgard (1,434 tests), raster-engine (430 tests). Ad hoc automatic and explicit-register development builds passed. The independent entrant BRAM experiment was not freshly requalified in this task.
- Native setup now provisions pinned image verification and serial dependencies. The regression environment uses the pinned Nix simulation shell and supports linked Git worktrees. The verified environment contained the locked nixpkgs source in the guest store.

## Production raster evidence

The fresh build under the measured-space policy passed acceptance and packing. Its 2,192,113-byte bitstream has SHA-256 `5667c4388e686fc3dc969631862b133cbba3bf3bc444a92ab1528f7360ac8a78`, identical to the preceding successful task build.

- Build: `tools/fpgatool/build/basys3/raster_engine_runtime_20261213_023257_0af6d6b3317842d5abbd1aef0e1e3f58/build-manifest.json`.
- Qualification: `tools/fpgatool/build/qualification/basys3/raster_engine_runtime_20261213_023255_9910532fda8841cc9ec21069e3d3ac5b/qualification.json`.
- All three behavioral checks passed: six native font tests, six native scene tests, and exact HDL verification of 21 admitted frames plus two black frames, 47,692,800 active pixels and 24,414 ordered asset writes, with zero faults.
- The external tool-call timeout interrupted observation, not the completed FPGA build. The existing simulator continued and produced a successful qualification record. No duplicate realization was necessary.

## Storage policy and retained evidence

The intended storage policy is to monitor actual available space on filesystems used by builds, preserve a 20 GB physical free-space reserve with additional shutdown headroom, reclaim reproducible caches under pressure, and protect irreplaceable artifacts and qualification evidence. Exclusive ownership and interrupted-execution recovery remain mandatory. Ordinary supported build paths no longer require speculative peak reservations or fixed resource ceilings. Explicit operator-requested controls and legacy maintenance interfaces remain distinct from ordinary admission. The guard monitors host and backing storage; guest writers also check actual guest free space. The shutdown cushion is not a build size limit.

The live guest XFS project quota for project 53001 was independently verified before and after removal. The byte hard limit changed from 45,047,255,040 to zero (unlimited); the inode hard limit is also zero (unlimited). Accounting remains available. Recovery removed obsolete unreferenced source snapshots and reclaimed approximately 50.9 GB of internal allocation. At final verification the host reported approximately 60 GiB free and the guest `/var` approximately 52 GiB free.

The verified Nix exporter retains sufficient stage evidence for independent identity and acceptance replay. APFS compression occurs after verification and before publication. Actual Blink mapped allocation decreased from 10,231,808 to 987,136 bytes, and routed allocation from 262,144 to 24,576 bytes, without changing the bitstream. The final raster export reduced its seven large retained netlists from approximately 2.38 GB to 70.3 MB of allocated space. The transient export still requires space for uncompressed data; known-size copies are checked against actual availability rather than an arbitrary target ceiling.

Qualification subprocesses inherit the actual shared lock descriptor, including the intermediate raster verifier launcher. Tests verify continued exclusion of competing builds, rejection of mismatched workspaces, pressure-driven reclamation before a writer starts, and rejection when actual free space is inadequate. A newly enrolled private Vivado receipt (`ba055d3f8fe57a283ee594a7df6506ef17196e82dd0ccf658dba67145a3c457a`) was successfully used for a fresh Blink qualification.

## Qualification boundaries

No physical hardware operations were performed. Historical target-local qualification records were preserved; fresh physical qualification remains pending. Private Vivado installation bytes were not published. The independent research experiments remain distinct from the canonical production targets. Historical build and qualification records retain their original identities, and are not relabeled as evidence of later source revisions.
