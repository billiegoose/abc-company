# Coherent principal-bound inspection — #122

## Contract

The default `make_crossbar(topology, secured=True, lifecycle_sources=...)` has
an internal inspection lane at [5]. It accepts canonical zero-argument
INSPECT_SELF (16) and INSPECT_ALL (17) on the ordinary authenticated transport.
An inspection is a reusable observation, not a grant, handle or token. The
result is the exact ASCII JSON defined by the frozen ABI v2 reference:

```json
{"admins":[],"domain":101,"epoch":0,"grants":[],"revision":0,"sessions":[],"suspended":[],"version":2}
```

Rows contain only logical policy. Each grant records `conditions`, `rights`,
`selector` (service, exact UTF-8 name, null or immutable digest), `session`
(zero means until revoked), and `subject` (application, incarnation). Admins
record `name`, `rights`, `subject`. Grants/admins follow insertion revision even
when freed table slots are reused; sessions and suspension are lexicographically
ordered. The encoder converts valid UTF-8 to canonical ASCII JSON escapes,
including surrogate pairs, and emits ordinary decimal integers and lowercase
hex digests. The host decoder in `anana_i/inspection_host.py` validates the
canonical bytes, field types, exact schema, bounds, scope, session membership,
ordering of sessions/suspension, captured epoch/domain and optional self subject.
Insertion order is preserved; it cannot be independently recovered from a dump
whose logical rows do not include insertion revisions. No import API exists.
Inspecting does not mutate policy, expose physical storage, enumerate catalog
contents or reveal credentials. Only the authenticated caller's records are
eligible for SELF, including when that principal is suspended.

## Explicit provisioning and optional JTAG

ALL requires ordinary, currently usable READ on Name(5, `@inspection`). Root
has no implicit ordinary read privilege. Internally selector 3 represents the
broker-only name; this tag is not legal in an ABI frame. A filesystem grant on
Name(2, `@inspection`) cannot satisfy it. Neither the ordinary filesystem
INSTALL nor possession of dump bytes can issue a broker grant.

Trusted boot/root provisioning uses an explicit root INSTALL/REVOKE transition
with the exact named selector, name `@inspection`, right READ and target live
principal. The protected administrative adapter asserts
`guards[broker_lane].inspection_admin` **on the protected transition edge**;
this is not an application frame field. Root and a configured authenticated
lifecycle source are both required. DELEGATE with this sideband is DENIED.
Conditions and exact live session lifetime use the existing policy semantics.
The sideband must not be connected to untrusted application or JTAG frame data.
No grants are installed automatically. The JTAG path [3] is optional; the
inspection-enabled builder refuses to provision root behind it. The board-free
fixture provisions [4] as root and [3] as a distinct authenticated ordinary
principal; explicit registration and scoped root issuance are required. Raw
frames do not select their caller, endpoint incarnation or trusted source.
There is no physical JTAG bridge implementation, board operation, persistence,
filesystem writer, token import, or implicit delegation in this task.

## Coherent capture and bounds

The inspector reserves its sole private result slot and one existing physical
requester/transaction slot at admission. It copies the protected logical policy
at a serialized transition boundary. Broker mutations remain independent of
the private snapshot and continue while encoding or transferring the result.
The capture includes the full policy record (31,632 logical bits); rows are
selected only from that immutable snapshot. A deterministic two-pass hardware
encoder first counts the entire canonical result until completion or the
8191-byte ceiling is exceeded, then replays the same immutable representation.
The snapshot plus bounded token state is a compact lossless staging reservation,
not a live policy iterator or an 8191-byte array of flops. No payload is offered
until the full length is known and the commit-edge policy check succeeds.
Oversize returns RANGE with no payload, never a truncated success. There is one
inspection reservation, not an extra physical requester; ordinary admission
still respects the per-principal and four-requester bounds.

The preflight/commit boundary rechecks liveness and, for ALL, the exact grant,
conditions, session and suspension. Mutations take priority over commit. Matching
CANCEL before commit returns CANCELLED without disclosure; later cancellation or
revocation cannot retract the committed bounded result. Registered offered bytes
remain stable under backpressure, have exactly one last byte, and retire with a
single matching terminal response whose length and captured epoch are checked.
The reservation is released on terminal acceptance. A 4M-cycle end-to-end
inspection deadline and inherited 64-cycle stall safety contract fail-stop on
violation; neither fault silently releases unresolved work. Within the stall
contract there is no broker mutation lock held for the lifetime of the result.
Only acknowledged fenced reset discards unsettled work and establishes a fresh
nonzero domain; reset clears all volatile grants/admins/sessions/captured state.
A new domain requires fresh registration and explicit scoped issuance.

The encoder has statically bounded scans (32 grants, 32 admins, 16 sessions,
8 principals), a fixed 32-byte token register and finite decimal/UTF-8 steps.
Each accepted output is at most 8191 bytes; the inherited 64-cycle stall bound
and bounded scans/encoding fit the ABI's 4M-cycle reservation. GHDL synthesizes
this component; this is not placed/routed 100 MHz timing or Basys 3 resource-fit
qualification. The special `inspection=False` path is retained for isolated
#121 regression fixtures only, not for exposing a public service.

## Protected filesystem boundary

Direct requests for both `@anana-capabilities-v1` and `@anana-authority-v2`
are denied in the hardware policy before dispatch, including root with ordinary
rights. To prevent indirect disclosure, the inspection-enabled fabric requires
a private `guard_t.public_result` assertion at filesystem commit: the verified
mount must attest that the complete sealed result was filtered for protected
names, aliases, hashes, overlapping extents and raw metadata. Zero/default is
DENIED even for an otherwise authorized caller with matching catalog evidence.
The caller cannot set this bit. The accepted independent ABI volume gate checks
protected digests/aliases/extent intersection against actual journal fixtures.
The concrete verified MFS1 classifier/catalog and producer of this protected
attestation remain with #123/#124, not an unverified classification in #122.
No ordinary staged filesystem result is published without that proof boundary.
Legacy fixed-name production consumers are independent and unchanged; there is
no provisioning of protected persistence bytes or physical flash modification.

## Validation — 2026-12-18

- Pinned native tests compare serializer bytes with the independent accepted
  `abi/v2/reference.py` (UTF-8 escapes, exact object selectors, sessions, admins,
  suspension, scope); check the independent host decoder against malformed and
  truncated data; exercise the real secured fabric for explicit JTAG issuance,
  root and ordinary-name denial, stale/spoofed input, concurrent mutations,
  stable backpressure, exact payload framing, revocation, cancellation, fenced
  reset, oversized result, short deadline and fail-closed protected commit.
- Independent registry and #132 ABI gates: PASS (13 and 21 tests). Accepted
  #130 Lean gate: PASS (Lean 4.33.1, 118 public theorems, 48 exact paper references).
- The pinned inspection artifact regeneration completed 420 clocks of exact
  native/emitted-HDL comparison, including a real ALL transaction, captured
  revision across concurrent mutation, explicit issuance and eight stalled
  cycles. Canonical elaboration and actual GHDL synthesis: PASS.
- All predecessor artifact regenerations passed: channel (18,370 clocks),
  crossbar (6,600), authority (391). Their native trace identities are unchanged.
  The remaining native ANANA gates and legacy file reader, mini filesystem and
  fault reporter regression suites passed in the pinned runner. The apparent
  upload messages from legacy tests are mock/in-memory fixtures, not board I/O.
- All four checked-in exact evidence manifests were checked against current
  source hashes and equal native/HDL hashes. `./test anana-i` includes the new
  test module; the closeout executed its constituent gates directly (record
  mode for HDL, normal mode for all native/independent gates), avoiding a
  duplicate long HDL replay. Normal HDL mode compares the saved artifact identities.

| Gate | Cycles | Native = HDL SHA-256 | Synthesized VHDL SHA-256 |
|---|---:|---|---|
| Inspection | 420 | `5f143563e034b40497e8fa778f53afd3ce45ac5dd71f7ee3862d1636e44235f5` | `fde54f5e17ca5afbf30fd740007a3caea25898ef8ce50ecf56a79b2a9d1aafdc` |
| Channel | 18370 | `43f7098a59a2407b16801913d44ed394aed2dd0c0e1d0b1fe4db401dccdef568` | `e41bca29721a65dbb0f4e05df08eb4c07fd2bb6a2321e7940691b3c696348c1d` |
| Crossbar | 6600 | `4239fe9e9170d7c4e2d65579dbd03ffd681f40ce7def6f5f1a2d8c064c1d36a3` | `78cfbcf4ed01977f15d6485d89457a8f41d49f21bdfc9580dc3abd187024ef32` |
| Authority | 391 | `525b55420dd9167a500a4301944736f36cb2d8f94faf96209ca802bda7d483e7` | `33cd58f40801587980b19fabcfd89710dfa1591c20d75b7acfebfe3773a0b60d` |

Evidence: `tests/inspection-validation.json` includes exact pinned compiler,
source, stimulus, trace, RTL and synthesized identities. First HDL attempt
exposed a compiler Boolean-constant encoding error; corrected with an integer
specialization flag. The next synthesized successfully but timed out after
1300+ of 1459 simulation clocks. Numeric encoding now skips leading zero
positions and registered payload transfers can replace an accepted beat in the
same clock. The focused HDL workload retains complete issuance/inspection and
concurrency/stall cases while broader cases remain in pinned native tests.
The corrected bounded gate passed, not force-completed. All disk-intensive
simulation used the existing shared guarded runner (host free space checked
above 20 GB after completion). No physical operation or human visual acceptance.
