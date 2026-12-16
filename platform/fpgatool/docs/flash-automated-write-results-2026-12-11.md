# Automated destructive flash qualification — 2026-12-11

## Result and scope

Both `examples/flash-spi-write` and `examples/flash-qspi-write` passed the Nix build, behavioral checks, and the automated physical `scratch-persistence` checklist on the Digilent Basys 3. The clean qualified source commit is `5c31d64914546b1e7ef3289fa30cb69d4edde7c8`. The input digest for both qualification records is `2f9e933015078fb58f8b5ff88e2106bc8a8807e13b8122dd2e8826b7506f33d0`. These are exact-artifact observations, not authorization for future destructive operations or qualification of later firmware. The three read targets are outside this result's scope.

| Check | SPI write | QSPI write |
| --- | --- | --- |
| Nix build and behavioral checks | Passed | Passed |
| Two independent 4 MiB backups and MFS1 journal audit | Passed | Passed |
| Exact one-shot save of BCD 2468 | Passed | Passed |
| Independent complete post-save array comparison | Passed | Passed |
| Persistence after volatile FPGA reload | Passed | Passed |
| Independent restoration of every original flash byte | Passed | Passed |
| Status and configuration register preservation | Passed | Passed |

## Device, operations and observed bytes

- Basys 3 Artix-7 `xc7a35tcpg236-1`; FPGA IDCODE `0x0362d093`; flash JEDEC ID `010215`; FTDI serial `210183735787`.
- The backup and repeat dumps were identical and complete (4,194,304 bytes each). The MFS1 journal audit found 60 committed entries, none overlapping the final sector `0x3f0000..0x3fffff`.
- Each authorized cycle erased only that sector, saved `a52468b3`, verified the complete written and reloaded arrays, and restored the original sector containing `a5006798` followed by erased bytes. No configuration-region programming was performed.
- Both cycles observed original BCD `0067`, saved BCD `2468`, and preserved SR/CR `0002` before, after save, after reload, and after restoration. Quad-enable was already set; the separately authorized QSPI conditional CR[1] update did not change the register.

| UART diagnostic (115200 8-N-1) | SPI | QSPI |
| --- | --- | --- |
| Initial boot | `46016700a5006798000a` | `46196700a5006798000a` |
| Completed save | `46016824a52468b3000a` | `46396824a52468b3000a` |
| Reload | `46016824a52468b3000a` | `46196824a52468b3000a` |

The QSPI save reports both quad read and quad write activity; reload reports quad read activity and the persisted value. The original and restored full-array SHA-256 for both cycles is `2d82e496c9e857fc361f353d5cf50e9790902965ffd2eef53e7854dd605bac46`. The written and reloaded array SHA-256 for both is `3893f24e69543fdc978c26c4127980186b201d31519e74da1cd24684d95225a3`.

## Exact artifacts and retained evidence

| Target | Bitstream SHA-256 | Authorized plan SHA-256 |
| --- | --- | --- |
| SPI write | `cc08f0e7f12b05cba362d0efb92740942f6a41ae5ecfded4d2fa8b5625d4d0eb` | `86ecc65b2290477ab94ba57f1db5f8bda809d01f43ab691f1034afa9559c3c1d` |
| QSPI write | `ad90d56a1a7bc389cf11bc8309a53c014850b49029c1470e7cc49182dd172f56` | `3a5228227d614ada0063a1cc63b60ed93aa855e7254ce794a38ce27620cae2de` |

Each bitstream is 2,192,113 bytes. The following paths are relative to `platform/fpgatool/` and identify retained local evidence (ignored build output, not committed artifacts):

| Target | Software and physical checklist | Physical attempt directory |
| --- | --- | --- |
| SPI write | `build/qualification/basys3/examples_flash_spi_write_20261211_171817_3b11be76ef734194add550a60386db36/qualification.json` | `build/physical-qualification/basys3/examples_flash_spi_write_20261211_172141_128d3e7675144c3381445703b7b0df45` |
| QSPI write | `build/qualification/basys3/examples_flash_qspi_write_20261211_172656_3871c5a20c5a4040b8d2ac6313652c0a/qualification.json` | `build/physical-qualification/basys3/examples_flash_qspi_write_20261211_172932_0e877df5b3db4fc48b030a9551499641` |

Each successful attempt contains `plan.json`, `result.json`, five complete array dumps (`backup.bin`, `repeat.bin`, `written.bin`, `reloaded.bin`, `restored.bin`), UART frames, stimulus evidence, configuration and independent SPI transcripts. Both checklists and `verify_persistence` were replayed against the retained evidence when preparing this document.

## Runner corrections and interrupted attempt

1. `1956e48` introduced the backup-bound destructive qualification runner and fail-closed checks.
2. `ab5b33e` corrected the exact USER4 version check to match the pinned SOJ bridge's actual `02.00` response. The earlier read-only preflight was rejected before any flash mutation.
3. The first SPI write execution timed out after attempting the UART stimulus. Its failed record and evidence remain retained under `build/physical-qualification/basys3/examples_flash_spi_write_20261211_170843_be53e62971cd450fbb00984722256cbf`. The runner stopped without another stimulus or blind recovery erase. Three subsequent read-only diagnostics of the loaded firmware reported `0067`; two new complete independent readbacks matched the original backup and registers. The recovery audit is `build/physical-qualification/basys3/examples_flash_spi_write_20261211_171431_a5b508e92396402c8fb213cce90b825e`. No restoration writes were needed for that failed attempt. Broker retirement did not establish flash safety; the independent observations did.
4. `5c31d64` switched the one-shot stimulus to the bounded UART worker, including drain before close. Fourteen runner and transport regression tests passed after the change. Both successful hardware cycles used this revision and retained the original reviewed artifact digests. The precise cause of the original missed save was not independently observed on the UART wire.

At completion APPLEPIE reported no unresolved operations. Both final array dumps exactly matched the original image, and the independent bridge remained loaded in volatile SRAM. The previous SRAM design was not restored.

See [qualification procedure](flash-qualification.md) for current commands, authorization and recovery requirements, and [historical physical observations](flash-physical-results-2026-12-08.md) for earlier manual results.
