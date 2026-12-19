# Principal-bound hardware authority — #121

`make_crossbar(topology, secured=True, lifecycle_sources=...)` integrates protected
policy registers with the actual #120 fabric. The two physical requester ports in
`tests/fixtures/authority_boundary.py` exercise this path in native and emitted
HDL simulation. This is a board-free component, not a replacement production
machine or a claim of physical qualification. The protected specialization lives in `anana_i/authority_fabric.py`; the shared
wire/dispatch types remain in `crossbar.py`. The original transport controller
is retained for predecessor tests without elaborating unused policy machinery; a public service must use the secured factory.
No production Raster Engine, legacy fixed-name reader, flash format, toolchain
pin, physical interface or board recipe changes.

## Implemented profile and boundaries

The bounded kernel implements service-2 named and namespace-qualified snapshot
permissions, READ/RESOLVE/LIST/HISTORY/RECORD actions, FOCUSED and UNLOCKED trusted
conditions, suspension, until-revoked and exact-session lifetimes. LIST/HISTORY
need their own action and RECORD, which may come from separate grants as in the
accepted reference. One covering grant is required for each action check. One
covering exact-name admin is required for issuance/delegation; admin records are
never unioned. Ordinary grants have no ownership, reservation, transfer or CLOSE.
Two separately authorized readers can resolve the same immutable value.

[5] implements INSTALL, REVOKE, DELEGATE and root-only noncascading REVOKE_ADMIN.
[6] implements root-only REGISTER, RETIRE, BEGIN_SESSION, END_SESSION and
ENVIRONMENT, additionally restricted to configured lifecycle source paths.
Root/picker bootstrap as distinct (1,1)/(2,1), with no grants or delegated admins.
Root cannot read without an ordinary grant. Picker has no special callable verb.
Administrative suspension does not remove administration, matching #130.

Coherent JSON inspection and explicit service-5 `@inspection` provisioning are
now implemented by the default secured #122 specialization: see [INSPECTION.md](INSPECTION.md).
The inspection-free specialization exists for predecessor regression fixtures only.
Verified MFS1 mounting, BIND/catalog updates, content hashing, protected-name/alias/extent
classification, raw metadata filtering and filesystem output staging belong to #123/#124.
BIND remains UNSUPPORTED; the inspection-enabled fabric denies filesystem disclosure
unless the trusted verified mount certifies the entire staged result as public.
It does not yet constitute the whole RO-MFS1-1 machine. Subscriptions/OBSERVE,
leases, handles, consent, unsupported conditions/verbs and persistence remain
unavailable. There is no event interface, exclusive reservation table, picker,
writer, raw-address route or unrestricted mint operation.

Policy, topology, source attestation, lifecycle provisioning, catalog evidence,
private service envelopes, credits and fenced reset are protected hardware wires.
Application frames cannot drive them. Exact [2]/[5]/[6] service bindings are the
only enabled service paths. Source application/incarnation comes from provisioned
port/path bindings, never request subject/object/transaction fields. A trusted
subordinate can attest only its registered prefix. Static ingress rebinding still
requires externally acknowledged isolation and a newly configured fabric; merely
registering a new principal incarnation cannot change its physical ingress.

## Admission and disclosure

Authentication, canonical wire validation, live-principal and ordinary policy
checks happen before external endpoint dispatch. Invalid requests receive a
reserved error terminal without dispatch. The broker handles its administrative
and lifecycle lanes internally; external return envelopes cannot issue grants.
One global admission per clock and the inherited per-principal/destination/port
bounds remain. Broker mutations pause other admissions and authorization commits
on that edge, giving transitions priority without retracting offered records.

A service reserves its full bounded private staging and execution resources via
`admissible`, then reads/verifies/stages privately. No byte can reach a requester
until a matching `guard_t` commit handshakes. The guard saves ticket/domain/
transaction and selected immutable object. At commit hardware rechecks liveness,
grants, suspension, conditions and session lifetime. Named READ also compares the
staged selection with current trusted catalog evidence; snapshot READ/OPEN_HASH
must match the exact requested digest. Matching CANCEL wins on the commit edge.
Expiry disables commit before the deadline edge can publish. A broker mutation
on that edge defers commit until the updated policy is visible.

`catalog_t(valid, domain, name, current)` is a live verified catalog view for the
saved request, not caller evidence or a substitute for catalog verification. A
snapshot INSTALL must match this current same-name binding. The verified mount
must preserve immutable object bytes, originating namespaces and protected-data
filtering, and keep the current-binding view coherent at the serialized boundary.
The kernel has no user-accessible catalog update input. Tests provide explicit
trusted catalog fixtures, not actual MFS1 or QSPI integration.

Commit asserts that staging is complete, sealed and the producer is quiescent.
A failed commit handshake requires the endpoint to discard that private result;
it cannot release ongoing effects on the strength of a timeout. Hardware emits
one error terminal and retains the occupied lane until terminal consumption. The
private ticket/domain prevents old work affecting a replacement. Successful
commit captures the event epoch and permits only that saved bounded result to
finish, including after later revocation/retirement/cancellation. Bytes remain
registered and stable while stalled; success follows their complete transfer.
The endpoint remains responsible for opcode-specific content/length and metadata
filtering. Private endpoints are trusted, not untrusted application return paths.

## Bounds and cleanup

Policy has 8 retained application-ID slots, 32 grant rows, 32 admin rows and 16
sessions. Each principal stores two condition bits in an 8-bit field, so the
16-assertion ceiling follows structurally. Grants/admins have insertion-order
revisions for later coherent inspection. Empty rows can be reused; principal
high-water tombstones cannot. Session/incarnation/revision/epoch counters never
wrap. Invalid/exhausted transitions leave all state unchanged. Retirement and
session end clear matching rows atomically; admin revocation does not cascade.

The logical policy record is exactly **31,632 bits / 3,954 bytes**, below the
16 KiB policy ceiling. Lookups and transitions use fixed elaboration-bounded
loops (8/32/32/16 entries); there is no unbounded search or software authority
callback. Administrative transitions complete on the first processing edge
following admission; response backpressure is bounded by the inherited 64-cycle
contract. This implementation uses combinational bounded scans, not a sequential
RAM scan engine. Exact GHDL synthesis establishes synthesizability, not FPGA mapped
area or 100 MHz timing closure. Setup/hold and mapped-resource acceptance remain
required at whole-machine integration before separately authorized qualification.

There are zero exclusive leases/reservations or side-effect operations to clean
up in this profile. The inherited transient transaction reservation retires after
one terminal handshake without CLOSE. Services must guarantee their bounded safe
staging/commit boundary. Overdue/stalled endpoints latch 0405/0404, stop admission
and commits, and retain unresolved ownership; no timeout invents fencing. Fenced
reset isolates both ends, discards volatile policy/transactions, then enables a
fresh nonzero domain. Domain nonreuse across runs is a trusted boot obligation.
Unfenced recovery is not provided: unresolved state stays fail-stopped.

## Refinement and validation

The accepted `abi/v2/reference.py` and pinned #130 Lean sources are unchanged.
Differential tests compare logical state, outcomes and failed-transition atomicity
against that independent oracle; this is not a formal RTL refinement proof.

| Hardware behavior | Accepted definitions / important results |
| --- | --- |
| Protected principal lookup, retirement tombstones | register/retire; Results.incarnation_retirement |
| Scoped INSTALL/DELEGATE, no union escalation | canAdmin/install/delegate; Results.authority_provenance, Results.root_scoped_administration |
| Action revocation, noncascading admin removal | revoke/revokeAdmin; Results.revocation_safety, Proofs.admin_removed |
| Named vs exact snapshot authority/current issuance | selectable/validGrant/resolve; Results.exact_object_independent, Proofs.exact_content_identity |
| Conditions, suspension and session end | authorized/environment/endSession; Results.suspension_safety, Results.session_end_safety |
| Independent reusable readers | resolve and separate leases; Results.permissions_do_not_reserve |
| Explicitly fenced new domain | reset; Results.reset_safety |
| Disabled observation/exclusive interfaces | No claimed implementation of enqueue/deliver or Execution.beginOperation |

`./test anana-i` includes the kernel, invariant and predecessor gates. Native
checks include 240 seeded policy transitions, 80 seeded fabric traffic rounds,
exhaustion, stale sessions/incarnations/commits, no union escalation, byte gating,
condition loss, before/after-commit revocation/cancellation, timeout fail-stop,
terminal uniqueness and bounded transient retirement. The exact HDL gate uses
all directed security traces plus eight seeded traffic rounds (391 clocks), with
registered-stability assertions and exact native/HDL trace comparison. It also
performs canonical as-written elaboration and actual GHDL synthesis. The larger
80-round emitted run exceeded its watchdog; the committed gate bounds HDL traffic
while preserving every directed security scenario and the longer native stress.

`tests/authority-validation.json` records exact compiler/source, stimulus, native,
HDL and synthesized-artifact SHA-256 identities. Regenerate deliberately with
`platform/fpgatool/test.sh -v test_authority.AuthorityFabricTests.record`;
normal gates compare rather than rewrite evidence. The HDL phase has a 600-second
watchdog, synthesis 180 seconds, whole worker 900 seconds; failures exit nonzero.
The standard simulation runner takes the shared capacity guard and monitors the
20 GB free-space reserve. No USB/JTAG/UART, board, flash or camera operation was
performed, and there is no human visual acceptance claim.
