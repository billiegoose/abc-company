# Headless lab lease broker

Repository location: `platform/lab_broker` (formerly `tools/lab-broker`). Existing service installations must update their working directory during an operator-controlled, drained upgrade. The production socket, state directory, credential namespace and authority fences are unchanged. Do not start a second authority to migrate the path.

This standalone Python service owns a cooperative exclusive lease for the
**combined Basys 3, board camera, and monitor camera** resource. Missing cameras
do not affect checkout. It contains no hardware drivers or camera capture code.
It requires Python 3.10+ and the standard library on macOS or Linux, without
Swift, AVFoundation, T3, PGC, Yardmaster, a display server, or a network listener.

Task #92 makes this service the sole production lease authority. APPLEPIE is
an optional operator interface and native camera executor; FPGA work does not
require the app, a camera, or a T3 session. Staging namespaces remain isolated
software fixtures and cannot be selected by maintained physical clients.

## Running and administration

From `platform/lab_broker`, the supported standalone commands are:

```sh
python3 -m lab_broker --help
python3 -m lab_broker --state-dir "$HOME/.local/state/anana-lab-broker-staging" serve
# In another terminal, with the same --state-dir:
python3 -m lab_broker status
python3 -m lab_broker authorize
python3 -m lab_broker history
python3 -m lab_broker revoke
```

The default directory is `$HOME/.local/state/anana-lab-broker-staging` on both
platforms. `--state-dir` selects the resource namespace and can be anywhere on a
local filesystem with working POSIX advisory locks, Unix sockets, SQLite
locking, and fsync. Do not use network filesystems. Use short paths: Unix socket
path lengths are limited, particularly on macOS. No login/startup service is installed automatically. See production service management below.
SIGINT/SIGTERM close the listener and remove its socket; an active operation's
interlock remains durable. SIGKILL may leave a stale socket; the next authority
removes it only after obtaining the namespace lock.

One canonical state directory must be configured for every adapter that shares
physical equipment. Its resolved path defines the namespace. Different state
directories are independent laboratories, **not** an alternate checkout path
for the same board. The permanent `authority.lock` inode is never unlinked.
An exclusive nonblocking `flock` spans startup, recovery, listening, and socket
teardown, so simultaneous starts for the same namespace cannot replace the
winner's socket or issue competing leases. Ancestor aliases resolve to the same
lock; a symlink at the namespace boundary itself is rejected.

The CLI deliberately exposes only administration and inspection. Client
checkout and bounded work use the protocol below. It prints no credentials.
Revoke cancels the queue and drains the current admitted operation before
releasing its owner. It neither kills executors nor establishes quiescence.

## Trust boundary and files

The namespace directory is created mode **0700**. `broker.sock`, `authority.lock`,
`admin.key`, `journal.sqlite3`, and SQLite sidecars are **0600**, owned by the
current UID. Existing unsafe modes, foreign owners, symlinks, unexpected file
types, and hard-linked regular files are rejected rather than silently repaired.
Paths are checked on startup, each handled request, and before transactions;
regular file opens use `O_NOFOLLOW`. The service creates files with umask 077.
Parent directories created for a custom path must still be protected according
to the host's ordinary account security policy.

`admin.key` contains a random 256-bit bearer credential for authorize/revoke.
The administrative CLI reads it privately and supplies it over the socket.
Ticket, checkout epoch, lease, and operation credentials use random UUIDs.
They are confined to protocol replies and the private live state, never the
activity journal's events. Do not publish the database: its **state** table
contains live credentials even though its **events** table does not.

This is an account-local cooperative boundary, not a sandbox against programs
running as the same UID, root, or direct USB/camera access. Such programs can
read the admin key or private database. Generic client IDs and optional T3
labels are supplied by cooperative clients; they are display/routing identity,
not independently authenticated claims about T3 membership. Persistent flash
changes and camera permissions still need their separate authorization. This
service does not grant either through `authorize`.

## Protocol version 1

Connect to `<state-dir>/broker.sock` with `AF_UNIX/SOCK_STREAM`. Send exactly one
UTF-8 JSON object followed by LF, up to **8192 bytes including LF**; read one JSON
reply followed by LF and close. No pipelining. Input and output each have a
two-second bound. Requests are serialized, and reconciliation also runs between
requests. Unknown commands, extra fields, invalid types, and malformed frames
are rejected. Every reply has `version: 1` and boolean `ok`; failures add `code`.
No request bodies or credentials are logged. This is a separate protocol, not
an implicit replacement for APPLEPIE protocol v3.

All requests include `version: 1` and `command`:

| Command | Additional fields | Result |
| --- | --- | --- |
| `status` | none | Authorization, `checkout_epoch`, generic owner and waiting identities, drain/unresolved/overdue flags, idle seconds remaining |
| `history` | none | Latest 100 credential-free events, newest first |
| `authorize`, `revoke` | `admin_token` | Explicit operator authorization or drain request |
| `authorize_shell` | `admin_token`, `shell` | Explicit terminal-specific grant while the lab is authorized |
| `register_app` | `admin_token`, `app_name`, `app_key` | Register a private 256-bit application credential (not lab authorization) |
| `list_apps` | `admin_token` | Application names and revoked flags only |
| `revoke_app` | `admin_token`, `app_name` | Cancel that application’s waiters and drain admitted work |
| `checkout` | `client_id`, `display_name`, `checkout_id`, `checkout_epoch`; optional `ticket`, `t3`, or terminal identity fields described below | `lease_token` if granted, otherwise renewable `ticket` |
| `refresh`, `cancel` | `client_id`, `ticket` | Renewal or cancellation of a queued request |
| `check_in` | `client_id`, `lease_token` | Drain/release request |
| `begin_operation` | `client_id`, `lease_token`, `sequence`, `budget_seconds`; optional `executor_pid` | `operation_token`, only after durable admission |
| `begin_capture` | `client_id`, `lease_token` | Fixed 20-second operation token and authoritative client display identity; no FPGA sequence consumed |
| `finish_operation` | `client_id`, `lease_token`, `operation_token` | Completion reported by the cooperative executor |

`client_id` is 1–128 ASCII letters, digits, `_ . : -`. `display_name` is nonempty,
at most 128 UTF-8 bytes, with no control, formatting, or surrogate characters.
Optional `t3` contains `thread_id` and `display_name`, and may also contain
`provider` (`codex` or `pgc`) and `environment_id`. Thread IDs preserve opaque
ASCII percent-encoded segments, up to 512 characters. Native Codex metadata
requires an environment ID and a matching `t3-codex:` SHA-256 routing ID
(see the [client contract](../fpgatool/docs/applepie-lease.md)). Non-T3 clients need no T3 metadata or
PGC session. Every checkout ID, epoch, and token is a canonical lowercase UUID.

Terminal clients reserve the `shell:` and `shell-command:` identity prefixes.
Their checkout includes `shell: {pid, birth}` and, for a one-off command,
`command_process: {pid, birth}`. The identifier must exactly match the relevant
process reference; T3 metadata is not allowed on this route. `birth` is derived
from Darwin's kernel process creation timestamp (microsecond resolution) or
Linux's boot ID and `/proc` start ticks. The service independently checks live
same-UID Bash/Zsh and terminal identity; a one-off executor must be a direct
child of the authorized shell. A separate admin-authorized shell grant is
mandatory. Status includes `authorized_shells` (process references, not tokens).
Grants do not survive restart, revocation, idle expiry or the shell's lifetime.
Unknown process identity fails admission closed without claiming that the
process has exited. Existing generic/PGC clients retain their protocol and
credentials; no generic identity becomes a terminal identity implicitly.

Reconciliation retires a departed shell's waiters and marks its owner for
release. It does not clear an active operation merely because the shell or
command identity vanished; the established executor-exit/deadline recovery
and completion paths govern that interlock. All terminal requests use the same
queue and lease authority. See the [terminal commands](../fpgatool/docs/applepie-lease.md#ordinary-bash-and-zsh-terminals).

Application clients reserve `app:<name>:<32 lowercase hex digits>` and include
`app_key` (64 lowercase hex digits) and `app_process: {pid, birth}` on checkout.
Names match `[a-z][a-z0-9-]{0,47}`. The broker verifies the credential digest and
live process identity and records only the application name/process reference
in the holder. Application identities cannot include T3 or terminal fields.
They use the common FIFO, are restricted to one FPGA operation (sequence 1),
and cannot admit camera captures. They omit `executor_pid` on admission so
worker death does not prematurely clear uncertain flash work. An unused
application checkout expires after 30 seconds; the normal operation deadline
plus grace governs unresolved work. Revocation drains admitted work and retires
queued checkouts; retired credential digests cannot be registered again.
Registration persists across broker restarts without restoring authorization.
Use the [operator registration CLI](../fpgatool/docs/applepie-lease.md#registered-local-applications)
for private key provisioning and removal.

Example checkout after reading `checkout_epoch` from status:

```json
{"version":1,"command":"checkout","client_id":"local-builder","display_name":"Raster build operator","checkout_id":"4c53e05b-5c84-4fbd-b332-8301a3a5c01a","checkout_epoch":"<epoch from status>"}
```

Clients must save their checkout ID before sending, retry the **same** request
after a lost reply, and retain the returned ticket/lease privately. Repeating
checkout renews a queued ticket without changing FIFO position. A retry can omit
a ticket if its first reply was lost; a supplied ticket must match. Display
identity remains the one recorded when the request first joined the queue.
Retired checkout IDs cannot reacquire ownership in the current epoch. Restart
changes the epoch, discards queues and credentials, and requires fresh operator
authorization and fresh checkout requests. A request using the old epoch fails.

Operation sequences are strictly increasing positive signed-64-bit integers
within a lease. Retrying the active sequence with the original budget and PID
returns its original token; changing either fails. Reusing a completed sequence
fails. A lost completion, check-in, or cancellation reply can be retried with
the original credentials, including after that checkout releases. Such receipts
cannot admit more work and expire at broker restart. Invalid/stale credentials
are never converted to fresh checkout or operation requests.

Executors must start a local monotonic budget **before sending admission**, use
that conservative deadline for their work and cleanup, and never begin work on
an error or missing admission reply. A retry after the deadline returns
`operation_overdue` with the original operation token solely for completion
reporting. `finish_operation` asserts that handles/children/device work have
drained; the broker cannot verify that assertion. The native camera adapter uses `begin_capture` and `finish_operation`. A lost camera admission reply is not retryable as the same operation; no capture starts and the interlock remains. Board and camera work
cannot overlap merely because they have separate transports.

## Policy, recovery, and durability

The policy preserves the Swift coordinator's FIFO queue, **30-second** ticket
liveness, **600-second** contested tenure, and **3600-second** idle authorization
timeout. Polling cannot renew tenure or authorization. An owner, active
operation, or live waiter keeps authorization active. Becoming empty starts a
fresh idle interval. Expired tickets are retired. Handoff due while a ticket
was live is recognized even if the next poll comes after that ticket expires.
Check-in/revocation and contested tenure drain the current operation; no second
operation is admitted while it is active. Budgets are integer **1–3600 seconds**.

Admission commits the operation's durable recovery interlock and activity event
in the **same SQLite transaction before returning a token**. Completion and
expiry remove that interlock transactionally with their events. SQLite uses
DELETE rollback journaling and `synchronous=EXTRA`; the directory and newly
created credential are fsynced. A failed transaction restores in-memory policy
and poisons the authority: the service exits rather than admitting work against
an uncertain commit. A restart reloads the durable transaction outcome. A
failed completion leaves the interlock available for recovery. Corrupt storage
fails closed; do not delete state to manufacture a clean checkout.

As in task #75 (`a28ed06`), an abandoned operation and its owner retire when the
supplied executor PID definitely no longer exists (`ESRCH`), or at its monotonic
deadline **plus 1200 seconds**. PID omission, reuse, or permission failure cannot
prove executor exit, so the deadline remains the fallback. No executor PID is
inferred from a short-lived socket connection. The service neither kills nor
restarts any hardware process. Expiry events explicitly record
`hardware_quiescence_verified: false`; ownership expiry is not hardware evidence.

Same-boot process restarts retain persisted monotonic deadlines, identified by
Linux's boot ID or macOS's kernel boot time. Authorization/queues/leases do not
survive, but an interrupted operation's interlock does. After a host reboot or
unknown boot identity, its full budget plus grace starts again at broker
startup and its old PID is ignored. This conservative delay avoids treating a
wall-clock jump as an elapsed deadline. Wall time is used for journal timestamps
only; running policy deadlines use the injected monotonic clock.

Events have independent stable UUID event IDs, UTC timestamps, resource ID,
generic client display identity, optional T3 labels, and lifecycle details.
Operation events share a public `operation_id` distinct from its secret token.
Retry receipts do not append duplicate checkout/admission/completion events.
Restart appends interruption/release events without rewriting original IDs.
The database retains the complete journal; the CLI's 100-row view is not a
retention limit. APPLEPIE uses `history_page` with an integer `after` cursor (0 initially), returning up to 50 events in ascending ordinal order, `next_cursor`, and `has_more`. This is additive to the old recent-history command; polling never renews tenure or grants access. Archive/retention management is a future operational concern. See the [migration closeout and operator guide](../../docs/engineering/lab-broker-migration-closeout.md).

## Production cutover and rollback (operator only)

From a stable checkout's `platform/lab_broker` directory:

1. Revoke the legacy APPLEPIE authority, drain its work, check for unresolved
   operations and verify the hardware is safe. Quit the old app and disable
   its automatic relaunch. Do not remove an unresolved marker or reservation
   to force cutover.
2. Run `python3 -m lab_broker --production cutover`. This requires exclusive
   access to the old permanent `capture.lock` and an absent Yardmaster board
   reservation. It creates a durable private **directory** named
   `operation-unresolved` in APPLEPIE's support directory. The old Swift
   authority treats this nonregular marker as an indefinite interlock. Never
   delete it manually. Both the headless service and new GUI require it and
   hold shared locks on the old lock inode; the GUI also takes an exclusive
   `capture-endpoint.lock`. No two GUI endpoints can bind simultaneously.
3. Start the service with `python3 -m lab_broker --production serve`. The
   canonical namespace is `~/.local/state/anana-lab-broker`; the staging
   override cannot select that path. The compatibility reservation is retained
   for all maintained FPGA operations. The service also refuses startup over
   an existing compatibility reservation. Reconcile stale reservations before
   retrying; do not force-delete them. Restart preserves durable interrupted
   operation recovery and requires fresh authorization.
4. In another terminal run `python3 -m lab_broker --production status`, then
   explicitly `authorize` when ready. `history` and `revoke` use the same
   prefix. The optional new GUI offers the same authorization controls. Use
   the maintained `./fpga lease` client; see its [checkout instructions](../fpgatool/docs/applepie-lease.md).
5. PGC camera users require the v3 camera client (existing PGC task #39 branch,
   commits `c35e9d5` and `9441e20`; integration into PGC main is a separate
   deployment prerequisite). The v2 client cannot capture. Install the newly
   built native APPLEPIE app for photos only, retaining its signing identity.

To roll back, revoke and drain, check status, stop the supervisor/service and
quit the new GUI (including all active request handlers). Run
`python3 -m lab_broker --production rollback`. It requires exclusive legacy
and production namespace locks, an absent compatibility reservation and no
persisted authorization, owner, queue or operation. Only then does it remove
the directory fence. A restarted headless service refuses to start without
it. Re-enable the old app and matching old FPGA clients only after successful
rollback. If a service stopped while authorized, restart and revoke before
rollback; if unresolved work exists, reconcile before attempting rollback.
The fence persists across process death and host reboot. The old regular
operation marker, credentials and history are not overwritten by cutover.

### Service management

Foreground operation is sufficient: start with `serve`, inspect with `status`,
revoke/drain before stopping with Ctrl-C or SIGTERM. Closing the GUI is not a
service stop and does not revoke a checkout. A supervised restart starts a
new broker epoch, not a new GUI-owned lease.

For unattended operation use an ordinary per-user supervisor. Substitute
absolute paths to a stable installed checkout and Python 3.10+ interpreter;
never point a service at a disposable agent worktree. Do not enable either
example until the explicit cutover succeeds.

macOS: create `~/Library/LaunchAgents/com.ananabanana.lab-broker.plist` with:

```xml
<?xml version="1.0" encoding="UTF-8"?>
<!DOCTYPE plist PUBLIC "-//Apple//DTD PLIST 1.0//EN" "http://www.apple.com/DTDs/PropertyList-1.0.dtd">
<plist version="1.0"><dict>
<key>Label</key><string>com.ananabanana.lab-broker</string>
<key>ProgramArguments</key><array>
<string>/absolute/path/to/python3</string><string>-m</string>
<string>lab_broker</string><string>--production</string><string>serve</string>
</array>
<key>WorkingDirectory</key><string>/absolute/path/to/abc-company/platform/lab_broker</string>
<key>RunAtLoad</key><true/>
<key>KeepAlive</key><true/>
<key>ThrottleInterval</key><integer>10</integer>
</dict></plist>
```

Start with `launchctl bootstrap gui/$(id -u) ~/Library/LaunchAgents/com.ananabanana.lab-broker.plist`.
Inspect with `launchctl print gui/$(id -u)/com.ananabanana.lab-broker` and broker
`status`. After revoke/drain, stop with
`launchctl bootout gui/$(id -u)/com.ananabanana.lab-broker` and remove or disable
the plist before rollback. This login agent does not need camera permission.

Linux: create `~/.config/systemd/user/anana-lab-broker.service`:

```ini
[Unit]
Description=ANANA headless lab broker
[Service]
WorkingDirectory=/absolute/path/to/abc-company/platform/lab_broker
ExecStart=/absolute/path/to/python3 -m lab_broker --production serve
Restart=on-failure
RestartSec=10
UMask=0077
[Install]
WantedBy=default.target
```

Run `systemctl --user daemon-reload`, then `systemctl --user enable --now anana-lab-broker`.
Inspect with `systemctl --user status anana-lab-broker` and broker `status`.
After revoke/drain, stop with `systemctl --user disable --now anana-lab-broker`.
If service lifetime must extend past login, configure user lingering separately
with the system administrator. Linux has no native APPLEPIE camera endpoint;
FPGA admission still works without one. Supervisor examples are instructions,
not installed or exercised on the live machine by this task.

## Verification

```sh
cd platform/lab_broker
python3 -m unittest discover -s tests -v
```

Tests use injected monotonic/wall clocks and temporary state directories. They
exercise clock boundaries, FIFO, credential and sequence rejection, retries,
SQLite rollback and ambiguous commits, interrupted operations, fresh-epoch
restart, reboot recovery, simultaneous starts, private files, and CLI/socket
framing. They require no equipment, environment credentials, or external
packages. On 2026-12-11 the suite passed on macOS (Python 3.14.8) and the existing
Linux Podman VM (Python 3.13.2). These are software checks, not physical-board
qualification.

### Board activity protocol

Maintained executors record typed `board_activity` events in the existing
transactional journal. `begin_activity` and `end_activity` both require the
current `client_id`, `lease_token`, `operation_token`, and a caller-generated
canonical UUID `activity_id`. Camera operations cannot report these events.

`begin_activity` additionally requires `kind` and `filename` and permits only
`source_basename` and `artifact_sha256` as optional metadata. The broker derives
the destination and board and copies the admitted holder's identity. No
caller-supplied client metadata, timestamps, evidence text, raw bytes or argv
are accepted. `end_activity` additionally requires `outcome` and an enumerated
`evidence` appropriate for the declared kind. Both requests are acknowledged
only after their journal transaction commits. Repeating an identical in-flight
begin or terminal outcome is idempotent; conflicting reports are rejected.
Once the operation is retired, stale credentials cannot admit or complete
another action. On restart, expiration or finish, unfinished attempts receive
an uncertain terminal event, never an inferred success. Activity IDs correlate
attempt and outcome; event IDs identify individual rows.

The [maintained client contract](../fpgatool/docs/applepie-lease.md#durable-programming-history)
describes supported kinds, verification evidence, read-only history and the
cooperative coverage boundary. The service does not independently observe USB
transactions or authenticate hardware evidence beyond the admitted client.
