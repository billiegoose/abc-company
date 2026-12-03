# APPLEPIE and PGC shared-access acceptance

Task #39 software verification on December 3, 2026. Physical acceptance is
pending the operator's fresh authorization, availability, and restoration
agreement.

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

## Interactive acceptance

The [active T3 thread](https://app.t3.codes/threads/a04b34df-91f8-4044-8cca-ed382e1b1441/mcp%3A13dcac58-bc11-42a8-ae77-054c739b7ffd)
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
