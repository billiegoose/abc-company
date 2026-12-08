# Basys 3 flash transport qualification

Candidate targets: flash-spi-read, flash-spi-write, flash-dspi-read,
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
2. Run `tools/fpgatool/.venv/bin/python tools/fpgatool/flash_qualification.py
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
7. Submit each separate write record with the external qualification command.
   `initial-readback` is JSON with `backup`, `repeat`, `audit`, `registers`;
   `final-readback` is JSON with `written`, `reloaded`, `restored`, `reload_log`,
   `reload_uart`, `write_uart`, `registers`. Each file reference is a retained
   digest/size/path identity; register captures contain status then configuration
   bytes. The external validator reconstructs the permitted erase/program
   sequence and original scratch data, independently checks full-array images
   and UART persistence, and refuses promotion on any mismatch.

The hardware procedure is a requirement, not a claim that physical testing
has already occurred. Each target remains a candidate until its exact artifact
has its own complete qualifying record.

### Automated write stimulus

The write demos also accept the exact UART sequence `Q14SAVE!` when boot has completed and the store is idle. It requests one save of the fixed BCD value 2468 per volatile configuration, through the same persistent store used by BTNC. Invalid sequences, busy-state requests and repeated requests cannot initiate another automated save. This is accidental-trigger mitigation, not authentication. The firmware remains destructive and requires the same explicit external authorization, independent backup and overlap audit. The resulting record must be `a5 24 68 b3`; verify the checksum, persistence after reconfiguration and complete original-array restoration.

### Automated write stimulus

The exact-artifact review must cover both the physical save button and the
UART sequence `Q14SAVE!` (eight bytes, no newline). The latter can trigger
one fixed BCD 2468 save per volatile configuration, after boot and while
the store is idle. It is not authentication. Do not connect an untrusted
UART source or press the physical save button during a supervised run.
Authorize this exact stimulus and its resulting erase/program operations,
including independently reviewed restoration, before loading the firmware.
A failed or missing save response is not permission to retry. Preserve
exclusive board ownership and the pending-operation interlock until actual
flash idle, array contents and restoration are independently established
through the supported recovery procedure. Obtain fresh explicit
authorization before a subsequent destructive attempt.

### Machine evidence (`flash-write-machine-v1`)

The external recorder supports a separate, versioned schema for these two
write targets only. Its authorization includes the exact stimulus hex and
full original backup SHA-256 in addition to the existing artifact, device,
lease, review, time window and concrete operation plan. It admits only the
fixed four-byte BCD save and the recovery erase/program of the original four
bytes (the remainder must already be erased). Its report binds the same
identity and records the verdict (`passed`, `failed`, or `incomplete`),
restoration boolean, failure reason and hashed evidence files. Required
roles are `authorization`, `lease`, `detect`, `backup`, `repeat`,
`registers_before`, `initial_uart`, `load`, `stimulus`, and `bitstream`.
Additional roles are `save_uart`, `written`, `reload`, `reload_uart`,
`reloaded`, `restore_erase`, `restore_program`, `restored`, and
`registers_after`. A pass requires every role, exact idle save and reload
frames, exact independently read-back arrays, both recovery transcripts,
register preservation and a completed lease. Failed or incomplete attempts
may omit measurements never acquired, but cannot be promoted. The lease
record uses `lease_id`, `device`, `operator`, `acquired_at`, `released_at`
(null for unresolved). Recovery transcripts retain timestamped bridge
opcode/tx/rx rows; the firmware save is an aggregate machine observation,
not a claim to have captured its internal wire transactions. The generic
external schema and its human-transition requirements remain unchanged.
Historical evidence is not retroactively authorized under this schema.
