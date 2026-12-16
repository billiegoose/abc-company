# Basys 3 flash transport qualification

Targets: flash-spi-read, flash-spi-write, flash-dspi-read,
flash-qspi-read and flash-qspi-write. Build admission is not permission to
access a board. Physical qualification and exact-artifact evidence are separate.

**Safety boundary:** the final sector at 0x3f0000 is inside the current MFS1
allocation region. Historical examples call it reserved, but the allocator
makes no such guarantee. Do not erase it or load write-capable firmware until
a current complete flash backup, journal audit and explicit authorization
establish the safe operation and restoration plan. The text at 0x3e0000
may already be an indexed ebook; do not overwrite it to prepare a read test.
QSPI boot can conditionally set nonvolatile CR[1]; that is a separate effect
requiring prior authorization. Do not persist any qualification bitstream
in the configuration region.

## Physical procedure and evidence contract

1. Obtain a bounded explicit read authorization and exclusive APPLEPIE board
   lease. Record the initial volatile configuration, FTDI serial, IDCODE and
   restoration plan. Use only a reviewed readback bridge. Acquire two separate
   full 4,194,304-byte flash array dumps, and capture status/configuration
   register bytes (0x05 and 0x35). Retain raw transcripts and device identity.
2. Run `platform/fpgatool/.venv/bin/python platform/fpgatool/flash_qualification.py
   backup.bin repeat.bin` from the repository root. Retain its JSON audit.
   Reject truncated/different dumps, unsupported journal headers, invalid or
   uncommitted records, and any committed extent (including superseded records)
   overlapping the final sector. An unindexed byte is not permission to erase.
3. For each read demo, load the exact qualified bitstream into volatile SRAM
   only. Verify the independently acquired bytes at 0x3e0000 against the
   fixture; query UART at 115200 8-N-1 with ASCII R. Expect exactly ten bytes:
   F, flags (01 SPI, 05 DSPI, 19 QSPI), zero little-endian position, five text
   bytes and LF. Check the actual quad/dual activity flags, not just the display.
4. For a write demo, obtain a new explicit authorization naming the exact
   bitstream, device, backup digest, BCD value and every concrete array operation
   (including recovery), plus separate CR[1] permission for QSPI. No destructive
   test is allowed through the ordinary volatile qualification adapter. Before
   loading the write-capable firmware, recheck the backup against the live
   array under the same lease. Do not proceed if the journal or flash differs.
5. Under supervision, load the reviewed volatile artifact, select the agreed
   BCD value, and trigger exactly one save. The firmware erases 0x3f0000..0x3fffff
   then programs exactly A5, high BCD byte, low BCD byte and their XOR with 5A.
   Capture UART save status and an independent full-array dump. Reload the same
   volatile artifact without triggering another save; capture its exact stored
   value, transport flags, DONE transcript and a further complete dump.
6. Restore through the reviewed recovery bridge: erase only the same final
   sector, program the exact non-erased bytes from the original backup, and
   independently dump the entire array again. Require exact original array
   equality, including the configuration and journal, and verify register
   preservation (only explicitly authorized CR[1] may differ). If any operation
   or verification fails, stop ordinary testing, retain backups, report the
   uncertain state, and obtain supervised recovery authorization as necessary.
7. Verify the actual persistence and restoration with `flash_qualification.verify_persistence` (complete independent array dumps, saved and reloaded UART frames, register bytes and expected BCD record). Retain the original evidence. The automated adapter records the checklist result after the checks pass; use `qualify-observe` only for an actual separately supervised observation with retained validated evidence.

The hardware procedure applies to each exact artifact. SPI and QSPI write passed
the automated procedure on 2026-12-11 at `5c31d64`; see the
[automated hardware results](flash-automated-write-results-2026-12-11.md).
These results do not automatically qualify a future artifact.

### Automated write stimulus

Both write recipes declare `scratch-persistence` as an automated physical test (`flash-scratch-persistence`). The assertion encompasses the entire independently verified save/reload/restore cycle, not just the UART response. The ordinary `qualify-physical` invocation still rejects destructive targets. The explicitly authorized adapter now supports the following two-stage procedure.

### Automated operator workflow

Use a passing, current Nix software qualification record for the exact write target, and obtain APPLEPIE admission. The following commands are templates: replace the record, serial, UART port and digest with the actual values. Preflight is read-only with respect to flash; it replaces the volatile FPGA configuration with the pinned independent SOJ v2 bridge.

```sh
./fpga qualify-physical --record "$RECORD" --serial "$SERIAL" --uart-port "$UART" --flash-preflight
```

Review the printed plan and retain its attempt directory. The SHA-256 covers the target, exact bitstream, board identity, UART, independent backup and journal hashes, original register bytes, pinned bridge identity, expected final register state, fixed stimulus and recovery scope. The preflight does not mark the physical checklist passed. For SPI, authorize the exact printed plan digest:

```sh
./fpga qualify-physical --record "$RECORD" --serial "$SERIAL" --uart-port "$UART" --authorize-flash-write "$PLAN_SHA256"
```

For QSPI, explicitly authorize the additional conditional nonvolatile quad-enable effect by adding `--authorize-flash-register`. This permission is not valid for SPI or read-only preflight. Array restoration does not undo an authorized CR[1] change. The second invocation independently repeats both full readbacks and the journal audit under its own exclusive operation, and rejects a changed plan before loading the write firmware. A scratch record that already equals the fixed stimulus is rejected because it cannot demonstrate a new save.

The adapter requests a single bounded 1,820-second broker operation (1,800-second work budget plus cleanup). The broker may deny it. Do not split the write/recovery cycle or bypass a denial. It requires the reviewed openFPGALoader SOJ v2 bridge at `/usr/local/share/openFPGALoader/spiOverJtag_xc7a35tcpg236.bit.gz`, verified by SHA-256, and the existing pyFTDI/pySerial environment. No automatic download or substitution is permitted. The adapter leaves the independent volatile bridge loaded after verified restoration; it does not restore the previous SRAM design or program the configuration region.

A successful attempt updates the exact-artifact `scratch-persistence` checklist automatically. Evidence includes raw full-array dumps, original/repeated register observations, UART frames, bridge and configuration transcripts, the canonical plan and result JSON. A failure after the destructive boundary retains the broker pending-operation interlock unless independent full-array restoration and allowed register effects have been verified. A known completed but unsuccessful save may be restored once without retrying the save. Ambiguous completion, unexpected outside-sector changes, register mismatch, or unverified restoration require supervised recovery. Preserve the attempt directory; do not retry or power-cycle to clear an unresolved operation.

The automated adapter passed host-only regression tests and both actual destructive write qualification cycles on 2026-12-11. The pinned bridge reports the exact ASCII version `02.00`. The stimulus uses the existing bounded UART transmit/drain worker before closing its connection. These corrections are covered by the successful physical results. The initial SPI attempt timed out after attempting transmission; idle UART observations and two independent full-array dumps verified no change before a corrected attempt was authorized. Broker expiry alone is not evidence of flash idle or restoration. See the [automated hardware results](flash-automated-write-results-2026-12-11.md).

The write demos also accept `Q14SAVE!` (eight bytes, no newline) once per volatile configuration when boot has completed and the store is idle. This requests one save of fixed BCD 2468, producing `a5 24 68 b3`. It is accidental-trigger mitigation, not authentication. Do not connect untrusted UART sources or press the save button during a supervised run. Obtain explicit permission for the actual stimulus, affected flash range and restoration before loading. A missing response is not permission to retry; retain exclusive ownership and the pending-operation interlock until flash idle and restoration are independently established.

Retain the exact bitstream, original and repeated backup, written/reloaded/restored dumps, UART frames, register readbacks and recovery transcripts. Record what was observed in the qualification checklist; no separate authorization or promotion document is needed. Historical records retain their original format and meaning.
