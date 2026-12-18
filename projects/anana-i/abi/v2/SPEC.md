# ANANA-I interconnect ABI 2.0 — principal-bound RO-MFS1-1

Normative replacement for discarded #117, frozen for downstream RTL by #132.
MUST/SHALL are requirements. `abi.json` gives exact bytes, constants and bounds;
this document defines their interpretation. Incompatibilities require a new ABI
version. This is a software specification with executable conformance examples,
not RTL, a refinement proof, measured timing or hardware qualification.
Accepted #130 `authority/SPEC.md` and its Lean definitions govern security.
Historical commits 52982443 and 2d2b1fa7 were consulted for framing, filesystem
validation, protected extents and deadline review fixes. The archived v1 remains
unaltered in `authority/history/`; its token ownership model is superseded.

## Profile and trust boundary

RO-MFS1-1 supports reusable principal-bound grants, exact-name administration,
read-only named and exact-object access, scoped metadata and coherent inspection.
All state transitions serialize at the protected broker. Root/picker identities
are distinct bootstrap identities; picker is inert in this profile. Root has
administration, never implicit ordinary data access. Boot grants must be explicit
root INSTALL transitions, including any JTAG inspection permission.

Trusted configured fabric, not application firmware, binds a physical ingress
port to `(application:uint32, incarnation:uint32)` and a fresh nonzero uint64
domain. No source-identity field exists in request frames. Request subject fields
are administrative targets only. The implementation must isolate broker RAM,
registry, dispatch, condition sources, QSPI ownership and return routing from
untrusted producers. Optional JTAG is an authenticated provisioned ingress behind
the same checks; physical configuration JTAG is a separate trust boundary.
Neither a path, object digest, transaction number nor an opaque handle authenticates
a caller. The hardware configuration/provisioning authority is trusted; this ABI
does not solve malicious bitstreams or direct physical flash access.

No picker UI, consent issuance/redemption, editing, filesystem writes, persistence,
UART, runtime application loader, microphone condition or exclusive service is
implemented. Their opcodes/condition bits are rejected, not silently weakened.
No generic CLOSE/MOVE/ATTENUATE/DROP/RECEIVE operations exist. No service operation
installs grants. Optional object handles are deferred; the v2 object digest is an
instance reference into a verified catalog. Forgetting any reference cannot lock
out an authorized reader. Independent readers may read the same immutable object.
Subscription wire format is reserved for a later profile: event channels must
remain invalid and attempts to enable observations return UNSUPPORTED. The
reference includes conditional event semantics as a future conformance obligation,
not a qualified file-watch service. Lease operations are likewise unavailable.

## Routes, endpoints and principals

Canonical address: eight bytes `[depth, c1, c2, c3, c4, 0, 0, 0]`, depth 1–4;
present components 1–255, absent components zero. Reject interior zero, nonzero
padding, excess depth, implicit root destination and unknown route. Recursive
routers consume one component per hop but retain the full destination and source
binding. Exact top-level allocations:

| Path | Endpoint | Visibility |
| --- | --- | --- |
| [1] | QSPI engine | private filesystem lane only; no public raw-flash verb |
| [2] | MFS1 service | READ, OPEN_HASH, LIST, HISTORY |
| [3] | optional resident JTAG | ingress/response adapter; no service verbs |
| [4] | fabric management | trusted topology interface, no public verbs |
| [5] | authority broker | inspection, INSTALL, REVOKE, DELEGATE, REVOKE_ADMIN |
| [6] | lifecycle controller | private REGISTER, RETIRE, session, environment, BIND |

Children require every ancestor to be registered; no suffix fallback or
wildcards. Validate the complete proposed topology before changing routes or
incarnation high-water marks; reject a missing parent atomically. Initial profile enables only exact [2], [5], [6] service destinations;
other registered children require a separately specified service binding and are
UNSUPPORTED. Unknown paths return NO_ROUTE before service dispatch. Endpoint
incarnation is independent of principal incarnation: changing a route need not
revoke permission on a stable Name. Each route has a nonzero uint32 incarnation,
checked at every hop. Endpoint rebind requires stopped admission, drained offered
beats and trusted acknowledgment that old producers are isolated; otherwise BUSY.
Recursive rebind removes all descendant routes and increments their retained
incarnation high-water marks, including temporarily absent paths. Exhaustion
retires a path until a fenced new domain. Registry includes at most 32 ever-used
paths. No counter wraps or evicts a tombstone.

A trusted subordinate router can attest only registered ingress sources in its
assigned component prefix, through a protected sideband including domain and
current endpoint incarnation. An untrusted child may speak only as its own bound
source. Trusted-child status is provisioned, never a request Boolean. The broker
checks the source binding still maps to a live principal. Rebinding an application
to a new incarnation retires the predecessor first; no grant/session/admin crosses
that change. Multiple ingresses may bind the same principal intentionally; the
per-principal outstanding bound applies across all such ingresses. Response and
event ownership uses saved authenticated ingress, principal, domain and slot,
never service-supplied addresses. Retired/removed return routes require fencing,
not forwarding to the next occupant.

## Wire framing

Unsigned little-endian integers, no alignment; opaque 16-byte BLAKE2s-128 values
use conventional digest byte order. `abi.json.frames` lists every field in wire
order and its size/type. Request 128 bytes, response 32, byte payload 3, reserved
event 72. Headers transfer atomically. No request byte payload exists. All
reserved/unused fields MUST be zero. No alternate encoding or v1 downgrade.

Common request fields are version=2, transaction 0–15, known opcode, canonical
destination, current nonzero endpoint incarnation, current nonzero domain. Other
fields are zero except those assigned below. Name is strict UTF-8, no NUL, at
most 32 bytes, length in bytes, zero padding; no normalization. Slash is an
ordinary byte, not a directory. An empty name is permitted as the namespace for
unnamed content; LIST omits it. Selector 0=absent, 1=named, 2=snapshot. Snapshot
requires a nonzero catalog digest and retains its originating exact name; named
requires zero object. A zero digest is unrepresentable in this bounded profile
and explicitly UNSUPPORTED even if a blob hashes to it.

| Opcode | Destination | Noncommon request fields | Effect/output |
| --- | --- | --- | --- |
| READ | [2] | selector 1/2, name, object for 2, offset, length <=8191 | exact bytes; widened offset+length <= size |
| OPEN_HASH | [2] | selector 2, name, object | 20 bytes: digest16, size uint32; reference only |
| LIST | [2] | selector 1, exact name, offset row index, length <=100 | current eligible raw 64-byte record, if authorized |
| HISTORY | [2] | selector 1, exact name, offset row index, length <=100 | eligible raw 64-byte records in slot order |
| INSPECT_SELF | [5] | all noncommon zero | own logical grant/admin records, sessions and suspension |
| INSPECT_ALL | [5] | all noncommon zero | explicit grant for broker Name `@inspection`, READ right |
| INSTALL | [5] | selector/name/object, subject pair, rights, conditions, lifetime/session | install exactly the grant; no returned authority token |
| REVOKE | [5] | selector/name/object, subject pair, one rights bit | remove action across every condition/lifetime; invalidate events |
| DELEGATE | [5] | selector 1/name, subject pair, rights | exact-name admin; never union covering admin records |
| REVOKE_ADMIN | [5] | selector 1/name, subject pair | live root only, noncascading |
| REGISTER/RETIRE | [6] | subject pair | protected lifecycle interface only |
| BEGIN_SESSION/END_SESSION | [6] | subject pair, session nonzero | protected lifecycle interface only |
| ENVIRONMENT | [6] | subject pair, conditions mask, control 0/1 suspension | replace subject signals/suspension; flush events |
| BIND | [6] | selector 1/name, object or zero for absence | trusted verified mount/test binding only |
| CANCEL | original destination | transaction of target, all noncommon zero | separate control slot; no response of its own |

INSTALL rights is nonempty mask of service action labels, never a token kind.
`rights`: READ=1, RESOLVE=2, LIST=4, HISTORY=8, RECORD=16, OBSERVE=32 (OBSERVE
rejected in initial profile). Conditions is conjunction of FOCUSED=1, UNLOCKED=2;
zero means always. Trusted environment signals alone assert them. Lifetime 0 is
untilRevoked with zero session; lifetime 1 requires a live exact subject/session.
IDs/rights bits must fit schema; unknown opcode/feature/condition returns
UNSUPPORTED, malformed encoding returns MALFORMED. Filesystem-specific grants
use Name(service=2, key=exact UTF-8 name); broker inspection uses service=5.
No initial binding exists for empty-key unnamed content, so new snapshot issuance
there is unavailable; named empty files remain fully supported.
Admin INSTALL/REVOKE/DELEGATE target service 2 only; inspection grants are
boot/root-provisioned through the protected administrative adapter, not ordinary
filesystem administration. A DELEGATE frame cannot delegate broker inspection.
Selectors in INSTALL snapshots must match the current verified binding at issuance;
REVOKE can target retained snapshots. Administrative fields never choose source.
No wildcard, subtree, union-of-grants, or implicit permission inheritance.

Response: status enum, number of transferred discardable bytes, domain, epoch;
reserved bytes zero. Successful output must match the opcode's exact format and
length; errors may count a transferred prefix but cannot publish it. Payload beat
transaction ID, data byte, last=0/1. Zero result has no beat; nonempty success has
exactly one last on final byte. No interleaving on a physical payload channel.
Last may be absent on failure. Header cannot carry an authority token. Response
epoch identifies coherent state revision for inspection; all mutations increment
revision, while invalidation also increments the separate event epoch. Response
epoch is the captured event epoch (inspection JSON carries revision separately).

## Independent channels, admission and completion

Channel rules:

- Transfer on rising-edge ready AND valid. Assert valid without waiting for ready;
  hold every offered bit stable until handshake, including during cancellation.
- Use registered boundaries and independent elastic buffers; no combinational
  ready/valid cycles. Event draining cannot block responses or cancellation.
- Reserve full bounded output staging before accepting a request. Drain payload
  before offering the terminal response; publish only terminal OK and discard
  failed prefixes. Discard does not replace authorization before disclosure.

Admission and progress:

- Allow at most four authenticated principals, one ordinary request per principal,
  four globally and one per destination. Bounds apply across shared ingresses.
- Advance round-robin after admission. A continuously eligible source waits behind
  at most three other admissions; fairness concerns admissions, not equal latency.
- Eligibility requires valid identity/route, a reserved deadline, full output
  capacity and the private service lane. Unadmitted requests may stall.
- Reserve rejection capacity so malformed or stalled sources cannot monopolize
  others. Rejection still produces a bounded response; never silently drop it.
- Keep one cancellation bit per transaction and accept control independently of
  ordinary-slot availability.
- No nested synchronous service requests while holding an ordinary slot. The
  filesystem uses a reserved downward QSPI lane with no upward callbacks.
- Completion and cleanup cannot depend on CLOSE, application requests, event
  draining or unrelated admission. Readers reserve transient buffers, not grants
  or data ownership; serialization of flash access is not a permission lease.

Authorization and disclosure:

- Verify and stage results privately, then recheck principal liveness, conditions,
  lifetime, authority and object selection at the serialized commit boundary.
- No payload may be offered or transferred before successful authorization commit.
  A precommit revoke denies disclosure; a changed named binding cannot publish
  bytes staged from its previous object.
- After commit, retain the selected immutable object and exact bounded result.
  Later revocation cannot erase disclosed bytes; the admitted read may finish its
  saved scope. Request acceptance alone is not success.
- Stage and filter shared metadata completely before publishing it.

Completion and deadlines:

- Exactly one terminal per admitted ordinary request, except coordinated domain
  fencing. Precommit CANCEL returns CANCELLED at the next safe boundary (<=4M
  cycles) without changing service state; postcommit cancellation preserves the
  original result. Unknown/duplicate cancellation is harmless.
- Never withdraw an offered beat. Offer terminal success only after the complete
  payload transfers. Retirement takes <=4M cycles after commit/error, with each
  offered channel stalled <=64 cycles.
- Execution budget starts at acceptance and includes reserved waiting time.
  Expiry wins over commit on the same edge. Earlier cancellation wins terminal
  status but cannot hide a deadline first fault.
- Isolate overdue endpoints and reject late commits. Require trusted isolation or
  quiescence acknowledgment before releasing buffers; timeout alone is no fence.
- A deadline/stall violation latches 0405/0404 and stops admission, without retry
  or fabricated success. If fencing or terminal delivery cannot finish, retain
  unresolved state and require fenced domain reset. Do not give old staged bytes
  to a new consumer or force-complete a failed gate.

Reset:

- Fenced reset stops ingress and fences all producers/consumers, destroys volatile
  grants, admins, sessions, objects, queues and transactions, then establishes a
  fresh domain and trusted principal incarnations before enabling ingress.
- Reject old-domain frames even when transaction numbers repeat. Trusted boot
  provisions domains without reuse; persistence is outside this profile.
- An unfenced restart remains fail-stopped and preserves unresolved reservations
  and incarnation/session high-water marks. If preservation is lost, resumption
  requires externally verified fencing and a new domain.
- Partial endpoint reset requires quiescence/isolation and incarnation replacement,
  never a live rebind.

## Authority, lifecycle and model correspondence

A grant is protected `(subject, selector, rights, conjunction of conditions,
lifetime)` state. Lookup checks current principal, bounded tables and one matching
grant. Separate grants cannot union missing conditions, selectors or administrative
scopes. INSTALL and DELEGATE require one covering exact-name admin or live root;
root remains subject to ordinary data authorization. REVOKE removes one action
from all matching grants and pending decisions. REVOKE_ADMIN is root-only and
noncascading: issued grants and downstream admins survive explicit admin removal.
Suspension blocks ordinary use/delivery but preserves administration, matching
#130. Retirement removes authority and sessions, never resurrects the same
incarnation; fresh incarnation starts empty. Session IDs increase per principal
and cannot reopen. Bounded monotonic incarnations/sessions over-approximate Lean
nonreuse history; gaps are allowed, wrapping/exhaustion denied.

| Supported adapter transition/invariant | Accepted Lean definition | Important checked result |
| --- | --- | --- |
| ingress/registration/retirement | `Principal`, `register`, `retire` | `Results.incarnation_retirement`, `Results.execution_incarnation_retirement` |
| INSTALL, DELEGATE, root authority | `install`, `canAdmin`, `delegate` | `Results.authority_provenance`, `Results.root_scoped_administration`, `Proofs.admin_scope_witness` |
| REVOKE / REVOKE_ADMIN | `revoke`, `revokeAdmin` | `Results.revocation_safety`, `Proofs.admin_removed` |
| named READ / trusted BIND | `resolveContent`, `bind`, `current` | `Proofs.named_binding_value`, `Proofs.named_unbound` |
| snapshot grant/current issuance | `selectable`, `validGrant`, `resolve` | `Results.exact_object_independent`, `Proofs.exact_content_identity` |
| condition/session enforcement | `authorized`, `environment`, `beginSession`, `endSession` | `Results.suspension_safety`, `Results.session_end_safety` |
| no permission reservation | `install`, `resolve`, separate `leases` | `Results.permissions_do_not_reserve`, `Proofs.read_ignores_reservations` |
| reserved future event contract | `enqueue`, `deliver`, `invalidate` | `Results.observation_safety`, `Proofs.actual_delivery_sound`, `Lifecycle.reachable_queue_bounded` |
| deferred consent | `attest`, `redeem`, `withdraw` | `Results.consent_replay_safety`; no v2 public adapter |
| deferred exclusive lane | `reserve`, `Execution.beginOperation`, `Execution.complete`, `Execution.reconcile` | `Results.exclusive_reservation`, `Results.unresolved_survives`, `Execution.no_unfenced_reconciliation` |
| fenced reset / fail-stop restart | `reset`, `Execution.restart` | `Results.reset_safety`, `Execution.restart_retirement_safe` |

Transport, scoped metadata action labels, verified MFS1 catalog, route fencing,
cycle budgets and hardware authentication are additional adapter obligations;
Lean does not prove them. No claim that read-only transactions implement the
lease-required `Execution.beginOperation` side-effect transition. The reference mount helper eagerly validates current bindings for test setup;
that work consumes resolve budgets, not the 4M index-only allowance. The reference
is independent Python and checked examples; correspondence is mapped, not formally
proved. Accepted Lean source digests are pinned in `model-map.json`.

Future event profile MUST reauthorize at enqueue and actual delivery for saved
recipient/selector/action, check current epoch, remove only one occurrence, cap
queue at eight and reject newest on overflow. Revocation, retire, session end and
any environment/suspension update advance epoch and flush the whole queue.
Recipient cannot redirect an event; payload classification must require an action
covering its disclosure. A queued immutable reference gives no later READ right.
Do not deassert an offered event while stalled: invalidation first fences that
receiver interface before acknowledgement; no invalidated event may handshake.
This extra hardware obligation must be implemented before enabling subscriptions.

Future exclusive resources MUST separate ordinary action authority, a resource
lease/fence and a unique admitted operation/deadline. Expiry/revoke/retirement/
executor death/restart block new admissions but retain leases and unresolved work.
Only trusted quiescence or enforcement fencing can complete/reconcile and release
an exact matching operation/fence. Client cancellation/deadline is not evidence.
Read-only MFS1 has no such exclusive side effects and requires no lease.

## Read-only MFS1 adapter and disclosure

Unchanged format: 4 MiB flash; legacy [0x220000,0x240000), index
[0x240000,0x250000), new data [0x250000,0x400000). Header is
`4d4653310140` plus 250 FF bytes. Scan all 1020 64-byte entries including holes.
Commit byte 63 !=0 means ignored/torn. A committed entry requires CRC32 of bytes
0–57 matching LE bytes58–61, type !=FF, name length byte55 <=32, strict UTF-8/no
NUL, FF name padding to byte54, reserved56–57 FF, status62 in FF/FD/FE, and widened
24-bit address+length contained in one data partition (start strictly inside even
for zero length). Any malformed committed entry makes the new service CORRUPT;
header failure INVALID_HEADER. No partial metadata/result. This stricter new
adapter does not change legacy readers, which skip bad CRCs and do not hash bytes.
Mounted flash is immutable/exclusively protected against writers while enabled;
reload/mutation requires stop, drain, new mount/catalog/domain before reenable.

Latest committed record for each nonempty byte-exact name wins. Only latest FF
binds a name; latest FD/FE leaves it absent without fallback. Name identity survives
absence/deletion/recreation. HISTORY retains all statuses and superseded entries;
unnamed records belong to empty-key namespace. FF/FD objects remain in catalog;
FE alone cannot resolve an object. Hash resolution validates all FF/FD candidates
of that digest across the volume for equal length and equal bytes; disagreement
is HASH_CONFLICT before digest checking; otherwise hash agreed bytes using
BLAKE2s with output length 16, mismatch CORRUPT. Type/address are not content
identity. Select lowest slot deterministically. Empty bytes are a valid object.
Content catalog is namespace-qualified by the selector's originating Name:
OPEN_HASH/READ snapshot must also have a retained FF/FD record under that exact
name. An alias under another name never supplies authority. Named READ requires
READ on named selector and resolves current verified binding; snapshot READ
requires READ on the exact snapshot selector. OPEN_HASH requires RESOLVE on that
snapshot and returns only digest/size, never minting READ. Snapshot issuance
requires object currently bound at that same name, as #130 requires. A root may
not install arbitrary historical exact grants bypassing `selectable`. Retained
previously issued snapshots remain usable after replacement/deletion. Root can
issue named access to an absent name; READ then returns NOT_FOUND until rebound.

LIST/HISTORY target an explicit exact name only; require respectively LIST or
HISTORY plus RECORD on the same named selector. RECORD is an additional explicit
storage disclosure right: raw 64-byte rows contain addresses, digests, type and
length. READ or RESOLVE alone disclose neither other names nor history. No
volume-wide enumeration is initially supported. Offset/length count rows after
latest selection and authorization filtering; offset==count is empty success,
offset>count RANGE. Return whole original 64-byte records, ascending slot, at
most 100 rows. HISTORY doesn't grant byte access to any returned digest.

Both protected names in `abi.json` are reserved for future broker-only state;
no such persistence is provided or imported. First classify every committed
record (all statuses), not just visible names. Deny protected names, every digest
of a protected-name record, and every digest of a nonempty extent intersecting a
nonempty protected-name extent, using widened half-open intervals. Deny all aliases
of those digests even at disjoint addresses. Empty extents do not overlap;
adjacency is allowed. This is intentionally conservative; classification is
one overlap pass against protected-name extents, not transitive interval closure.
Filter after latest selection to prevent resurrecting an older visible binding.
Deny raw-record disclosure if the digest is protected, even with RECORD rights;
root authority cannot override this public service filter. Unauthorized lookups
return DENIED before reporting existence, digest collision or protected details.
An authenticated but authorized missing object returns NOT_FOUND. Protected
state inspection uses broker policy, never filesystem aliases. This boundary
cannot guarantee confidentiality against legacy fixed-name/raw physical readers;
future persistence must establish protected provisioning across every access path.
No protected data is written or provisioned by #132.

## Inspection, diagnostics, bounds and gates

INSPECT_SELF is authenticated introspection of only the subject's logical grants,
admins, sessions and suspension; no catalog locations, other principals or
protected state bytes. INSPECT_ALL requires READ on named broker `@inspection`;
root alone has no data bypass. A provisioned JTAG principal may receive that
specific ordinary grant and no admin authority. Snapshot is captured at a broker
transition boundary, canonical ASCII JSON (sorted keys, compact separators,
ASCII escaped), rows ordered by insertion sequence. Includes version=2, revision, domain,
event epoch and logical grants/admins, never physical addresses, RAM padding,
secret credentials, consents or persistence bytes. It is not importable authority.
Page by captured revision is deferred: full dump must fit 8191 bytes or RANGE
without truncation. Reset destroys inspection permission along with all grants;
fresh trusted provisioning is required. Inspection cannot itself mutate state.

Existing registry `anana_i/error_codes.tsv`: high bytes 01 QSPI, 02 filesystem,
03 JTAG retained; 00 healthy sentinel. Legacy raster/probe assignments 10–9F,
B0–B3,C0–C3,D0–D3,E0–E6 (including contextual overlaps and 600D) remain unchanged.
Reserve new 04 for fabric (0401–0405), 05 broker (0501–0504); 06–0F unallocated.
ABI status bytes are transaction outcomes, not display codes. DENIED/NOT_FOUND/
BUSY are normal responses, not first faults. Diagnostics in schema are proposed
assignments with no RTL producer in #132; #118 must add exact symbols to the
canonical TSV/generator, reject overlap including reserved and legacy ranges,
require one subsystem owner/high byte and zero low-byte reservation, retain
legacy decoding context and test schema/registry agreement before new producers.
Do not reassign 0301–03FF or change existing production codes.

| Resource | Fixed ceiling / allocation |
| --- | --- |
| policy | 8 live principals (includes root/picker), 32 grants, 32 admins, 16 sessions, 16 signal assertions; 2 conditions/grant; 6 action bits (OBSERVE disabled) |
| topology/history | 32 ever-used paths and 8 application IDs; per-ID monotonic incarnation/session high-water marks; no eviction/reuse |
| data/catalog | 1020 immutable journal descriptors; up to 1020 distinct digests; 64 KiB raw index plus <=128 KiB verified descriptors/classification/cache |
| transport | 4x128-byte saved request, 4x32-byte response, <=4x192-byte routing/state; 32764 bytes reserved consumer staging |
| policy storage | <=16 KiB logical binary state, excluding JSON output; deterministic serialized scans |
| future observations | 8x128-byte logical events + one separately isolated offered register; disabled initially |
| exclusive leases/handles/consents | zero in RO-MFS1-1; unsupported requests reject |

No table eviction or ID wrap. Reject EXHAUSTED atomically without widening policy.
32-bit epoch/revision exhaustion stops transitions requiring increment until a
fenced new domain. 64-bit cycle counter and deadlines use widened addition; no
rollover within a run. Digest verification worst-case scans 1020 candidates of
<=0x1b0000 bytes at <=80 cycles/byte including rereads/comparison/hash: ceiling
160,000,000,000 cycles (1600s at 100MHz); counters >=38 bits. Index validation and
protected classification <=4M cycles includes <=1020² comparisons. READ/list/
history/inspection <=4M cycles, admin/lifecycle/rejection <=4096 cycles, cancel
safe boundary and retirement <=4M each. An OPEN_HASH or first uncached READ must
reserve the full resolve bound; cached reads reserve read bound. No hidden cache
miss beyond admitted budget. Fair wait among four continuously eligible clients
on FS is <=3*(resolve+retirement) before admission; deadlines begin at admission.
Control lane runs independently. Bytes <=8191 at stalls<=64 cost <=532415 transfer
cycles; metadata<=6400 bytes. These are downstream proof obligations, not measured
performance. If schedule/resource capacity cannot meet them reject before admission.

Run `python3 projects/anana-i/abi/v2/check.py` (60s bounded offline subprocess,
nonzero on empty discovery, skips, timeout or failure), then `./test anana-i`.
`bash projects/anana-i/authority/check.sh` checks the accepted Lean baseline.
The v2 gate pins Lean source identity, checks named theorem/definition mappings,
exact schema/vector round trips, malformed fields, authority/lifecycle traces,
scoped MFS1 fixtures and transport scheduling/deadline contracts. Downstream RTL
must pass these same independent vectors, exact HDL and registered stability
checks, bounded arbitration/staging/cancellation/reset proofs, resource audit and
100MHz setup/zero hold acceptance before separately authorized final physical
qualification. #132 performs no RTL, flash, camera or board operation and has no
human visual gate. Ticket reconciliation is recorded in `DOWNSTREAM.md`.
