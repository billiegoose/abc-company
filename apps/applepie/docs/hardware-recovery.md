# Interrupted operation recovery

Ownership and hardware safety are independent. Checkout is not permission to
write flash. A missing controller, expired budget, closed USB handle, or
broker restart is not evidence of safe hardware. The supported host paths
cooperate with the broker; arbitrary direct USB access is outside this boundary.

## Transition contract

| Safety state | Ownership / admission | Transition |
|---|---|---|
| Clear | Operator may authorize normal checkout; FIFO applies | Begin writes durable incident before admitting work |
| Active | One existing normal operation, other checkouts may queue | Verified cleanup finishes; uncertain failure or deadline quarantines |
| Quarantined | No new hardware operation; timeout never releases ownership | Inspect, then request an exact recovery plan |
| Requested | Normal admission revoked; old operation may not finish the incident | Operator rejects or approves after verified drain and exact reservation match |
| Approved | Session-bound recovery credential only; no normal operation | Begin once within 600 seconds; rejection or expiry requires fresh review |
| Running | One recovery controller, persistent inherited fence | Report failure or verified evidence; timeout/crash remains quarantined |
| Review | No normal admission | Operator verifies retained evidence and drain, then resolves or rejects |
| Resolved | Incident and compatibility reservation archived; authorization revoked | Explicitly authorize a fresh normal checkout |

A restart invalidates all checkout and recovery credentials; the durable
record and all attempt records survive. Recovery requests can be repeated
only for the same session and plan until rejection or expiration. A recovery
attempt that has not reported can be rejected after the controller fence is
free, or retried after its deadline and renewed drain review. Camera cleanup
still in progress cannot be fenced by recovery. Ordinary overdue completion
is accepted only from the existing cooperative owner before recovery fencing,
after actual verified cleanup. It is never inferred from elapsed time.

## Operator procedure

1. `./fpga lease inspect` shows broker safety, owner, incident, scope, and
   recovery attempt (no credentials). Use the Lease details popover in
   APPLEPIE to inspect and review a recovery request.
2. Stop old controller(s) and descendants using the supported process controls.
   Check the recorded owner identity and device state. A new controller holds
   `basys3-controller.lock` across its lifetime and passes its descriptor to
   programmer subprocesses; the broker must acquire the same fence before
   approval and final resolution. Never delete that fence. Legacy clients did
   not inherit it; independently verify the old process and all descendants
   have stopped, and document how. Do not rely on PID absence alone.
3. Request recovery with `./fpga lease recover --evidence PATH` for an
   independently established safe state in an ordinary incident. This mode
   executes no device commands and requires operator review of the actual
   evidence, not just an agent assertion. For the retained Task #14 incident
   use the exact scoped adapter below instead. Record drain verification and
   review the exact plan digest before selecting Approve restricted recovery.
4. Repeat the same command to execute under the restricted credential. Failure
   preserves quarantine, evidence and old reservation. Rejection or a fresh
   request after timeout permits another reviewed attempt. Disconnect or
   reconnect does not itself change the safety state.
5. Review the retained evidence directory and independent device state, then
   enter a verification note and select Verify and resolve. The broker archives
   the incident and exact compatibility directory before removing the marker;
   a crash after archiving the directory remains recoverable. Reauthorize
   normal checkout explicitly only after successful resolution.

## Existing Task #14 incident (2026-12-08)

The original empty marker and compatibility lock are preserved. The migrated
broker recognizes their retained owner-record digest, not the lock's age. The
legacy record initially has no recorded scope; the exact original authorization
and backup must be independently validated before selecting recovery. The
failed QSPI save UART frame is `463b6700a5006798000a`: idle controller with
save-error and quad activity, but no verified restoration. This is not proof
that the array is intact. The source evidence is retained in Task #14's
`tools/fpgatool/build/qualification/flash14-qspi-write-physical-20261208T170319Z`.
Do not commit its raw flash contents or lease credentials.

With the new broker deployed **and explicit operator approval**, request the
read-only diagnostic plan:

```
./fpga lease recover --plan /absolute/path/to/flash14-qspi-write-physical-20261208T170319Z
```

The adapter verifies the prior authorization digest, both 4 MiB backups,
original register evidence, exact board identity and bounded restoration
scope. It pins the independent loader and SOJ bridge identities. Diagnostics
may replace volatile FPGA configuration with the independent bridge; they do
not grant persistent writes. Before doing so, the operator must establish
that the previous controller and firmware have stopped flash activity.
The adapter obtains two independent full-array dumps and reads SR/CR.
Any difference outside `0x3f0000..0x3fffff` or unexpected register state
halts the attempt. If the full array already matches the backup, two final
full dumps and register evidence are required. If only the final sector
changed, a separate `--restore` request requires fresh operator approval.
That request permits only the originally authorized erase of that sector and
programming the original four bytes. It never permits repeating the failed
save or writing elsewhere. Both final dumps must match the original full
array and registers must be `00/02`. No automatic board reset, flash-wide
erase, or firmware retry is permitted. A failed attempt is retained and
requires another reviewed request. A different incident or authorization is
not admitted to this particular adapter.

This implementation has been tested offline with synthetic controllers and
socket clients; actual device recovery has not been attempted. The Task #14
incident is still quarantined. Unsupported incident types require independently
verified operator evidence, not automatic restoration. This is a cooperative
local safety boundary, not protection from arbitrary same-user code.

### Damaged incident records and complete inspection

The inspection response includes original owner, session, operation sequence,
budget, scope, incident timestamp and the complete recovery-attempt history.
It contains no checkout or recovery credentials. The operator's Lease details
shows the same retained ownership and attempt evidence after a restart.

A malformed or wrongly permissioned same-user regular marker is an explicit
`damaged-record` quarantine. Inspect its original mode, hash and preservation
path. A recovery request first copies the original bytes to a private durable
archive; it then atomically publishes a private replacement incident. No
mutation authority can be inferred from damaged metadata. Use an evidence-only
request and independent operator verification; the exact Task #14 adapter
still requires its separately verified original authorization and reservation.
Unsafe file types, foreign-owned files and unreadable or oversized markers
remain fail-closed rather than following or discarding an untrusted object.
Publication writes mode 0600, fsyncs the temporary file, renames it, and fsyncs
the containing directory. A failed publication cannot admit hardware.

Persistent native programming requires `--verify`, an affirmative completed
readback transcript, child drain and closed logs before pending-write state
is cleared. A failure or interruption in verification is quarantined even
if flash activity has stopped. Admission records the board/device selector,
payload digest and length, write/erase bounds and restoration policy before
any device access. For a bitstream the conservative bound is the configuration
partition; MFS1 uses the filesystem partition because allocation is determined
on-device. Live programming supplies the raw-write scope at its outermost
admission. An incompatible nested scope is rejected before execution. The
actual persistent programmer consumes a private digest-checked payload copy.
Qualification records retain the prior plan digest and retained plan path.
