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
