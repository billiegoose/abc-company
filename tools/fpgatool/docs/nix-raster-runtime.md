# Raster runtime Nix migration (#61)

The evaluated `raster-engine/runtime` target supplies the production OpenXC7 recipe. The Nix package graph exposes `raster-engine--runtime--prepare`, `--elaborate`, `--map`, `--route`, `--accept`, and `--bitstream`; `raster-engine--runtime` aliases the last stage. The existing legacy engine remains the default. The opt-in named CLI uses the evaluated graph, existing admission adapter, immutable stage exports and acceptance replay. No editor startup, Bun dependency installation, font development environment or board programming is introduced by preparation.

Preparation uses the same staging and canonical firmware overlay functions as the legacy path. It retains the relative import layout, RFV2 binary and scene font metrics, without embedding a scene or font in the runtime firmware. Its receipt inventories authored inputs and generated outputs with SHA-256, and elaboration binds the prepared store path and full source inventory. Mapping, routing, acceptance and packing use the common OpenXC7 stage constructors. The corrected timing database remains a route dependency; fixed elaboration does not perform timing characterization. Seed 4, all three ordered BRAM transforms, parity buffering and the four clock roles come from the evaluated recipe rather than a duplicate raster build definition. The existing generic acceptance replays memory pin checks, padding, normalization, BRAM input LUT retention, sequential coverage, setup/hold and device resource checks before packing.

## Realized implementation and historical comparison

| Metric | Dec 1 qualified runtime | Dec 5 unified OpenXC7 | Nix migration |
|---|---:|---:|---|
| Pixel Fmax, MHz (148.5 required) | 183.722214 | 183.722214 | 171.438370 |
| Renderer Fmax, MHz (74.25 required) | 84.580902 | 84.580902 | 76.505241 |
| USER DRCK Fmax, MHz (12 required) | Pass | 318.979279 | 437.254059 |
| USER UPDATE Fmax, MHz (12 required) | Pass | 1043.841309 | 924.214417 |
| Modeled hold violations | 0 | 0 | 0 |
| LUTs | 9127 | 9243 | 9144 |
| FFs | 8931 | 8931 | 8932 |
| RAMB36 / RAMB18 | 21 / 2 | 21 / 2 | 21 / 2 |
| DSP | 0 | 0 | 0 |
| BRAM padding candidates / retained identity LUTs | See historical audit | 11 / 112 | 11 / 112 |

The unified count includes 116 conservatively charged distributed-memory LUTs. The historical physical and behavioral records remain scoped to their original artifacts. Read-only verification in this task confirmed the full-file hashes of all three retained runtime images:

- `raster_engine_20261130_234213_8a5aff77`: `e1169b1b8af2c5043f336c51baf77381eaaf78f7ed97074381bebe7db0fff687`.
- `runtime_font_hot_seed4_1796077707`: `fe7ffd97a150e25850027291e5ac90970ae3ea44c2d4757274da50c413225a4f`.
- `raster_engine_runtime_20261205_195954_2b8f0fdd73cc408d9a09bcf44767a487`: `b55c84ccb08a568759c206083a1eeafda16cd1066f70795be084a578cfa2433a`.

All three have identical bytes strictly following the first configuration synchronization word, SHA-256 `466ca82bc6f8c5d189881c67986080dddae877b2099add99c6efb9753e995796`. This hash excludes the synchronization word itself. The migrated configuration is different from these historical images; the old physical results remain scoped to the old artifacts.

The Dec 3 benchmark measured 1639.86 seconds end to end, including timing database preparation (123.28 s), elaboration (98.38 s), mapping (707.06 s), routing (541.28 s), routed acceptance (5.99 s), and packing (133.90 s). The Dec 5 reference took about 2208 seconds and retained about 2.58 GB logical artifacts. The Dec 3 observed OpenXC7 peak was 5,975,220,224 bytes of charged container memory and 3,094,745,088 bytes of allocated workspace artifacts. The realized Nix cold named build took 1546.26 seconds, including 1448.84 seconds of realization; warm realization took 5.75 seconds, and the complete warm named build took approximately 113.4 seconds including export and independent acceptance replay. The preparation check was already realized before the cold implementation build. References: `docs/engineering/raster-runtime-assets-closeout-2026-12-01.md`, `docs/engineering/raster-backend-benchmark-2026-12-03.md`, `docs/engineering/raster-unified-openxc7-2026-12-05.md`.

## Realized and independently replayed software qualification (December 9)

The corrected preparation check and canonical Linux derivations were realized offline in the existing pinned rootless Podman Nix store. The first two attempts failed because staging preserved read-only Nix source permissions; commit `9adb5a6` fixed the writable destination and added an immutable-source check. The first successful cold implementation exposed a separate host artifact collector defect: 122 required preparation files underneath a nested `build/` directory were excluded. All 122 matched the original preparation receipt, and all recorded artifact hashes were unchanged. Commit `0995556` fixes the complete Nix evidence inventory without changing any implementation derivation. The corrected warm named build passed replay with 1,050 Nix artifact files plus the published bitstream. Failed attempts remain unmodified.

- Preparation check: `/nix/store/9cfrs5ij8ga9y15lmq1321krjrmva327-fpga-raster-preparation-check`.
- Bitstream derivation: `/nix/store/g4r1fsjr8qznk0im3x4pkg5qvgww8s4g-fpga-raster-runtime-bitstream.drv`.
- Bitstream output: `/nix/store/jdz2zgcy2jm97bq2w5pk7s1klgm58mpg-fpga-raster-runtime-bitstream`.
- Cold and warm published bitstream SHA-256: `1c16123ea62971b18fa535c4007809181d9fe00f45d24d315c06e707347a6b72` (2,192,113 bytes).
- Configuration SHA-256, strictly after sync: `b8669dedf7e3bc46c0b68fe098f860e2e6f821501eff8c7e3a3e0c17cfc7ac75`.
- RTL inventory SHA-256: `290b73710c1c827cbb7739e5758289ab34ee01393aa5fc001d8552c92213c176`.
- Mapped netlist SHA-256: `5a1acc844334cf77c2a0ef2a5a9d8d2fdc769a732b5c2e8b9c8eaee901782bc8`.
- Routed netlist SHA-256: `86c7d4ab495c6c3c3c6ec38b33a45558c005ed8d5fa452822cf70fc60de3ab88`.
- Routed and packed FASM SHA-256: `49241bfb2137d900be89467205d59e3e176fed2d407e43492eecefba8509b6b6`.
- Frames SHA-256: `35dca22c472b174e4d7e0d58a63efffe92b7e3590fd843c08c186ab99af22297`.

The canonical legacy and Nix effective options match, including fixed elaboration, seed 4, RFV2-corrected timing and all ordered BRAM transforms. The staged runtime source inventories share identical content except the staging helper; 39 historical test files are excluded from the Nix runtime source. The shared board dependencies have evolved: `hardware/QSPI.py` includes the later flash write-enable verification and error handling, and the live-flash/JTAG interfaces import it. RTL comparison found 797 identical files at identical relative paths, two changed shared paths (`c_structs_pkg.pkg.vhd` and `top/top.vhd`), six legacy-only and five Nix-only paths. This is a different source revision, not a controlled same-source legacy versus Nix experiment. The dependency change is a plausible contributor, not a demonstrated sole explanation of the mapping divergence. Mapped, routed, FASM, frames and configuration digests differ from December 5. All four clock constraints pass, with reduced renderer headroom of approximately 2.255 MHz; the modeled hold check remains zero. The LUT count is the conservative mapped device count including 116 distributed-memory LUTs. Modeled timing is not vendor signoff.

The original focused 73 host tests passed. The resumed work additionally passed the 51 storage/quota tests, immutable-source staging regression and realized preparation check, 10 raster-target tests, 9 manifest tests and 6 Nix CLI tests. A fresh named qualification against the corrected warm build passed and was independently replayed using the same pinned worktree Python interpreter. The font and scene suites each passed six native tests. The exact HDL regression passed four actual scene replacements, 24,414 verified ordered asset writes, 21 exact admitted frames, two initial black frames, 47,692,800 verified active pixels and no faults. No physical board, flash, camera operation or baseline promotion was performed; physical qualification remains pending for the new configuration.

## Evidence and capacity

Protected shared root: `~/.local/share/abc-company/fpga/evidence/nix/raster-runtime-61-0995556`. Its `inventory.json` SHA-256 is `7f393535893f2b37a5384b080d5af3fd06741047198634fbd4e28e18fb1c15c2`. It contains 1,115 verified independent APFS copy-on-write clones (2,564,250,310 logical bytes), including the complete corrected build, software qualification, HDL evidence, preparation/cold/warm execution receipts, import evidence and failed-attempt diagnostics. Original record paths and hashes are preserved; replay after relocating the workspace requires restoring the original evidence layout or a separately reviewed relocation mechanism. The shared `evidence/nix` root is already registered as protected. No historical artifacts were overwritten or removed.

Original named build: `tools/fpgatool/build/basys3/raster_engine_runtime_20261209_072455_f6002dda4b8a4556821cf0b5f38dcf7a/build-manifest.json`. Qualification: `tools/fpgatool/build/qualification/basys3/raster_engine_runtime_20261209_072829_8960b1fa1b6f45c9b99d1f70b27beded/qualification.json`. Matrix: `tools/fpgatool/build/qualification-matrices/software/matrix_20261209_075743_c904eac6759c4c2180f0d8af43bd5dcf/matrix.json`.

Under the operator-approved revised capacity policy (`b4faa6c`), the aggregate retained cap is disabled while the mandatory 20 GB actual host-free reserve and bounded exclusive lease remain enforced. The guest's XFS project 53001 quota was explicitly increased from 26,904,088,576 to 36,929,765,376 bytes under maintenance admission, with accounting and enforcement verified. The existing Podman VM was increased from 8 to 10 GiB RAM under exclusive maintenance, retaining six CPUs and the existing virtual disk. The auxiliary read-only Vivado SquashFS mount was restored after restart, with identical backing path, inode and size; no new Vivado qualification is claimed. The exact initial closure of 2,943 paths required only 20 missing objects (1,796,424-byte export), and the corrected graph required ten additional objects (1,642,048-byte export); all imported NAR identities were verified.

The main build/qualification lease reserved 20 GB peak and retained growth against 46,602,584,064 bytes available at admission. The successful cold realization observed 11,920,379,904 bytes of growth from lease baseline. The subsequent corrected host export and full qualification fit the same reservation. At protected-evidence completion, measured host free space was 28,849,881,088 bytes and observed growth was 17,754,107,904 bytes; the evidence clone operation itself observed 1,302,528 bytes of growth. Final guest project use was 28,767,977,472 bytes, hard quota 36,929,765,376 bytes, with 632,347 of 695,259 inodes used. No eviction was credited. No additional store or hardware session was used. The new raster profile remains bounded to the existing quota-enforced Nix volume and fails closed on insufficient capacity.

The maintained Nix migration is software-qualified. Retain the previous physically qualified runtime until an explicitly authorized physical qualification and promotion of this different configuration. A controlled same-source legacy/Nix comparison could isolate implementation differences if separately useful; the current evidence does not establish exact configuration equivalence to the historical revision.

## Round 1 review closure

Commit `e9393b9` closes the corrected timing database evidence omission. The route's evaluation metadata exposes the actual timing database derivation and output. The named build exports its binary and audit under `nix/timing-database/`, records their SHA-256 identities in the toolchain receipt and binds the output to the evaluated route, its input derivation and realized closure. Replay reconstructs only the fixed device alias in scratch and compares the complete NAR hash; arbitrary symlinks and unexpected or missing files are rejected. It separately validates the audit schema, nonempty corrected arc and variant counts and zero invalid corrected arcs. This avoids changing the implementation derivations themselves.

The realized database `/nix/store/453gdkrnx35d77w481qfv009220mb629-fpga-rfv2-corrected-chipdb` (deriver `wddggd1ja9ri0zk3ngfkwv1f11qji88x-fpga-rfv2-corrected-chipdb.drv`) has NAR identity `sha256-Rka/sjqHEm/kDazT/GBeVsIYSNCTg0iw2QKblT6WPmU=` and NAR size 29,681,648 bytes. The 29,665,029-byte database SHA-256 is `dd034a9146c3721b5db2c9487566bf3dba36337282f15491974c3b1a8d8be937`; the 15,891-byte audit SHA-256 is `411d66a3bbd5bf35816e43ea9dbe894fc72b2fa358996b45825398dd456364ec`. The audit records four corrected variants and 1,512 corrected arcs, zero invalid arcs, versus 936 original arcs and 274 invalid arcs. This is a modeled RAMB36 audit, not vendor timing signoff.

All six implementation derivations and outputs are unchanged from the previous successful build. Blink retains its original graph. The architecture check evaluated, all 24 focused Nix target, manifest and raster timing tests passed, including missing files, modified audit/binary, rehashed invalid audit, wrong route dependency and unexpected symlink probes. A fresh warm named build exported 1,052 Nix files; independent implementation replay passed with identical bitstream and acceptance evidence. Full native and exact HDL qualification was rerun and independently replayed against the expanded manifest: both native suites passed six tests each, 21 exact admitted frames, two initial black frames, 47,692,800 verified pixels and 24,414 ordered asset writes. Physical qualification remains pending.

Reviewed build: `tools/fpgatool/build/basys3/raster_engine_runtime_20261209_082017_31f9d9a77708424abf19ae90c8fe7125/build-manifest.json`. Qualification: `tools/fpgatool/build/qualification/basys3/raster_engine_runtime_20261209_082355_8e8bf88fde804ab3b1a0534573451a8c/qualification.json`. Matrix: `tools/fpgatool/build/qualification-matrices/software/matrix_20261209_085322_4cad1e226aba48998f86c25ce60c28fd/matrix.json`.

Additional protected evidence: `~/.local/share/abc-company/fpga/evidence/nix/raster-runtime-61-e9393b9`, 1,072 files, 2,582,833,942 logical bytes, inventory SHA-256 `de1350a06df12835f5e256a83ab911926c7024bbebf0490298082948c0b102f1`. The original protected evidence remains intact; the expanded reviewed record is the current software qualification reference.
