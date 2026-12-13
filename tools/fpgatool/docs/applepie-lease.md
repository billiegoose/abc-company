# Headless lab FPGA checkout

The [headless broker](../../lab-broker/README.md) must be started in production
mode after the operator-controlled cutover. The operator authorizes checkout
using the broker CLI or the optional APPLEPIE GUI. APPLEPIE need not be running
for FPGA operations. Set `PGC_SESSION_ID` to the active PGC routing session
(not the T3 thread ID), or use `ANANA_LAB_CLIENT_ID` for a generic local client
and omit `--thread-id`. `PGC_SESSION_ID` takes precedence when both are set.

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
retain their existing explicit commands and options. Physical qualification requires explicit permission to load the bitstream and
separate permission for any persistent effects. The observation recorder does
not access hardware and needs no additional authorization.

## PGC adapter contract

FPGA commands use broker protocol v1 directly at
`~/.local/state/anana-lab-broker/broker.sock`. Only camera capture uses the protocol v3 socket at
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
allow the broker to reject stale tokens, including across broker restarts (not GUI restarts). The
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
| `qualify-physical` | Acquires the shared reservation for volatile configuration and automated board checks. Human observations are recorded separately with `qualify-observe`, which does not access hardware. |
| Build, simulation, software qualification and qualification evidence review | No board access or lease. |

This is a cooperative boundary for the supported workspace commands and shared
host backends. Direct third-party utilities and historical project-specific
bench scripts that open their own USB or serial connections are outside it.

The compatibility lock remains mandatory; it has not become a second lease authority. The compatibility lock is `~/.yardmaster/resources/abc-company/basys3.lock`.
Clients reserve it before requesting broker admission. Normal cleanup releases
it immediately. An abandoned operation and checkout are released automatically
when the executor PID exits, or 20 minutes after the admitted operation budget
expires. The compatibility lock follows the same rule. Older locks without a
usable PID expire by age. No operator recovery command is required.

Existing programmer deadlines, child cleanup, UART and USB closure, and flash
idle checks remain in place during ordinary execution. Expiry releases
ownership; it does not establish that independently surviving child processes
or hardware activity have stopped, or authorize persistent modifications.
