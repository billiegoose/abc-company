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

## Ordinary Bash and Zsh terminals

No T3 thread, PGC session, or synthetic agent ID is needed. Start and authorize
the headless broker as described above, then, from your interactive terminal:

```sh
./fpga lease authorize-shell
# Type AUTHORIZE SHELL at the prompt.
./fpga lease status
./fpga load build/basys3/blink/blink.bit  # substitute your actual artifact
```

The separate operator grant authorizes this particular foreground terminal
shell, not every process lacking an agent ID. It uses the broker's existing
private administrative credential and requires explicit typed confirmation.
The broker checks the live shell's UID, controlling terminal, Bash/Zsh process
identity, PID and creation time. The grant expires with that shell, broker
restart, operator revocation, or the broker's ordinary idle authorization
expiry. A replacement process with the same PID does not inherit the grant.

For a sequence of commands, explicitly retain the checkout:

```sh
./fpga lease checkout --shell
./fpga lease status
# Run the authorized hardware commands, including from other worktrees.
./fpga lease check-in
```

Repeat a queued explicit checkout within 30 seconds, or use `lease cancel`.
Without an explicit checkout, the interactive `load`, `run` (after compilation),
`program`, `program-data` and `program-file` commands obtain a short-lived
checkout, renew their FIFO ticket while waiting, and check in after the bounded
operation/reservation unwinds. Ctrl-C cancels a queued one-off request. Flash
commands and their existing scope options remain explicit; authorization to
use a terminal is not blanket permission for persistent changes. Inspect the
actual artifact and requested effect before invoking those commands.

Direct foreground invocations from the authorized shell are supported;
noninteractive scripts, redirected terminals, background jobs, and unknown
automation do not inherit implicit operator access. Maintained clients invoked
outside these CLI entrypoints still require an explicit checkout. If either
`PGC_SESSION_ID` or `ANANA_LAB_CLIENT_ID` is present, the agent route is selected
(PGC takes precedence), including when the identity is invalid or stale. There
is no retry through the terminal route after agent denial. Do not unset agent
identity to circumvent admission. Shell status reports the grant, checkout and
queue separately without exposing credentials.

All clients share the same FIFO, contested tenure, compatibility reservation,
and durable operation interlock. Shell exit retires its queued requests or
marks its checkout for release; active work drains before another checkout
can proceed. Executor loss and deadline-plus-grace recovery retain the existing
policy and do not establish physical quiescence. A failed/ambiguous request
never starts hardware work; after a stale explicit checkout, check in/cancel
or repeat checkout as appropriate and obtain fresh authorization if needed.
Do not remove the broker database, compatibility lock, or cutover fence to
force access.

This is a cooperative same-UID boundary, not authentication of a human against
malicious local code. A process with access to the account's private admin key
can impersonate the operator. A TTY, shell PID, or missing PGC variable alone
is deliberately insufficient. Build, test and simulation do not consult shell
authorization, broker state or hardware credentials.

## Registered local applications

For noninteractive hardware services, an operator registers a distinct application
from a foreground Bash/Zsh terminal (not an agent or a web request):

```sh
./fpga lease register-app raster-engine
./fpga lease register-app flash-atlas
./fpga lease list-apps
./fpga lease revoke-app raster-engine
```

Registration and revocation require typed confirmation. Registration generates a
256-bit random passkey, never prints it, and stores it in a mode-0600 file under
`fpga-applications` in APPLEPIE's private application-data directory
(`~/Library/Application Support/APPLEPIE` on macOS, `~/.local/state/anana-applepie`
on Linux). The broker stores only its SHA-256 digest and retired digests in its
private database. Neither the credential nor its digest is exposed through
status, history, application lists, browser payloads, URLs, argv or logs.
Registration survives broker restart; general lab authorization does not.
Revoke drains already admitted work, cancels queued requests and prevents new
admission. Registering again creates a new credential; old passkeys stay invalid.
If a reply or local cleanup is interrupted, repeat the confirmed operator action.
New keys are written to a private temporary file, fsynced and atomically
published before registration. A malformed leftover key for an unregistered
or revoked application is replaced after confirmation. If the broker still
records an active registration but the local key is missing or damaged,
explicitly revoke it before registering again; registration never silently
rotates an active key.

The maintained Raster Engine and Flash Atlas server entrypoints select their
fixed application names server-side. They need no T3, PGC or shell checkout.
Each hardware transaction obtains a fresh process-bound checkout in the same
FIFO as shells and agents, admits at most one bounded FPGA operation, and
checks in after cleanup. If busy, the server cancels its ticket and reports
contention; it does not retry around another client's reservation. An uncertain
operation retains the durable interlock through its deadline and stale grace
rather than interpreting a dead worker as hardware quiescence. Inspect broker
status and the board before retrying an unresolved operation. Registration
alone neither authorizes the lab nor permits arbitrary persistent flash changes.
These are account-local cooperative credentials, not a sandbox from other
programs running as the same OS user.

Asgard's maintained board tools are foreground operator/agent utilities, not
registered web services. Use an explicitly authorized shell checkout and invoke
Python directly from that shell for hardware runs (not a detached `mise`/`uv`
child), or use the existing agent checkout path. Compile-only and RTL-only
work remains lease-free. Do not give Asgard another application's credential.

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
| `program-file`, legacy flash index migration, registered Flash Atlas | `Mailbox` admits before configuring USB and holds through the complete mailbox context, including JTAG SPI reads and writes. |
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
