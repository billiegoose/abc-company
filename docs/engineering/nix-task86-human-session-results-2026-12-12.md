# Task #86: consolidated human hardware qualification results

Completed 2026-12-12 UTC. All results refer to the exact artifacts retained by task #85, not arbitrary later builds. No target was rebuilt during the human session.

## Results

| Scope | Result |
|---|---:|
| Canonical targets with passing behavioral results | 21/21 |
| Nix board targets physically passed | 20/20 |
| Registered behavioral target/check pairs | 36/36 |
| Human observations across 14 board targets | 16/16 |
| Automated physical assertions retained from #85 | 7/7 |
| Pending physical assertions | 0 |
| Simulation-only targets (physical not applicable) | 1 |

| Target | Build | Behavioral | Physical |
|---|---|---|---|
| `examples/blink` | passed | passed | passed |
| `examples/blink-vivado` | passed | passed | passed |
| `examples/flash-dspi-read` | passed | passed | passed |
| `examples/flash-qspi-read` | passed | passed | passed |
| `examples/flash-qspi-write` | passed | passed | passed |
| `examples/flash-spi-read` | passed | passed | passed |
| `examples/flash-spi-write` | passed | passed | passed |
| `examples/vga-1080p-bars` | passed | passed | passed |
| `examples/vga-480p-bars` | passed | passed | passed |
| `examples/vga-600p-bars` | passed | passed | passed |
| `examples/vga-720p-bars` | passed | passed | passed |
| `fpgatool/kitchen-sink-composed` | passed | passed | passed |
| `fpgatool/led-chaser` | passed | passed | passed |
| `fpgatool/mouse-demo` | passed | passed | passed |
| `fpgatool/uart-echo` | passed | passed | passed |
| `raster-engine/runtime` | passed | passed | passed |
| `tests/regression-suite/pypeline-parity-auto` | passed | passed | passed |
| `tests/regression-suite/pypeline-parity-auto-vivado` | passed | passed | passed |
| `tests/regression-suite/pypeline-parity-registers` | passed | passed | passed |
| `tests/regression-suite/pypeline-parity-registers-vivado` | passed | passed | passed |
| `tests/uart-text-capture` | not-applicable | passed | not-applicable |

## Operator evidence

The operator joined the actual T3 task thread after the ntfy notification (`HhPYmVF5RFwM`), explicitly authorized APPLEPIE access, and responded to each observation. Responses below are recorded verbatim, rather than reconstructed from machine output.

| Target | Observation | Response |
|---|---|---|
| `examples/blink` | `blink-visible` | everything looks correct |
| `examples/blink-vivado` | `blink-visible` | everything looks correct |
| `examples/vga-1080p-bars` | `monitor-pattern` | everything looks correct! |
| `examples/vga-480p-bars` | `monitor-pattern` | everything looks correct |
| `examples/vga-600p-bars` | `monitor-pattern` | yes |
| `examples/vga-720p-bars` | `monitor-pattern` | yup |
| `fpgatool/led-chaser` | `controls` | all work correctly |
| `fpgatool/mouse-demo` | `mouse-video` | yup |
| `fpgatool/kitchen-sink-composed` | `controls` | indeed they do |
| `fpgatool/kitchen-sink-composed` | `video-and-mouse` | indeed they do |
| `tests/regression-suite/pypeline-parity-auto` | `parity-output` | its dark |
| `tests/regression-suite/pypeline-parity-auto-vivado` | `parity-output` | yes |
| `tests/regression-suite/pypeline-parity-registers` | `parity-output` | yes |
| `tests/regression-suite/pypeline-parity-registers-vivado` | `parity-output` | yup |
| `raster-engine/runtime` | `cold-boot-display` | everything looks perfect! |
| `raster-engine/runtime` | `live-asset-replacement` | seamless again |

### Raster live replacements

| Transition | Operator response | Mailbox generation |
|---|---|---|
| scene-breakout | looks good! | 1 → 2 |
| scene-restore | seamless | 2 → 3 |
| font-striped | perfect | 3 → 4 |
| font-restore | seamless again | 4 → 5 |

Cold boot reached READY at generation 1. All four live publications advanced the generation without a configuration load. The final independent readback required a volatile bridge load; after readback the exact qualified runtime was reloaded and reached READY at generation 1.

## Authorized restoration

The fresh, independently repeated original array was SHA-256 `2d82e496c9e857fc361f353d5cf50e9790902965ffd2eef53e7854dd605bac46`. Its active scene expected layout `0x5afe51b5`, but the resident font had layout `0x89e0a996`. The pair was incompatible before the first persistent operation. The operator explicitly accepted Amber Components with the normal original font as the final state (“yes that sounds good”), then authorized the exact allocation plan (“i authorize this”).

- Plan SHA-256: `1dee3724eff11f59b2231b08e6783e9530f8404b2a8a851907bb315c6737e949`.
- Five append-only journal publications and one new immutable 9,688-byte Breakout payload. No erase or persistent FPGA configuration write.
- Changed sectors: `0x240000`, `0x280000`.
- All original payload bytes retained, including the superseded incompatible scene. Original font restored byte-for-byte.
- Register readback unchanged: `0002` (quad-enable already set).
- Two independent final full-array dumps exactly match the authorized predicted final image: `72577916580c396debc1a840f6a23a4073a154222e86575bef4fbfbd249c0260`. Whole-array equality to the initial flash is intentionally not claimed.
- Final qualified runtime active in volatile SRAM with Amber and original font; original initial SRAM configuration was not independently established.
- Board check-in succeeded; local ticket and checkout absent; no unresolved operation.

## Protected evidence and retention

- Parent archive: `/Users/billie/.local/share/abc-company/fpga/evidence/nix/task85-bd62bf1`. All 5,903 inventoried files (4,074,264,834 bytes) reverified after the session.
- Parent inventory SHA-256: `ea40a94cbae43361efa9fb2958bb51bb4abf0356aa937d2c6d86dd27894562de`.
- Parent matrix SHA-256: `ae303b34b40f603f8226e0c5a0b94425f924a3cea64c9ccba0e531029288b38f`.
- Session archive: `/Users/billie/.local/share/abc-company/fpga/evidence/nix/task86-human-session`.
- Session inventory: 187 files, 84305983 bytes; SHA-256 `92a10cb452e5e412fb0f8949811c853bdac545178c54d0d79bf2933f5d8dda33`.
- Session record SHA-256: `693619b5585500587ae15a05af2952237dd1b3637e082b8f534328f0b3074883`.
- Final matrix SHA-256: `f63937e9aa669ec036576da569812e1359b353264bc976ef362ac94d703cd716`.
- Restoration receipt SHA-256: `0d86b59aa3c2027fcafb716615813d8c043c691469354a018d30e6462ef2ee1f`.

The session archive retains both fresh backups, fixture identities, the approved plan, exact load transcripts, all four live reload receipts, independent final readbacks and qualification record copies. Task #85 original records are unchanged. Historical automated passes use exact-artifact evidence rather than rewriting pending historical record fields.

Capacity maintenance was performed before the human session under the applicable admission policy. No eligible outputs were reclaimed (0 bytes); host and external free space remained above the required reserves.

Qualification scope: the two exact source cohorts and retained bitstreams of task #85. No assertion of physical equivalence for changed future artifacts or vendor timing signoff is made.
