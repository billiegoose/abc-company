# APPLEPIE and PGC shared-access acceptance

Task #39 software and interactive acceptance record for December 3, 2026.

## Tested revisions

| Repository | Revision |
| --- | --- |
| abc-company | `6aec98ad869b60e340e50f56e303baa7e664eede` |
| poor-girls-codex | `c35e9d56a2a6b1fa537f287e2f0ece68cfd7b08a` |

The local debug APPLEPIE build passed signature verification with ad hoc
signing. Executable SHA-256:
`9b62e929874a85785853b5d3f00a161f13bd0e6d986d2ffb769d8ca59223bbdc`.

## Machine results

- PGC `python -m unittest discover -s tests` passed all 441 tests. Camera
  coverage includes state for independent routing sessions, ticket-only
  state, mismatched routing IDs, checked-in and revoked credentials,
  protocol migration and reuse of verified JPEG bytes on browser retry.
- The focused FPGA `test_applepie.py` suite passed all 33 tests from this
  worktree with the existing configured host Python environment. Tests
  exercise admission and cleanup with mocked hardware. A fresh bare venv
  lacked the test dependency `pyftdi`.
- `swift test` could not import `Testing` under the installed macOS Command
  Line Tools (Swift 6.3.3). The new test's assertions also ran successfully
  in a standalone executable compiled from the same ApplePieCore sources.
  The integration used the actual private Unix socket and an injected
  clock. Refresh kept a queued, unclaimed ticket live past one hour. When
  refresh stopped, the ticket expired after 30 seconds. Authorization
  survived through 3,599 seconds of empty state, expired at 3,600 seconds,
  and a fresh checkout succeeded after reauthorization.
- A separate isolated socket run used this worktree's `./fpga lease` CLI,
  the real ApplePieCore broker and PGC's bridge under a temporary home.
  Session A checked out, the broker exposed its supplied T3 name and ID,
  and PGC read A's on-disk lease and verified a synthetic board JPEG.
  Session B queued and its capture and forged-session operation were
  rejected. A checked in while an operation was active. B stayed queued
  until A's admitted operation finished, then checked out and verified
  a synthetic monitor JPEG. Checked-in A and revoked B received no
  image. The operation was broker-only and no USB or camera was opened.

## Initial acceptance attempt

The [original T3 thread](https://app.t3.codes/threads/a04b34df-91f8-4044-8cca-ed382e1b1441/mcp%3A13dcac58-bc11-42a8-ae77-054c739b7ffd)
requested fresh authorization and the initial state, permitted duration and
restoration details. ntfy accepted publication as `utOqgTaXiQPZ`.
Authorization and operator observations remain pending. No production broker
lease, USB access, physical camera capture, or hardware change occurred.

After authorization, record each transition with its actual command, result,
time, and operator observation. Confirm camera mappings and the initial
board, display and app state. Check out with the active PGC routing ID and
T3 metadata, and ask the operator to confirm the APPLEPIE owner and visible
capture indicators. Verify actual board and monitor JPEG attachments. Queue
a second routing session and verify denied capture and board admission,
then observe FIFO handoff through completion of an agreed bounded
operation. Verify capture with the new lease and denial after check-in and
revocation. Compare the final state to the restoration agreement, verify
release of owned leases, and record any uncertainty. Keep the physical
batch read-only and avoid configuration loads, flash writes, and use of
captured stills as a substitute for the operator's observations.


## Resumed acceptance

The [resumed T3 thread](https://app.t3.codes/threads/a04b34df-91f8-4044-8cca-ed382e1b1441/mcp%3A5cb29f48-5de2-4927-9b67-1f2832d2cd3e)
requested a fresh 25-minute window for read-only Basys 3 access and authorized
JPEG attachment from both cameras. ntfy published the request as
`ybATXzMpfidZ` and the request to verify camera mappings and authorize checkout
as `wAwTPeDIuvzm`.

The ABC integration revision used in the live run was
`a751f44f35e63ecfdd6f6249646e7b1ed007056d`. Its Git tree is identical to
the earlier ABC software revision in the table. The live run used the PGC
revision in the table. All 441 PGC tests, all 33 focused FPGA tests, the
standalone socket clock probe, and the cross-repository CLI and broker
exercise passed again. The fresh APPLEPIE debug build passed signature verification.
`swift test` again stopped at the missing `Testing` module. The app opened for
acceptance was the signature-verified earlier build from the identical source
tree, with the executable hash above.

The operator authorized the 25-minute window and reported a blank monitor
and no seven-segment error code. A Raster Engine scene/font mismatch was
suspected. The exact running image and cause of the blank display were
unverified. The restoration plan was to leave the board and display as found,
return camera settings to their initial state if changed, and close the test
app, which was initially closed. No bitstream loads or flash writes were
authorized.

At the operator's request the live camera scope was narrowed to the board
camera. The monitor camera remained excluded from the live run. The board
camera was mapped and automation-enabled at the start. The monitor mapping
changed during setup, with automation off, and the operator asked to keep it.
ntfy published the board-only authorization prompt as `DyD7ATkESfkf` and the
restoration prompt as `vucqXfHIVnt5`.

| Local time (EST) | Observed result |
| --- | --- |
| 15:22 | Session A checked out using `./fpga lease checkout` and the actual T3 thread ID. APPLEPIE reported and the operator saw “Task #39 PGC session a”. The operator did not see the red banner. |
| 15:22:52 | PGC staged a verified board JPEG for A, 1920 × 1080, 424,027 bytes, SHA-256 `de114cd9c3868d92162fb99166b374ce3434af22323636ee279c6677832f789d`. |
| 15:23:02 | Session B queued. PGC returned an actionable checkout error with zero attachments. The FPGA operation adapter denied B before USB access. |
| 15:23:12–13 | B took ownership after A's admitted USB operation finished. The operator saw B in the queue and “Task #39 PGC session b” as holder. The individual acknowledgements are recorded below. |
| 15:23:34 | PGC staged a verified board JPEG for B, 1920 × 1080, 407,619 bytes, SHA-256 `7afffcfb1308cbaa3394a139ad668fc89f1a989ff13239c162e7eeb5febe5db0`. The operator reported no visible capture activity. |
| 15:25:15 | After revocation, B's camera and FPGA admission attempts returned `stale_lease` with no image or USB access. The CLI removed B's stale credential on check-in. The broker reported unauthorized, no queue and no unresolved operation. The compatibility lock and APPLEPIE interlock were absent. |

### Bounded handoff stimulus and acknowledgements

The temporary probe ran with A's `PGC_SESSION_ID` and the worktree's
`tools/fpgatool` on `PYTHONPATH`. The read-only stimulus was this PyUSB
descriptor enumeration inside the production admission context.

```python
with applepie.operation(45):
    devices = list(usb.core.find(find_all=True, idVendor=0x0403, idProduct=0x6010))
```

The probe reported the count, required at least one candidate, dropped the
device references and held admission until the harness touched a local
completion marker or a 25-second monotonic wait expired. It issued no USB
interface claim, UART or JTAG command, or flash access. Each CLI call used the
respective routing session in `PGC_SESSION_ID`. B retried the same
`./fpga lease checkout --thread-id '<T3 thread ID>' --display-name 'Task #39 PGC session b'`
command, retaining its ticket in the CLI's session state.

| Sequence | Local time (EST) | Stimulus and machine result |
| --- | --- | --- |
| 1 | 15:23:12, batch start | B retried checkout and received `Queued. Repeat checkout within 30 seconds.` |
| 2 | 15:23:12–13 | A entered `applepie.operation(45)` and the probe printed `admitted; USB descriptor enumeration found 1 FT2232H candidate(s)`. The harness waited for this line before requesting check-in. |
| 3 | 15:23:12–13 | A ran `./fpga lease check-in` and the CLI printed `Check-in requested`. The completion marker had yet to be created. |
| 4 | 15:23:12–13 | B retried checkout and again received `Queued. Repeat checkout within 30 seconds.`. The harness required this reply before allowing A to leave its operation. |
| 5 | 15:23:13 | The harness touched the completion marker and waited for the probe to exit successfully. The probe printed `finished and released admission` after the context returned from broker completion and compatibility lock cleanup. |
| 6 | After probe exit, before 15:23:34 | B retried checkout and received `Checked out`. A status request reported B as owner, `waiting_count: 0` and `operation_unresolved: False`. A's subsequent PGC camera call returned `No active APPLEPIE lease for this session` with zero attachments. |

The batch-start time comes from the T3 command output. The local probe log
and completion marker provide the file timestamps that bracket the drain
sequence. Individual CLI acknowledgements were ordered in the transcript
without separate timestamps. Raw broker replies and credentials were left
out of the evidence, and no timed USB trace was collected.

The operator's final display observation was “monitor looks good.” No board
reset, bitstream load, or flash write was performed. APPLEPIE was closed after
verifying revocation and release, and the preferred monitor mapping was left
in place with its automation disabled.

PGC's existing watcher staged and submitted each verified JPEG through
`chatgpt-web`. Reopening the two dedicated conversations showed the matching
SHA-256 in each submitted tool result and one loaded 1920 × 1080 user
attachment in each conversation. The live checks verified board-camera
delivery only. **Operator verification of the red capture banner is pending
in the resumed T3 workflow.** The operator confirmed both owner names and
saw B in the queue, but reported missing A's banner and seeing no visible
capture activity later. The monitor camera was outside the agreed live scope.

## Software verification after review

PGC revision `9441e20937fcfe19705857473cb97e8fb450ca43` adds recovery guidance
for `stale_lease`. It asks the caller to check broker status and obtain
operator authorization if needed before checking out again. The 17 focused
camera bridge and web tests and the full 441-test PGC suite passed at this
revision. The physical evidence above is from the original live run.
