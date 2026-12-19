# Headless lab FPGA checkout

The [headless broker](../../../platform/lab_broker/README.md) must be started in production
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

## Native Codex in T3 Code

Native Codex uses the same agent checkout, queue, lease credentials, operation
admission and camera adapter as PGC. Do not use a human terminal authorization
or invent a PGC session ID. T3 injects `T3CODE_THREAD_ID` into Codex command
shells; the client verifies it using `t3 thread show --json --messages 0` and
checks the reported provider and environment/thread link. A missing, invalid,
contradictory or unavailable identity fails closed. Use the installed T3 CLI
(`T3CODE_CLI_PATH`, PATH, or the installed `~/.t3/bin/t3` shim).

After explicit operator authorization, run these commands in the native T3 thread:

```sh
./fpga lease checkout
./fpga lease status
# Only after separate operator permission for the requested camera:
./fpga capture board
./fpga capture monitor
./fpga lease check-in
```

A successful capture prints an absolute JPEG path. Use Codex's native
`view_image` tool on that path promptly (APPLEPIE clears JPEGs older than ten minutes on the next successful capture). The command verifies role, private file ownership and mode, bounded
size and SHA-256; it never opens a camera itself. APPLEPIE's per-camera allowlist,
macOS Camera permission, and the broker's 20-second capture admission remain
mandatory. A photo does not authorize programming or establish temporal behavior.

The stable native routing ID is `t3-codex:` followed by SHA-256 of the actual T3
environment ID, a NUL byte, and the exact T3 thread ID, including any percent
characters. It is not a secret or a credential. Random checkout IDs, tickets
and lease tokens use the existing private atomic credential store. Renaming or
continuing the thread does not create a new identity; a different environment
or thread does. A provider change is not an implicit transfer of a lease.
No external T3 or PGC source changes are required for this client. This is a cooperative
same-account boundary, not protection against malicious same-UID programs.

PGC keeps its existing routing session and credential filename. When T3
supplies its thread ID, the client verifies the matching PGC thread and records
provider/environment metadata; legacy PGC sessions without that variable retain
the explicit `--thread-id` and `--display-name` workflow. Neither agent may
select a reserved native or shell client ID through a generic override.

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
outside these CLI entrypoints still require an explicit checkout. If a native T3, PGC, generic lab client, or recognizable agent context is
present, agent identity resolution takes precedence, including when the
identity is invalid or stale. There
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
using **Applications** in the native APPLEPIE checkout bar. Enter its ID and
confirm registration, or select a registered identity and confirm revocation.
The native interface works without Camera permission or a terminal. IDs use
1–48 lowercase ASCII letters, digits or hyphens, starting with a letter.
Alternatively, use a foreground Bash/Zsh terminal (not an agent or a web request):

```sh
./fpga lease register-app raster-engine
./fpga lease register-app flash-atlas
./fpga lease list-apps
./fpga lease revoke-app raster-engine
```

Registration and revocation require explicit confirmation (a native dialog or
typed CLI confirmation). Both paths share the same credential files and lock. Registration generates a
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
Application identity is mutually exclusive with native T3, PGC and generic
agent identity. Mixed or malformed agent context fails closed; application
checkouts cannot authorize terminals or capture cameras with `./fpga capture`.
Launch registered services independently of agent command environments; do not
inherit PGC, native T3/Codex, or generic lab-client identity variables. The
application launchers do not strip conflicting identity to bypass this check.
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
| `anana` read-only CLI | Explicit existing checkout; one bounded `applepie.operation` covers resident ANJ1 USER2 and confirmed disconnect/USB cleanup. No raw-SPI fallback. See [ANANA CLI](../../../projects/anana-i/CLI.md). |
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

## Durable programming history

Run `./fpga lease history` without a checkout, T3 identity, or APPLEPIE. It
returns the latest 100 events, newest first, from the same durable SQLite
journal as the headless broker's `history` command. The database retains older
events; this inspection command is a bounded recent-history view. APPLEPIE reads the complete journal in pages, alongside its preserved legacy checkout and photograph metadata. See the [operator guide and compatibility audit](../../../docs/engineering/lab-broker-migration-closeout.md).

A `board_activity` event has a UTC timestamp, board and resource, authoritative
lease client identity (including validated optional T3 metadata), public
operation and activity UUIDs, unique event UUID, activity kind, destination,
filename, optional source basename and SHA-256, outcome, and evidence label.
Each activity has an `attempted` event before mutation and a terminal event
(`successful`, `failed`, `uncertain`, or `no_op`). Only successful events with
the appropriate evidence count as verified programming. An unsuccessful event
does not imply that the previous SRAM or flash contents are intact.

| Activity | Success evidence |
| --- | --- |
| `configuration_sram` | Programmer exits successfully and reports unambiguous ISC_DONE and DONE flags |
| `configuration_flash` | Explicit programmer verification finishes readback without reported errors |
| `raw_flash` | Programmer readback or qualification's independent full-array comparison |
| `file_upload` | Verified blob and committed MFS record (`content_commit`), or verified existing blob and new index record (`index_commit`) |
| `filesystem_format` | Entire formatted index sector matches expected header and erased bytes |
| `runtime_activation` | Runtime acknowledges the expected reload generation or qualified cold boot ready state |

File events use the stored logical name rather than the local source filename.
An unchanged file is `no_op` with `already_current`, not another verified write.
Alias creation and legacy registration are index-only commits. Publication and
activation are separate: a committed font or scene remains recorded if its
subsequent reload or cold boot fails. Qualification's explicit temporary bridge
loads and scratch save/restoration are recorded separately. An implicit bridge
inside openFPGALoader's flash command is part of that flash operation, not an
independently verified SRAM artifact. Direct reset commands do not by themselves
prove a new upload or configuration load.

Maintained programming paths: `load`, `run`, `program`, live and non-live
`program-data`, `program-file`, legacy MFS registration, Raster coordinated
font/scene publication, Asgard runners/deployment, and physical qualification
(including the independent flash-write bridge). Read-only inspection, simulation,
planning overlays and compilation do not emit programming activities.

Lost replies retry the same request and activity ID, not the hardware mutation.
An interrupted or abandoned attempt is marked uncertain when the broker
reconciles expiry, restart, or operation finish. A missing journal admission
prevents the hardware action. An ambiguous journal completion retains the
existing recovery interlock, while hardware cleanup still runs. Do not interpret
`finish_operation` as verification. The journal is cooperative, not USB bus
surveillance: uninstrumented third-party programmers and autonomous firmware
outside a reviewed host workflow are not automatically observed. The broker does
not receive asset contents, arbitrary command lines, source paths, or credentials
in activity events. Journal reporting does not replace flash authorization.
