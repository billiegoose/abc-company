# APPLEPIE FPGA checkout

Launch APPLEPIE and have the operator select **AUTHORIZE**. Set
`PGC_SESSION_ID` in the environment of the FPGA command or local web server to
the active PGC routing session. This identifier is distinct from the T3 thread
ID.

```sh
export PGC_SESSION_ID=your-pgc-session
./fpga lease checkout --thread-id your-t3-thread --display-name 'Your thread'
./fpga lease status
./fpga lease check-in
```

If queued, repeat the same checkout command within 30 seconds to retain FIFO
position and claim the lease when available. Use `./fpga lease cancel` to leave
the queue. After a stale or retired checkout response, invoke checkout again
for a fresh request. Checkout does not run a programmer. The holder still
needs independent operator permission for any persistent effects. Configuration
flash programming, user-data writes, filesystem updates and index formatting
retain their existing explicit commands and options. Qualification still requires
its authorized plan, `--authorize-physical`, exact firmware review and separate
flash-register authorization where specified by that plan.

## PGC adapter contract

Use the protocol v3 socket at
`~/Library/Application Support/APPLEPIE/capture.sock`. The FPGA client stores
the current checkout at
`~/Library/Application Support/APPLEPIE/fpga-sessions/<sha256(session)>.json`,
where the filename uses lowercase hex of the SHA-256 of the UTF-8 session ID.
This location is shared by all worktrees for the Unix user. The directory is
0700 and the JSON file is 0600. Writes use atomic replacement and an exclusive
lock on the sibling `<sha256(session)>.lock`. The JSON object contains
`session` and, after a successful checkout, `lease_token`. A queued checkout
has `ticket` instead. Other fields are implementation details of the FPGA
client.

The adapter reads this file directly under the same Unix account, validates
owner, modes and embedded session, and supplies only that session and its
`lease_token` in the v3 capture request. Read it afresh for each capture and
allow the broker to reject stale tokens, including across app restarts. The
adapter should treat missing state or a ticket-only file as a missing lease.
It does not need to change state or allocate operation sequences for capture.
Keep tokens, tickets, raw broker replies and state-file contents out of
subprocess arguments, logs, model-visible results and screenshots.

## Command-path audit

| Entry point | Admission boundary |
| --- | --- |
| `load`, `program`, non-live `program-data` | `load_bitstream`, `program_bitstream`, and `run_data_programmer` all route through the bounded host programmer. |
| `run` | Builds first. Only the resulting volatile load takes admission. |
| `program-data --live` | `program_live_data` admits before opening the mailbox and holds through the XVC relay, programmer exit, device acknowledgement and mailbox close. The relay checks each connection against the launched programmer PID using macOS `/usr/sbin/lsof`. |
| `program-file`, legacy flash index migration, Flash Atlas | `Mailbox` admits before configuring USB and holds through the complete mailbox context, including JTAG SPI reads and writes. |
| Asgard `mise run fpga` | One admission covers the verified standalone data-flash write and FPGA reset. `--compile-only` stays lease-free. |
| Asgard standalone commissioning (`deploy.py`) | One admission covers the verified data write, UART observations, SRAM load, explicitly requested configuration flash and reset, and any permitted SRAM restoration. |
| Asgard Basys 3 UART replay | One bounded admission covers the optional volatile load, per-clock or burst replay, and UART closure. |
| Asgard Basys 3 diagnostics | Each physical memory or scalar-state diagnostic takes one bounded admission through UART closure. Scalar-state RTL-only checks remain lease-free. |
| Asgard live Basys 3 runner | One admission covers volatile loading and the UART session. The 600-second budget includes cleanup. |
| UART test stimulus (`scripts/send_uart.py`) and Raster UART fault capture (`fpga/debug.py`) | Admission precedes UART open and configuration. The sender bounds writes and drain with one worker. The capture bounds reads and restores terminal settings before closing. |
| Raster editor asset publication | A single admission surrounds device detection, mailbox access and any explicitly authorized cold restart. |
| `qualify-physical` | `qualification_physical.board_lease` takes the shared reservation for the authorized batch. In a camera batch, the programmer and Board captures use separate broker operations under the same checkout and compatibility lock. Shared physical adapters also guard direct use. |
| Build, simulation, software qualification and qualification evidence review | No board access or lease. |

This is a cooperative boundary for the supported workspace commands and shared
host backends. Direct third-party utilities and historical project-specific
bench scripts that open their own USB or serial connections are outside it.

The compatibility lock is `~/.yardmaster/resources/abc-company/basys3.lock`.
Clients reserve it before asking the broker to begin and reject an existing
reservation, even if it looks stale. Once admitted, a handoff drains the
current operation. Additional operations need new admission. Programmer
timeouts kill and reap the programmer group. An interrupted or
signal-terminated programmer leaves ownership unresolved when chip activity
cannot be confirmed.
The client tracks UART and Mailbox USB ownership from before open through
confirmed closure. An interrupted open with uncertain handle ownership requires
reconciliation.
The local work cutoff leaves a cleanup allowance inside the broker budget.
After an interrupted USER1 write, erase, or XVC upload, the client uses that
allowance to check the QSPI chip's write-in-progress bit before releasing the
flash grant. Uncertain cleanup blocks further hardware work in the admission.
A command error can still release admission after verified cleanup. In-flight
device work or an unconfirmed cleanup leaves ownership unresolved.

If admission or completion is ambiguous, the client retains the compatibility
lock and exits with an error. Before resuming, follow the APPLEPIE
[hardware recovery procedure](../../../apps/applepie/docs/hardware-recovery.md).
The operator needs to verify that the old client, its children and device
activity have stopped. Use the broker's restricted recovery and operator evidence review to retire the reservation and incident together. Never manually remove the interlock or controller fence.
