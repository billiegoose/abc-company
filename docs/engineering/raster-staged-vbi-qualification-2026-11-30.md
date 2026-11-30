# Seamless RDC2 scene replacement — 2026-11-30

## Milestone status

Physically qualified on Digilent Basys 3 at 1920×1080, 60 Hz. The operator confirmed the new firmware works correctly after the previously observed black-frame blink during live editing. This is the raster-engine stopping point before repository, build-tool and infrastructure work. The staged-VBI implementation is the definitive checkpoint. Historical build artifacts are not retained; their source history remains in Git. The new firmware is loaded into volatile FPGA SRAM; a power cycle may restore an older configuration.

## Architecture

The filesystem is no longer on the critical path of a scene transition. Three independent stateful hardware actors communicate through explicit requests, responses and ownership transfers:

- `fpga/scene_file_ingest.py`: resolve the named immutable scene, transfer its bytes to ordinary RAM, check transfer bounds and counts, release the file handle. An unchanged active digest bypasses transfer.
- `fpga/scene_ram_commit.py`: accept an immutable RAM-resident submission, validate it through the existing RDC2 decoder, wait for the retirement window and exclusive lease, replay bytes into the existing five raster asset memories, publish only after complete replay. Check returned addresses and bound each read pass to 30,000 clocks.
- `fpga/staged_rounded_assets.py`: arbitrate a single 32 KiB byte-wide staging RAM between ingestion and submission. A future program or CPU can replace the file producer without changing the raster commit protocol. This is an ownership contract, not yet a general-purpose capability or memory-protection implementation.

The old scene remains active throughout ingestion and validation. The pixel domain offers a retirement window during the first 1,024 pixel clocks of visible row 1079. Late submissions defer to a later frame. Actual copy admission additionally requires the acknowledged exclusive asset lease and an early-VBI grant (rows 1080–1081). The next frame can bootstrap during rows 1080–1119, leaving five blanking rows before visible output. The five renderer asset memories remain single-buffered. Existing row packet ping-pong buffers and font storage are unchanged.

## Timing and resources

At 74.25 MHz there are 49,500 renderer clocks in the 45-line vertical blanking interval. A maximum-length RDC2 submission (25,852 bytes) took 25,862 native simulation clocks from exclusive grant to readiness, approximately 348.31 µs. This leaves nominal VBI margin of 23,638 clocks before accounting for lease and scanout startup. Physical flash payload arrives at one byte per 20 renderer clocks; staging removes that latency from the commit deadline.

Final routed setup: 154.25 MHz pixel and 87.39 MHz renderer (required 148.5 and 74.25 MHz). Zero reported hold/min violations. Audited ordinary BRAM data lanes; staging uses exactly eight RAMB36E1 blocks with no parity inputs, parity outputs or cascades. Total audited resources including hold-repair LUTs: 7,731 LUTs, 7,176 FFs, 20 RAMB36, 2 RAMB18, zero DSP. All 90 DSP slices remain available.

## Qualification

- 13 native decoder, prior loader and staged loader tests passed. Includes maximum-length replay, no-op digest, malformed candidate preserving the active scene, and out-of-order RAM response rejection before copy.
- Ordinary distinct-scene compiled HDL: four replacements, 24,414 exact ordered asset writes including boot, 22 exact admitted frames, 47,692,800 checked active pixels, no faults. One startup black frame and zero replacement black frames.
- Maximum-length distinct-scene compiled HDL: four replacements, 31,870 exact ordered asset writes including boot, 22 exact admitted frames, 47,692,800 checked active pixels, no faults. One startup black frame and zero replacement black frames. The maximum-length fixture extends Amber Components with unreferenced Unicode scalars, preserving its rendered pixels; it stresses transfer capacity rather than worst-case composition complexity.
- Both HDL tests require no interrupted visible frames after first admission and no replacement writes outside VBI. Reloads include a request at the final visible pixel. Physical QSPI transport is replaced by a file ROM in these tests; native and HDL tests do not measure actual flash throughput.
- Initial maximum-size HDL build encountered an internal Verilator fault with a larger ROM. Compact ROM with procedurally generated unreferenced scalar tail passed; exact expected file bytes are still checked against every asset write.
- Physical memory audit, setup and hold passed. Device-specific bitstream packed and hash checked, then successfully loaded via volatile programming. Operator confirmed successful live editing/upload on the monitor. This is visual qualification, not an instrumented hardware pixel comparison or a physical maximum-size stress test.

## Reproduction and artifact retention

From `projects/raster-engine`:

```sh
python3 -u scripts/test.py --hardware --native-test fpga.test_demand_loader.DemandLoaderHardwareTests --native-test fpga.test_demand_assets.RoundedAssetHardwareTests --native-test fpga.test_staged_rounded_assets.StagedRoundedAssetTests
python3 -u experiments/amber-components/build.py simulate-file --rdc2 --staged-vbi --scene paint --distinct-cycle --output rounded_rdc2_staged_vbi_recheck
python3 -u experiments/amber-components/build.py simulate-file --rdc2 --staged-vbi --scene paint --distinct-cycle --max-staged-scene --output rounded_rdc2_staged_vbi_max_recheck
python3 -u experiments/amber-components/build.py firmware --rdc2 --staged-vbi --buffer-bram-inputs --seed 4 --output rounded_rdc2_staged_vbi_rebuild
```

Use unique output directories. The recommended qualified bitstream is `tools/fpgatool/build/basys3/rounded_rdc2_staged_vbi_v1/raster-rounded-1080p60-basys3.bit`, SHA-256 `de4af5aec4acc95be1b27c010c3532db666c79c3bbbf102c78301ecc566fd1c2`. Its local qualification manifest and physical reports are preserved. The historical `rounded_rdc2_live_v1` bitstream is superseded and its build artifacts are disposable; its recorded SHA-256 was `053682b9d876d045c761af0c9f0c26b335a0be99be6516c3bfbbabae1b2b89d1`. Omit `--staged-vbi` to select the old architecture. RDC2 file format and editor upload API remain unchanged. From the repository root, use `./fpga load <bitstream> --board basys3` for volatile programming.

## Deferred work

General-purpose program-produced scenes and enforced immutable submission capabilities, instrumented physical maximum-size testing, and fault-injection during the destructive VBI replay are future work. A replay failure cannot restore the overwritten single-bank assets; the implementation must not publish a partial scene. Preserve the validated staging/lease interfaces when reorganizing build tooling. Do not assume seamlessness for the historical non-staged firmware.

Local compiled HDL evidence directories: `rounded_rdc2_staged_vbi_v1_sim_sim`, `rounded_rdc2_staged_vbi_max_v2_sim`.
