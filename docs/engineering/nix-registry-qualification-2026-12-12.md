# Complete Nix registry qualification — 2026-12-12 (UTC)

All **21 canonical IDs** have passing software evidence: **20 Nix board implementations** and one simulation-only target, covering **36 registered target/check pairs**. All **seven automated physical assertions** passed. The remaining **16 human observations across 14 board targets** are collected in the [single task #86 checklist](nix-task86-human-session.md). No target was retired or implemented through the legacy backend.

The [machine-readable matrix](nix-registry-qualification-2026-12-12.json) identifies every bitstream, source revision, qualified CLI, manifest, behavioral result and physical observation. The protected matrix and original records are preserved independently of this worktree.

## Evidence reuse and source identity

Five results are fresh at `bd62bf1`: the three Vivado targets, runtime raster, and UART text capture. Sixteen unchanged OpenXC7 targets retain their passing `2d4ff3a` records. Every retained record passed the original strict software and implementation verifier against a clean protected checkout of its actual source. Its current recipe, pins and evaluated Nix hardware graph are identical. The reviewed source differences contain only admission/locking plumbing and associated tests/documentation; no hardware, XDC, timing database, recipe, compiler pin or Nix hardware definition changed.

This avoids repeating unchanged native tests merely to refresh a broad source fingerprint. No verifier was relaxed and no original result was rewritten as a fresh run. Both qualified source snapshots have a durable host runtime, pass `./fpga targets --check`, and support normal qualification commands. Task #86 must use the source root identified by its matrix row and mutable copies of qualification records, leaving archived originals unchanged.

| Canonical ID | Implementation | Behavior | Physical evidence | Source |
|---|---|---|---|---|
| `examples/blink` | Nix pass | Pass | Human session pending | `2d4ff3a` |
| `examples/blink-vivado` | Nix pass | Pass | Human session pending | `bd62bf1` |
| `examples/flash-dspi-read` | Nix pass | Pass | Automated pass | `2d4ff3a` |
| `examples/flash-qspi-read` | Nix pass | Pass | Automated pass | `2d4ff3a` |
| `examples/flash-qspi-write` | Nix pass | Pass | Automated pass | `2d4ff3a` |
| `examples/flash-spi-read` | Nix pass | Pass | Automated pass | `2d4ff3a` |
| `examples/flash-spi-write` | Nix pass | Pass | Automated pass | `2d4ff3a` |
| `examples/vga-1080p-bars` | Nix pass | Pass | Human session pending | `2d4ff3a` |
| `examples/vga-480p-bars` | Nix pass | Pass | Human session pending | `2d4ff3a` |
| `examples/vga-600p-bars` | Nix pass | Pass | Human session pending | `2d4ff3a` |
| `examples/vga-720p-bars` | Nix pass | Pass | Human session pending | `2d4ff3a` |
| `fpgatool/kitchen-sink-composed` | Nix pass | Pass | UART pass; controls/video pending | `2d4ff3a` |
| `fpgatool/led-chaser` | Nix pass | Pass | Human session pending | `2d4ff3a` |
| `fpgatool/mouse-demo` | Nix pass | Pass | Human session pending | `2d4ff3a` |
| `fpgatool/uart-echo` | Nix pass | Pass | Automated pass | `2d4ff3a` |
| `raster-engine/runtime` | Nix pass | Pass | Human session pending | `bd62bf1` |
| `tests/regression-suite/pypeline-parity-auto` | Nix pass | Pass | Human session pending | `2d4ff3a` |
| `tests/regression-suite/pypeline-parity-auto-vivado` | Nix pass | Pass | Human session pending | `bd62bf1` |
| `tests/regression-suite/pypeline-parity-registers` | Nix pass | Pass | Human session pending | `2d4ff3a` |
| `tests/regression-suite/pypeline-parity-registers-vivado` | Nix pass | Pass | Human session pending | `bd62bf1` |
| `tests/uart-text-capture` | N/A | Pass | N/A | `bd62bf1` |

## Preserved contracts and resolved failures

Explicit-capacity builds now materialize and transfer their evaluated derivations. Raster HDL children inherit and revalidate the selected owner. Nested same-owner stages retain the actual exclusive scratch descriptor and preserve allocation high-water counters; explicit simulation uses only unspent capacity, including diagnostic/shutdown margin. Inventoried external Podman backing is admitted only with its measured baseline and both volume reserves. An early capture admission failure and earlier resource-lock regression run were diagnosed and corrected; **99 host regressions** and **13 pinned portable tests** pass, followed by live UART capture and full raster verification.

Runtime raster preserves **seed 4**, **RFV2-corrected timing**, **explicit registers**, ordered **pad → normalize → buffer** BRAM transforms and structural audits, and all four roles: `clk_148p5` 148.5 MHz, `clk_74p25` 74.25 MHz, `jtag_drck` 12 MHz and `jtag_update` 12 MHz. Setup passes and modeled hold violations are zero. Resources remain **9,144 LUTs, 8,932 FFs, 21 RAMB36, two RAMB18, zero DSP**, matching the retained #61/#74 runtime baselines. The whole-file SHA-256 is `5667c4388e686fc3dc969631862b133cbba3bf3bc444a92ab1528f7360ac8a78`; its configuration payload matches those baselines, but their differing file headers do not authorize transferring physical observations.

Raster passed six native font/publication tests, six native scene/staged-asset tests, and exact HDL verification: unchanged-digest control, four actual replacements, **24,414 ordered asset writes**, **21 exact admitted frames**, two allowed startup black frames, **47,692,800 verified active pixels**, and no faults. Unchanged font control recorded 1,024 cold writes, one publication and no post-boot font writes.

Both compiler regression modes retain 512-cycle exact RTL checks on both backends. Automatic timing confirmation was 146.86 MHz for OpenXC7 (initial 70.25 MHz, mix latency 2) and 127.535 MHz for Vivado (initial 78.858 MHz, mix latency 1); fixed latency is 2 in both proofs. These are backend-dependent compiler decisions, verified by their own exact fixtures, and both satisfy the 100 MHz requirement. OpenXC7 timing covers the pinned modeled same/related-clock paths, not vendor signoff of unmodeled paths.

UART text capture passes its pinned HDL four-frame/control verification. Board implementation and physical testing are N/A. Its assertion establishes a visible pixel difference from the black no-UART control; it does not claim exact text recognition.

OpenXC7 uses the pinned x86_64-linux Nix closure. Private Vivado 2024.2 executed all three board targets through its identified offline boundary: existing read-only 9,013,047,296-byte SquashFS `bbc8edddadb66f6415a07db6fff97152e0024d27e7304ec1754abf7597b1dd6d`, runtime image `610403dbc548d328c5ffb98480b24a9d2f1f5bd32906faaf999e44b2b225f2a8`, Artix-7 device-data digest `972d8aa82ba339d9996ec442ce49748cb133dce4995ce6eb9938307dc66b1b9d`. Fixed/automatic profiles were reenrolled after live probes for the expected adapter-script changes; installation, runtime, device data and settings stayed pinned. No vendor installation was copied into Nix or a public cache.

## Automated physical results and restoration

Board: Basys 3 FTDI `210183735787`, FPGA IDCODE `0x0362d093`, UART `/dev/cu.usbserial-2101837357871`, 115200 8-N-1, actual device/DONE acknowledgements retained. UART and composed kitchen-sink echo sent/received `ANANA!` exactly. SPI/DSPI/QSPI reads returned `4601000054484520540a`, `4605000054484520540a`, `4619000054484520540a`. The existing 497-byte text fixture was independently verified against the full flash backup; it was not overwritten.

The operator’s advance authorization, APPLEPIE enable response and explicit “Authorize both exact plans” response are preserved. Fresh SPI and QSPI cycles executed exact plans `86ecc65b2290477ab94ba57f1db5f8bda809d01f43ab691f1034afa9559c3c1d` and `3a5228227d614ada0063a1cc63b60ed93aa855e7254ce794a38ce27620cae2de`. Each repeated independent full backups and a 60-entry journal audit, saved BCD 2468 with **one** `Q14SAVE!` in `0x3f0000..0x3fffff`, verified save/reload diagnostics and complete written/reloaded arrays, then restored the original sector and compared the **entire array**.

Original/restored full-array SHA-256: `2d82e496c9e857fc361f353d5cf50e9790902965ffd2eef53e7854dd605bac46`. Written/reloaded: `3893f24e69543fdc978c26c4127980186b201d31519e74da1cd24684d95225a3`. Registers stayed `0002` before, after save, after reload and after restoration; quad-enable was already set. No unrelated persistent operation or camera capture occurred. APPLEPIE was checked in without an unresolved operation, leaving the independent SOJ v2 bridge in SRAM; the unknown previous SRAM design was not claimed restored. Earlier successful write cycles remain supplementary historical records, not replacements for these fresh cycles.

## Reproducibility, retention and handoff

`pack-reproducibility` forced distinct packing builders and verified full bundle/bitstream equality. `blink-reproducibility` forced independent elaboration, mapping, routing, acceptance and packing and verified identical full bitstreams, configuration packets, FASM and structural evidence. Warm Blink/raster/public-environment runs retain explicit cache-hit receipts and reusable stage identities.

Protected artifact root: `/Users/billie/.local/share/abc-company/fpga/evidence/nix/task85-bd62bf1`. The existing `evidence/nix` namespace protects it from ordinary reclamation and merged-worktree cleanup. It contains **5,903 files / 4,074,264,834 logical bytes**, all 21 qualification records, 20 full implementation evidences, exact bitstreams/stimuli, native/HDL outputs, backups/restorations, source snapshots/bundle, original records and path-relocation map. An independent pass checked every archive file plus **4,002 source/runtime files**, and replayed both copied flash restorations.

Inventory SHA-256: `ea40a94cbae43361efa9fb2958bb51bb4abf0356aa937d2c6d86dd27894562de`. Protected matrix SHA-256: `ae303b34b40f603f8226e0c5a0b94425f924a3cea64c9ccba0e531029288b38f`. Verify `inventory.json` and `qualified-sources-inventory.json` before the human session. Keep unique evidence and exact tested bitstreams; full reproducible build trees/source checkouts are temporary replay/session holds and may undergo verified retirement after task #86 and final Nix-only verification.

Supported reclamation ran before admissions. It held an unrelated missing historical fixture receipt and unreleased/protected material rather than deleting it. No aggregate retention cap applies. Across 64 reconciliation receipts the minimum observed actual free space was **32,446,930,944 bytes internally** and **30,213,328,896 externally**, above **20,000,000,000 bytes** each. Raster’s temporary guest quota was independently restored to **45,047,255,040 bytes / 737,114 inodes**.

Task #98 addresses a real development-snapshot bug, but it did not contaminate this qualification: registered board/capture builds use explicit source sets, and the actual raster snapshot contained 273 intended files with no generated capture, receipt, cache or environment inputs. Its cold compilation was expected. #98 remains separate follow-up work, not an unexplained qualification failure.

Run the [task #86 checklist](nix-task86-human-session.md) as one coordinated session. It identifies exact files/source roots, monitor/control/mouse fixtures, independent scene/font replacements, concrete allocation-plan safeguards and restoration. Do not infer human observations from software results or still images. The missing observations are pending input in that task, not engineering failures.
