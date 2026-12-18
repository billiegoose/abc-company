# APPLEPIE/headless broker audit

Exact production-source revision: **dd215a8a5b7479ab347dd984da4661e7d4e89cb7**.
`audit-source.json` pins broker sources/tests, APPLEPIE sources and the cited
contracts by SHA-256. Pins include surrounding files for change detection; the
review concentrates on the boundaries below. No production files were modified.
The current headless broker is authoritative; APPLEPIE is its operator UI and
native camera endpoint. This is a source audit plus isolated tests, not a proof
that the Python/Swift implementation refines Lean or that physical work is safe.

## Identity, authority and resource mapping

All source references below refer to the exact revision above. Paths are rooted
at the repository. Python broker lines are in
`platform/lab_broker/lab_broker/broker.py` unless another path is shown.

| Actual role/entity | Generic mapping and evidence |
| --- | --- |
| Operator CLI/APPLEPIE UI | Trusted root administrative ingress using private 256-bit `admin.key`; `validate`:232–245 checks the bearer credential. `authorize`, `revoke`, `authorize_shell`, registration commands are separate administrative operations. Root is not authenticated as a human against malicious same-UID code. |
| PGC/generic agent | Principal from cooperative routing/client ID plus private ticket/lease credentials; checkout:477–534. Client/T3 labels are not independently attested. PGC session identifies a cooperative caller, not hardware-rooted identity. |
| Native Codex | Client verifies injected T3 identity through T3 CLI; broker checks provider/environment/thread routing digest at validate:277–288. That digest is public routing consistency, not authentication. Maintained client: `platform/fpgatool/applepie.py`; contract: `platform/fpgatool/docs/applepie-lease.md`:27–67. |
| Shell/one-off command | Principal incarnation corresponds to PID+birth timestamp (Darwin) or PID+boot/start ticks (Linux). `process.py`:36–98 checks same UID and Bash/Zsh terminal identity; checkout checks direct child for one-off commands. Separate operator shell grant:369–376; live identity checked at begin:543–547. Unknown process query does not prove death. |
| Registered application | Authenticated application-name/credential incarnation plus process reference; SHA-256 credential digest checked at checkout:481–488. Registration:344–368; retired key digests cannot re-register. Same UID can read private keys, so this is an account-local cooperative boundary. Registration survives restart; lab authorization does not. |
| Executor | Separate admitted-operation participant; optional raw PID at begin:536–573. PID is not the checkout principal or hardware evidence. Application operations omit executor PID and use sequence 1; one operation/checkout; no camera admission. |
| Combined lab | Named exclusive resource `basys3-and-cameras`; one owner and one active operation. Permission, queue ticket, lease and operation token are distinct states. Public operation/activity UUIDs are observation/correlation IDs, not credentials. |
| Board/camera roles | Board access is a domain action; board/monitor are independent camera role selectors enforced by the native endpoint. Missing cameras do not prevent FPGA checkout. The combined lease serializes admitted board/camera work. |
| Flash logical name | Named resource in a flash/filesystem service, not the source host filename. Same name can be rebound. The broker journals labels; it does not implement filesystem authority or validate flash write scope. |
| Bitstream/blob/JPEG | Immutable artifact/object only when trusted bytes/provenance establish identity; SHA-256 is a concrete check under a collision/trusted-source assumption. Captures have generated names, byte count, dimensions and hash; names may expire while history survives. Possessing a filename or hash is not a generic grant. |
| History | Observation of lifecycle/effect reports; `history` and `history_page` are credential-free account-local reads, not a conditional subscription implementation. No model claim that current production history uses core subscription grants. |

The admin key and live state database are mode 0600 under 0700 state directory.
`storage.py`:11–82 checks owner, type, links and modes, uses O_NOFOLLOW, and holds
a permanent-inode exclusive namespace flock. Same UID/root and unsupported
third-party direct USB/camera paths remain outside this boundary. No credentials
or live namespace were read for this audit; temporary fixture keys are disposable.

## Actual commands and lifecycle

| Command/transition | Actual behavior and model mapping |
| --- | --- |
| `status`, `history`, `history_page` | Read bounded projections of status/events; reconciliation may expire state. Polling does not renew authorization or tenure. Stable event IDs and ordinal cursors are distinct from wall time (`storage.py`:102–114). |
| `authorize`, `revoke` | Operator permission for checkout, independent of persistent modifications or camera consent. Revoke clears queue/shell grants, marks owner releasing, drains admitted work (377–387). Lean `revokeAuthorization`; not a retrospective cancellation of admitted physical subeffects. |
| `register_app`, `list_apps`, `revoke_app` | Credential registration independent of checkout authorization; revoke retires matching waiters and marks owner releasing. Old key digests remain revoked. Lean application registry plus generic grant removal; secret verification is an ingress assumption. |
| `authorize_shell` | Requires lab authorization and live independently inspected shell. Grant expires on revocation, idle expiration, restart or shell lifetime; not inherited through missing agent metadata. Lean `authorizeShell` with trusted ingress evidence. |
| `checkout` | Fresh epoch/checkout ID; FIFO join and head claim serialized in one request. Existing request retry retains position/identity and returns same credentials. Stale/retired IDs never become new work. Lean splits join/claim to expose the FIFO rule. |
| `refresh`, `cancel` | Ticket liveness is 30 seconds; refresh changes expiry without reordering. Cancellation retires exact ticket; matching lost-reply receipts are idempotent (390–405). Lean models queue/expiration/cancel, not receipt transport. |
| Contested tenure | 600 seconds from checkout; polling cannot extend it. `reconcile`:175–186 checks pre-expiration `last_expiry > tenure_end` **only when no operation is active**. With active work, waiters can expire without latching a future handoff obligation; if all expire before completion, the current owner can start another operation. Lean `advance` reproduces both branches. |
| Idle authorization | 3600 continuous empty seconds; owner, active operation or live queue prevents expiry. Becoming empty starts an interval; delayed waiter expiration uses last expiration time. Status is not activity (187–196). Lean proves empty idle expiration and traces boundaries. |
| App unused checkout | At/after 30 seconds from checkout, releases whenever no operation is active, including after a completed operation; app process lifetime also matters (158–160). App admission requires live process and current registration (538–542). |
| `begin_operation` | Durable admission, strictly increasing sequence, bounded 1–3600s budget. Retry of the active same sequence with same PID/budget returns original token; no second admission. Application: sequence=1, no PID, no camera. Lean `start` calls generic `Execution.beginOperation`. |
| `begin_capture` | Same global active-operation interlock, fixed 20s, no FPGA sequence. Lost reply cannot start a capture or be retried as the same admission. Registered apps denied. |
| Camera execution | `HeadlessBrokerClient.swift`:173–203 starts conservative budget **before** admission; calls native capture only with a successful reply; completes after drain. `LabModel.swift`:238–270 checks role/allowlist, connection, TCC and capture busy. TCC is independent of broker authorization. Manual operator previews/photos intentionally bypass agent checkout. |
| `finish_operation`, `check_in` | Matching tokens; completion is a cooperative assertion of drained handles/children/devices (421–428), not physical verification or proof of a write. Check-in marks releasing and retains active operation. Lean requires trusted adapter quiescence evidence; current same-UID executor assertion is a weaker realization. |
| Client/shell/app death | Shell/process reference failure retires waiters/marks owner releasing; unknown query is not exit. Active operation is not cleared solely by *holder* death (158–173). A supplied **executor** PID ESRCH does clear it, which is the safety gap below. |
| Restart/reboot | Constructor:84–111 changes epoch, clears auth/owner/queue/receipts/shell grants, preserves app registration and durable operation. Same boot retains monotonic deadline. Changed/unknown boot restarts full budget+1200s and ignores old PID. Neither delay establishes physical quiescence. |
| Persistence/error | `storage.py`:88–100 commits state+events together before reply, SQLite DELETE journal + synchronous EXTRA. `handle`:198–230 rolls back memory and poisons authority on ambiguous/failed commit; restart reloads durable truth. These are implementation assumptions, not a Lean persistence proof. |
| Compatibility exclusion | `production.py`:31–81 shared permanent legacy lock, durable directory fence, transition reservation and production authority lock prevent supported legacy/new authority overlap. Camera endpoint also takes exclusive endpoint lock (`LocalCaptureSocket.swift`:48–131). External lock holders/direct USB remain cooperative exclusions. |

## Journal effects: never infer a write from an attempt

`begin_activity`/`end_activity`, activity:434–475, derive actor/resource/destination
from admitted state. Events commit transactionally; conflicting retries fail.
Token secrets are excluded from event rows, though the live state table is secret.
Only trusted cooperative executors report effects; the broker does not observe USB.

| Recorded outcome/evidence | Observable meaning; Lean outcome |
| --- | --- |
| `attempted` + `client_intent` | Intent durably recorded before action. No write or successful command inferred; `attempted`. |
| `successful` + `content_commit` | Verified blob and committed MFS record reported; publication, not runtime activation; `committed`. |
| `successful` + `index_commit` | Index-only alias/legacy registration reported; metadata mutation, not another content write; `committed`. |
| `successful` + `fpga_done` | Programmer success plus DONE flags reported for SRAM configuration; `verified` under executor/evidence trust. |
| `successful` + readback/index-readback | Corresponding flash/format verification reported; `verified`, limited to that evidence. |
| `successful` + `generation_ack` / `boot_ready` | Runtime activation reported independently of publication; `verified`. |
| `no_op` + `already_current` | Existing logical file already current; no new write inferred; `noOp`. |
| `failed` + `rejected_or_failed` | Failure report; previous state may already have changed; `failed`. |
| `uncertain`, interrupted, finish without outcome | Incomplete evidence, not success or rollback. `close_activities` supplies uncertain terminals on expiry/restart/finish; `uncertain`. |

Capture success means a JPEG was produced and hashed by APPLEPIE, not proof of
board timing or camera cleanup independently of the native adapter. APPLEPIE
history pairs public operation+activity IDs, not filenames/actors/wall timestamps;
`BrokerHistory.swift` and README:98–115 describe the projection. Publication,
activation, attempted configuration and no-op events must remain distinct.

## Discrepancies and proposed improvements (no production policy change)

1. **Unsafe reassignment after executor exit or timeout.** `reconcile`:167–174
   clears operation and owner on executor ESRCH or deadline+1200s, explicitly
   journaling `hardware_quiescence_verified=False`. Checkout/admission can then
   succeed for another client. A dead parent can leave descendants/device activity;
   an elapsed budget is not a physical fence. This conflicts with general safe
   reassignment. Lean `currentExpiryProjection` deliberately reproduces it;
   `Execution` retains the interlock. Both counterexamples are reproduced against
   the real broker in `test_applepie_audit.py`. Applications omit executor PID but
   still reach the timeout path. Compatibility reservation age/PID release follows
   the same weaker policy (`applepie-lease.md`:239–249); it does not close the gap.
   Proposed: preserve an explicit unresolved/quarantined state until reviewed
   trusted cleanup, external fencing or operator reconciliation. Scope/budget and
   recovery UX need a separate approved production task.
2. **Completion is an assertion, not enforcement.** `finish_operation` verifies
   credential ownership but cannot verify descendants/USB/camera quiescence.
   Strengthen trusted executor boundaries, cancellation/drain attestations and
   fencing, or state the cooperative assumption without claiming strong isolation.
3. **Authority is account-local.** Same-UID bearer-key access and cooperative T3
   labels are not hardware-attested principals. Keep these realization assumptions
   explicit; stronger OS/hardware ingress is future work, not a claim of this paper.
4. **Persistent effects are not operation-specific broker grants.** Current
   admission has sequence/budget, not a broker-checked persistent write plan/scope.
   Flash authorization is enforced by reviewed CLI/workflow safeguards and operator
   instructions. A future domain adapter should bind effect classes and exact
   scopes without mistaking generic checkout permission for blanket flash consent.
5. **Manual camera activity is outside combined automation exclusion.** Operator
   previews/photos may proceed without an agent lease; an existing preview can
   supply an automated frame and stay running. This is intentional current policy,
   not proof that all camera use is exclusively reserved. The model's exclusive
   lane covers admitted automation, not the physical camera's entire lifetime.
6. **Bounded model vs growing implementation history.** Current waiters,
   registration/receipt/tombstone lists and complete SQLite journal have no model-
   style fixed provisioning. The adapter uses 8 waiters and a finite reservation
   horizon for fixtures; production agent/shell checkouts have no fixed absolute
   horizon. Those are explicit abstractions, not discovered production limits.
   Finite profile sizing, retention and exhaustion policy require later design.

7. **Contested handoff intent is not latched during active work.** With admission
   at t=0 (budget 1000), a waiter at t=590 (expires t=620), and reconciliation at
   t=620 while the operation remains active, production removes the waiter and
   retains `releasing=false`. After completion it retains the owner and permits
   sequence 2. With no operation active at the delayed poll, it does recognize the
   pre-expiration waiter and releases the owner. The new isolated implementation
   fixture and Lean traces cover both branches; the adapter's
   `active_operation_does_not_latch_handoff` theorem captures the active branch.
   Remembering that contention should force a later yield would be a **stronger
   proposed policy**, requiring an explicit production change. The earlier
   adapter incorrectly latched that obligation while claiming source fidelity;
   this revision removes the latch. No production policy was changed.

The current implementation deliberately favors eventual cooperative cleanup;
the accepted general semantics requires stronger evidence before unsafe
reassignment. This work does not change that tradeoff in production.

## What the executable adapter covers and omits

`ApplePie.lean` instantiates the generic kernel, never a second authority theory.
It covers registration vs authorization, agent/shell/application eligibility,
FIFO order/renewal/cancel/expiry, contested tenure with and without active work, idle/unused-app expiration,
operation serialization, registration and lab revocation, independent camera
conditions, completion, abandonment, death, uncertainty and restart. Generic
proofs supply admission/lease/retirement/replay properties. Named adapter proofs
cover no FIFO bypass, renewal order, idle expiry, app/camera restrictions,
revocation and restart interlock preservation. Traces exercise the combinations.

Abstractions: trusted ingress booleans replace credential/hash/process APIs;
integer time replaces monotonic fractions; one lab resource replaces board and
camera role adapters; operation IDs replace private token+public UUID pairs;
finite reservation horizon and queue profile restrict fixtures. `Client` is the
latest trusted ingress evidence, not a stored client assertion. Refreshing death
knowledge is an environment update; it cannot establish quiescence.

The adapter is a **partial case-study model**, not a verified extraction of the
Python/Swift program. It omits wire framing, lost-reply receipt tables, process
inspection internals, durable transactions, byte encoding, TCC internals and UI.
Existing isolated tests cover those production mechanisms. No proof transfers
the strict safe-reassignment theorem to the current implementation. The
counterexample prevents such a transfer until the mismatch is resolved.
