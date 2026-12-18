# General ANANA authority semantics (research model 1)

Normative within this model. This is an executable mathematical specification,
not a wire ABI or a claim of production/hardware verification. APPLEPIE is the
primary case study; it does not define the vocabulary of the generic kernel.

## Entities and trusted interfaces

| Entity | Meaning |
| --- | --- |
| `Principal(application, incarnation)` | Authenticated subject instance. Ingress injects it; request fields cannot choose it. Only one live incarnation per application in a reachable domain. |
| `Service(id)` | Abstract operation namespace. Rights are service-defined natural-number operation labels. Dispatch, not a caller, assigns the required action to an effect. |
| `Name(service, key)` | Resource identity across absence, deletion and recreation. Bindings may change; the identity does not. |
| `Object(id)` | Opaque identity in a trusted immutable catalog. A fixed `Catalog(Value)` function maps an identity to exactly one immutable value; `resolveContent` uses that trusted function. Neither possession of an ID nor an unchecked digest grants permission. Catalog construction, byte equality and retention are external assumptions. |
| `Selector.named(name)` | Authority follows that named binding. |
| `Selector.snapshot(name, object)` | Exact object in an originating administrative namespace. Selection requires the object be current at issuance/attestation; subsequent replacement does not retarget the grant. Aliases in other namespaces do not inherit this authority. |
| `Grant` | Broker-resident subject, selector, nonempty actions, conjunction of conditions and lifetime. Reusable permission; no reservation, close or linear transfer requirement. |
| `Admin` | Subject, exact name, actions. Issuance, scoped revocation and delegation require a single covering administrative relationship, or the live trusted root. Separate scopes cannot be unioned to delegate a wider scope. |
| `Consent` | Picker-attested nonce, picker session, requester and complete selected grant (including scope, actions, conditions and lifetime). |
| `Event` | Recipient, selector, service-defined observation action, epoch and optional immutable payload reference. |
| `Lease` | Separate exclusive reservation: resource name, owner, trusted deadline, monotonic fence. |
| `Execution.Operation` | Separate admitted effect: subject, resource, action, lease fence, unique operation ID and deadline. IDs fence stale messages; they confer no authority. |

Trusted boot constructs distinct root and picker identities. Authentication,
principal registration/retirement, session lifecycle, service binding updates,
condition/suspension updates, object catalog construction and enforcement are
trusted interfaces. Hardware-attested identity and credential authentication are
alternative realizations of ingress, with different assurance levels. Picker
attestation assumes an authenticated human decision, correct selection and
requester/session binding; the Lean program does not verify a UI or human intent.

`resolve` and `invokeBinding` are effect helpers used by trusted dispatch with
its chosen action label. They do not let a caller label a write as an authorized
read. Observation payload/action classification is likewise a service obligation.
No core file, camera, stream, microphone, transport or processor operation exists.

## Authorization and administration

For state S, subject p, selector x and action a, authorization holds exactly when:

1. The provisioned policy fits the evaluation budget and p is live.
2. An installed grant has exactly subject p and selector x, and contains a.
3. p is not suspended, every required trusted condition is asserted for p, and
   its lifetime is `untilRevoked` or its exact subject/session pair is live.

Root has administrative authority by construction, not implicit ordinary data
permission. Delegation and installation reject unauthorized issuers. Delegated
administration can issue grants and delegate equal/narrower action sets at the
same name. Root revocation of an administrator is **noncascading**: downstream
administration and existing grants survive until explicitly revoked. This choice
is explicit; root can revoke each remaining relationship. Delegation history
still bounds all installed administrative scopes by actual root delegations.

Ordinary revocation removes every occurrence of a subject/selector/action across
conditions and lifetimes, removes overlapping pending consents, advances the
event epoch and discards the entire buffer. Other actions survive. Fresh trusted
issuance or fresh consent can later reauthorize; revocation is not a permanent
ban. Binding changes do not change authorization. Named grants see replacement
values and remain installed while absent; exact grants keep their selected ID.

## Consent, lifetime, suspension, retirement and reset

Attestation accepts only the live trusted picker in a live picker session, a live
requester, subject=requester and a valid selected grant. A nonce is issued at
most once per domain. Redemption checks the authenticated requester, exact
subject, live requester lifetime and live picker session, consumes the decision,
and installs exactly that grant. It does not reselect a replacement value.
Withdrawal, revocation and session closure cannot make its nonce reusable.

Closing a subject session removes matching session grants and decisions; an
`untilRevoked` grant survives. Closing a picker session cancels its decisions.
Session IDs are never reopened for the same principal. Trusted suspension blocks
ordinary use and delivery, conservatively flushing events on every environment
update. It preserves administrative relationships and installed grants; ending
suspension can enable future use, never replay old events. Administration itself
requires a live principal; administrative suspension is not modeled.

Retirement removes live identity, sessions, grants, administration and pending
requester decisions (all decisions if the picker retires), and flushes events.
The exact incarnation can never register again in a run. A new incarnation
starts without its predecessor's relationships. Retirement never clears leases
or admitted operations. Used nonces/sessions and retired identities are ghost
history with unbounded mathematical natural IDs; no counter wraps.

A **fenced domain reset** destroys volatile authority and requires fresh ingress
credentials/identity-domain binding and physical enforcement fencing before any
reassignment. It is a new run, not a transition silently forgetting unsafe work.
`Execution.restart` models an unfenced process restart: it drops grants and
sessions, preserves reservations, unresolved work, allocation counters and
nonce/session/retirement tombstones. Non-bootstrap live identities are retired;
trusted ingress must establish fresh incarnations. Root and picker remain live
only if they were already live and not retired. Their retirement is preserved
like every other principal's; restart cannot reinstall either trusted identity.
`Execution.reachable_retirement_safe` proves this invariant over all execution
steps, and `Results.execution_incarnation_retirement` proves denial through
arbitrary execution continuations, including repeated restart. If a trusted boot
authority has retired, recovering it requires an externally coordinated **fenced
new domain with fresh trusted incarnations**, not an unfenced restart. Root/picker
credentials and old transport messages must be fenced by that recovery protocol.

## Conditional observations

A service-defined observation action on a selector represents the standing
subscription relationship. Enqueue checks it; delivery checks it **again**, for
the actual recipient and current epoch. Conditions may change between the two.
Enqueue appends; overflow rejects the newest event without changing the queue.
Capacity is eight globally. Delivery chooses the first currently deliverable
event for that recipient, removes only that occurrence, and does not disclose
another recipient's event. Revocation, retirement, session closure and condition
or suspension updates advance a global epoch and discard all buffered events.
This conservative loss policy prevents replay after condition recovery.

The core does not privilege file watching or give observation implicit read/edit
rights. Payload confidentiality depends on trusted service labeling: an action
that allows a presence notification must not be used to enqueue secret bytes.
A retained payload Object ID must still be resolved through the appropriate
service authorization boundary; this model does not prove downstream information
flow or erase information already delivered before revocation.

## Exclusive use and admitted operations

Grant issuance and ordinary effects never allocate, consume or close a lease.
A service may separately require `leaseAuthorized`, which checks live owner,
resource, fence and unexpired deadline. Root can reserve only an unoccupied
resource. Fences increase and cannot be recycled within a domain. Expiration
blocks lease use but retains the reservation until trusted reclamation.

`Execution` provides one globally serialized side-effect lane (a conservative
model bound, not a universal architecture). Admission checks ordinary action
permission, current lease, no drain, no unresolved operation and positive budget.
It saves an immutable operation reference and advances its ID high-water mark.
Subsequent revocation stops new admissions; admitted work may finish its saved
bounded scope at a natural boundary. Completion requires the matching subject
and exact reference plus **trusted evidence of quiescence**. A stale reference
cannot clear newer work. A client-provided Boolean is not trusted evidence.

Trusted reconciliation verifies root and the exact current lease fence and
requires evidence all old side effects have stopped or been fenced. It can then
clear unresolved work and release the reservation. Ordinary expiry, executor
exit, identity retirement, missed heartbeat, timeout or process restart are not
such evidence. No new operation can enter while an unresolved operation remains.
The executable Boolean arguments mark trusted environmental inputs, not remotely
callable proofs that a client may manufacture.

## Bounds, claims and nonclaims

Authorization bounds: at most 32 live principals, grants, administrative records
and suspension entries; 64 sessions and condition assertions; 16 actions and
conditions per grant, 16 actions per administrative record. Prefix checks reject
oversized policy before searching it. Administrative evaluation separately
checks its own bounded inputs before scanning; root can still remove grants if
ordinary policy is unavailable. Installation/delegation/registration reject a
candidate exceeding the profile. Pending consents are capped at 32; queue at 8.
The profile is research provisioning, not a proposal for #117 hardware sizes.

For allowed state, ordinary evaluation scans at most 32 grants, each with at
most 16 action comparisons, 32 suspension comparisons, 16×64 condition comparisons
and 64 session comparisons, plus fixed prefix validation and live identity lookup.
This is a logical work bound assuming abstract equality, not a cycle/time claim.
Namespace lookup, trusted binding maintenance and nonce/retirement history are
finite structural list algorithms, not covered by that fixed policy budget.
Concrete systems need bounded identifiers, admission/storage limits and efficient
history representations; no persistence implementation is supplied here.

Important security statements are in `Results.lean` (M1–M13). Supporting transition
facts are in `Proofs.lean`; inductive provenance, queue and fence invariants are in
`Lifecycle.lean`. Execution and APPLEPIE expose additional named results. The
paper maps each formal claim to an exact checked theorem. No custom axioms,
placeholder proofs, native proof shortcuts or unchecked theorem dependencies are
accepted by `check.sh`; standard Lean logical axioms are reported/allowlisted.

Safety assumes atomic serialized state transitions, trustworthy ingress and
labels, catalog immutability, trusted condition sources, fencing/cleanup evidence,
resource enforcement, and fresh reset-domain authentication. It does not prove
progress, fairness, bounded cleanup, failure detection, physical quiescence,
persistence, cryptographic authentication, hardware isolation or UI correctness.
FIFO timing and production recovery behavior are audited separately below.

## Reproduction and module map

Run `bash projects/anana-i/authority/check.sh` using pinned Lean 4.33.1 already
installed by the caller. It performs no installation or network access. Each
Lean subprocess has a 60-second deadline and finite heartbeat/depth budgets;
failures/timeouts exit nonzero. It checks source pins, all public theorem axiom
dependencies, every exact paper theorem reference, executable generic/APPLEPIE
traces and isolated implementation counterexamples. Temporary outputs are
removed. `python3 .../build-paper.py` builds offline with Tectonic's existing cache.

| Module/artifact | Role |
| --- | --- |
| `Broker.lean` | Executable generic relationships and transitions |
| `Proofs.lean` | Supporting facts for individual transitions |
| `Lifecycle.lean` | Reachable-run invariants and provenance; ghost history |
| `Execution.lean` | Admitted operations, drain, restart and trusted reconciliation |
| `ApplePie.lean` | Domain instantiation and explicitly labeled current-behavior counterexample |
| `Results.lean` | Indexed principal results M1–M13 |
| `Traces.lean`, `ApplePieTraces.lean` | Executable generic and primary case-study scenarios |
| `APPLEPIE-AUDIT.md`, `audit-source.json` | Source mapping, exact revision and limitations |
| `test_applepie_audit.py` | Temporary-state regressions exposing real implementation discrepancies |
| `PAPER.tex`, `PAPER.pdf` | Editable two-column paper and rendered artifact |
| `REFINEMENT-117.md`, `history/` | Concrete ABI refinement plan and immutable old draft |

Read `VALIDATION.md` for the exact verified commands and results. All work is
software-only. No live service, credentials, camera, FPGA, flash or production
policy was accessed or changed.
