# Task #14 physical execution checkpoint — 2026-12-08

This is an execution checkpoint, not a promoted qualification baseline.

All five named flash transports passed software qualification before physical testing. The write targets were subsequently rebuilt with a fixed, gated, one-shot UART save stimulus (`Q14SAVE!`, BCD 2468), and both replacement bitstreams passed software qualification. The earlier three read records are historical exact-artifact evidence, not current-source baseline promotions after the stimulus change.

## Actual board observations

| Target | Physical outcome | Evidence |
| --- | --- | --- |
| SPI read | Passed | `4601000054484520540a` |
| DSPI read | Passed | `4605000054484520540a` |
| QSPI read | Passed | `4619000054484520540a` |
| SPI write | Passed save, reload and complete independent restoration | `46016824a52468b3000a` |
| QSPI write | Failed save; recovery outstanding | `463b6700a5006798000a` |

The read batch is retained under `build/physical-qualification/basys3/batch_20261208_163041_a17167e1350a47e88ddd91ad2d2612d9`. Two full-array backups before and after the read batch agreed. The MFS1 audit found 60 committed entries and no overlap with the explicitly authorized final-sector range `0x3f0000..0x3fffff`. The original four scratch bytes were `a5006798`; all remaining bytes in the sector were erased. The original 4 MiB array SHA-256 is `2d82e496c9e857fc361f353d5cf50e9790902965ffd2eef53e7854dd605bac46`.

The SPI write cycle used bitstream SHA-256 `42f337c82e12a42865874fe3d9f205f7c18698df562d666b96ea80fcfb4b3c45`. Its boot diagnostic returned BCD 0067, the fixed UART stimulus saved 2468, independent readback verified `a52468b3` and every byte outside the scratch sector, and a volatile reload recovered the saved record. Independent restoration erased only the audited sector and programmed its original four bytes. The complete restored array was byte-identical to both original backups, and SR/CR remained `00/02`. Evidence: `build/qualification/flash14-spi-write-physical-20261208T170151Z`.

The QSPI write cycle used bitstream SHA-256 `91f08fbb00c493a9cf5b87fab9afe8ae53e1805333fdc823ed69067a6c78f93a`. The exact boot diagnostic was `46196700a5006798000a`. The single save stimulus returned an idle diagnostic with save-error and quad-write-activity bits set; the stored value reported by the controller remained 0067. This does not establish the actual contents of the sector or identify the root cause. The controller polls WIP before its program verification; the diagnostic is emitted only when the controller is not busy. The host's conservative pending-write interlock nevertheless retained the APPLEPIE operation and local board reservation when the failure was raised. Evidence: `build/qualification/flash14-qspi-write-physical-20261208T170319Z`, including independent pre-operation backups and the actual failed frame preserved from the execution transcript.

## Required recovery and completion

Do not retry the save, power-cycle, bypass the broker, or allocate the board to another task while recovery is pending. Reconcile the stopped APPLEPIE operation through its supported operator procedure, retain exclusive access, perform a complete independent readback, and restore only the audited final sector if necessary. Refuse additional writes if any bytes outside the authorized sector differ. The verified openFPGALoader 1.1.1 SOJ v2 bridge provides an independent path: JEDEC `010215`, initial registers `0002`, and exact known scratch readback were demonstrated before mutation; the SPI restoration subsequently verified that path. No claim is made that the flash was restored after the failed QSPI operation.

Diagnose the actual QSPI write failure from the readback and admitted implementation before another authorized attempt. The SPI machine-observation record is not a human attestation or a capture of each firmware-internal bus transaction. The external qualification validator currently requires a distinct raw operation transcript and human transition attestation; it has not been weakened or supplied synthetic evidence. Its firmware review scope also needs to be updated to describe the new UART stimulus. Complete those evidence-contract changes and current-source qualification before promoting baselines. Raw flash dumps and local authorization/evidence records are intentionally not committed.

## Final qualification and recovery closeout — supersedes the checkpoint above

Following the operator's APPLEPIE restart and explicit instruction to resume, the interrupted operation was reconciled and the stale local reservation was recovered. Independent full-array readbacks agreed with the original backup; JEDEC was `010215`, SR/CR were `00/02`, and the entire scratch sector was unchanged. No recovery mutation was necessary. Recovery evidence: `build/qualification/flash14-orphan-recovery-20261208T190137Z`.

The QSPI controller now verifies WEL before destructive commands and validates command-completion status, including program/erase errors. The stateful transport test model verifies actual NOR mutations and rejects an unsuccessful write-enable operation. The precise cause of the historical physical failure was not independently established; the corrected implementation subsequently passed actual quad programming. The QSPI write route uses seed 2 without relaxing timing acceptance. Firmware review now includes both button and gated UART activation paths. The separate `flash-write-machine-v1` evidence contract binds exact firmware, authorization, device, stimulus, independent full-array readbacks, persistence and restoration without inventing human attestations or firmware-internal wire captures. Failed or incomplete machine records cannot qualify.

All five software qualifications were rebuilt and independently replayed from clean source commit `15af67b`. Fresh physical tests used those exact admitted bitstreams:

| Target | Build | Behavioral | Physical | Observed UART frame |
| --- | --- | --- | --- | --- |
| SPI read | Passed | Passed | Passed | `4601000054484520540a` |
| DSPI read | Passed | Passed | Passed | `4605000054484520540a` |
| QSPI read | Passed | Passed | Passed | `4619000054484520540a` |
| SPI write | Passed | Passed | Passed | `46016824a52468b3000a` |
| QSPI write | Passed | Passed | Passed | `46396824a52468b3000a` |

The read batch is `build/physical-qualification/basys3/batch_20261208_194836_81db5ebf816d4bcdba3cfafb0e46b895/physical.json`. Independent post-read full-array verification is retained at `build/qualification/flash14-current-post-read-20261208T194906Z`.

The SPI and QSPI writes both booted from the original BCD 0067 record, saved BCD 2468 using the authorized UART stimulus, passed independent exact full-array comparison, survived volatile reload, and restored the original final sector through an independent SPI bridge. Both restored arrays matched the original 4 MiB backup byte for byte (SHA-256 `2d82e496c9e857fc361f353d5cf50e9790902965ffd2eef53e7854dd605bac46`). SR/CR remained `00/02`. No outside-scratch mutation occurred.

Machine evidence was independently replayed and accepted:

- SPI: `build/external-physical-qualification/basys3/fpgatool_flash_spi_write_20261208_195230_7b72899f24374ccd822db33936096ede/external.json`.
- QSPI: `build/external-physical-qualification/basys3/fpgatool_flash_qspi_write_20261208_195409_8cf7ce50f9804c5f8d3a170939b4b67d/external.json`.

All five baseline promotions succeeded at the original clean source commit. Generated baseline files were held temporarily outside the checkout between promotions so that the existing clean-source guard remained effective. Ten flash safety tests and 35 general qualification tests passed. The shared build-capacity lease was released after container cleanup and guest sync; the conservative retained upper bound was 98,954,317,824 bytes. The physical board was checked in with no unresolved broker operation or residual local board lock. Raw flash contents and private execution evidence remain local rather than being committed.

## Subsequent automated qualification

The [2026-12-11 automated write results](flash-automated-write-results-2026-12-11.md) record successful Nix SPI and QSPI write cycles using the backup-bound qualification runner, including independent restoration and the resolution of an interrupted SPI attempt. The historical observations above remain unchanged.
