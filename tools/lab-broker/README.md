# Headless lab lease broker

This standalone Python service owns a cooperative exclusive lease for the
**combined Basys 3, board camera, and monitor camera** resource. Missing cameras
do not affect checkout. It contains no hardware drivers or camera capture code.
It requires Python 3.10+ and the standard library on macOS or Linux, without
Swift, AVFoundation, T3, PGC, Yardmaster, a display server, or a network listener.

Task #91 introduces this service in isolation. APPLEPIE and all current FPGA
clients still use their existing production authority and socket. Do not point
this service at that socket or use its staging leases to operate the board.

## Running and administration

From `tools/lab-broker`, the supported standalone commands are:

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
path lengths are limited, particularly on macOS. No login/startup service is
installed. Run in the foreground under a supervisor if needed after cutover.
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
| `checkout` | `client_id`, `display_name`, `checkout_id`, `checkout_epoch`; optional `ticket`, `t3` | `lease_token` if granted, otherwise renewable `ticket` |
| `refresh`, `cancel` | `client_id`, `ticket` | Renewal or cancellation of a queued request |
| `check_in` | `client_id`, `lease_token` | Drain/release request |
| `begin_operation` | `client_id`, `lease_token`, `sequence`, `budget_seconds`; optional `executor_pid` | `operation_token`, only after durable admission |
| `finish_operation` | `client_id`, `lease_token`, `operation_token` | Completion reported by the cooperative executor |

`client_id` is 1–128 ASCII letters, digits, `_ . : -`. `display_name` is nonempty,
at most 128 UTF-8 bytes, with no control, formatting, or surrogate characters.
Optional `t3` is exactly `{ "thread_id": "...", "display_name": "..." }`, with the
same identifier and display restrictions. Non-T3 clients need no T3 metadata or
PGC session. Every checkout ID, epoch, and token is a canonical lowercase UUID.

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
drained; the broker cannot verify that assertion. A future camera adapter must
use the same lease/operation admission as FPGA executors. Board and camera work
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
retention limit. Archive/retention management is a future operational concern.

## Planned coordinated cutover (next task)

1. Keep the existing production broker authoritative until all adapters are
   ready: FPGA admission, camera executor, and APPLEPIE's operator UI.
2. Under operator authorization, revoke new production work, drain executors,
   and inspect existing unresolved markers/reservations. Record actual hardware
   observations when required; a timeout or PID exit alone is insufficient.
3. Stop the Swift authority and ensure its launch mechanism cannot restart it.
   Preserve its recovery state/history. Do not run both brokers for the same lab.
4. Establish one shared private namespace, migrate any unresolved interlock
   explicitly (never reset it implicitly), and start the Python authority.
5. Switch all supported clients and the operator UI together. Obtain fresh
   authorization and test FIFO, camera/FPGA exclusion, drain, and restart before
   allowing ordinary hardware work. Keep rollback drain/stop-first as well.

No step of that cutover is performed by this change or its tests.

## Verification

```sh
cd tools/lab-broker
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
