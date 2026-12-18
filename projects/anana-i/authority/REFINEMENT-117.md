# Refining #117 after acceptance of the general semantics

The old token ABI is preserved byte-for-byte in `history/`, with source revision
and archive digest. Do not relabel it accepted or edit its historical records.
The following is a concrete work plan, not authorization to implement RTL or
change production policy in #130.

1. **Accept authority choices first.** Review the explicit noncascading admin
   revocation, exact-name administrative scopes, namespace-qualified exact objects,
   suspension of ordinary use only, conservative event invalidation and trusted
   cleanup assumptions. Resolve the APPLEPIE expiry/reassignment discrepancy in a
   separate production design task; timeouts must not be promoted to fences.
2. **Replace bearer ownership as the authority definition.** Define a broker table
   of subject/incarnation, selector, actions, conditions and lifetime. Ordinary
   permission is reusable and needs no CLOSE/MOVE/RECEIVE mailbox. Keep opaque
   handles only as instance references or implementation lookup aids; every lookup
   must recheck injected identity and current authority. Language linearity may
   prove correct handle use; it is not the security prerequisite.
3. **Specify authenticated ingress and reset domains.** Map hardware-attested
   source paths/incarnations to `Principal`; preserve canonical routing and
   trusted child-router boundaries from the draft. Reject payload-supplied source
   identity. Define root/picker trust, delegation, consent/session binding and
   domain fencing. Revoked/reset-domain messages must not regain authority when
   numeric IDs are reused. Do not assume a path or hash authenticates a subject.
4. **Instantiate the read-only MFS1 service.** Keep the existing on-flash format,
   canonical names and immutable byte objects. Define service actions for LIST,
   HISTORY, hash selection and READ in a domain adapter. A logical file name is a
   resource; content identity is a separate trusted object (digest collision and
   byte-verification obligations explicit). Hash lookup returns an object reference,
   not authority from possession alone. Named grants follow bindings; exact grants
   do not. Separate storage retention/release bookkeeping from permission lifetime.
   Observation is optional service policy, never a mandatory file-watch primitive.
5. **Separate leases and operation admission on the wire.** Reserve only resources
   needing exclusive side effects, with monotonic fences and saved admitted scope,
   operation ID and deadline. Revoke/drain prevents new work and retains unresolved
   work. Normal bounded operations retire at natural completion. Cancellation,
   executor death and timeout cannot establish stopped external effects. Define
   trusted fencing/reconciliation and exact evidence before reassignment.
6. **Retain useful framing without inheriting authority semantics.** Versioning,
   endian rules, malformed-address rejection, ready/valid stability, terminal
   response/partial-payload discard rules and independent transport draining can
   survive review. Eliminate obligations introduced solely by universal linear
   ownership transfer. Distinguish operation admission, service commit, readback
   verification, no-op, failure and uncertain outcomes in both replies and journal.
7. **Prove a bounded refinement before RTL.** Choose provisioned table/queue/ID
   widths from measured machine requirements. The Lean 32-record profile and
   one-lane execution model are not the draft's hardware budget. Multiple resources
   or lanes require preservation proofs for per-resource exclusivity, retirement,
   stale operation rejection and delivery-time reauthorization. Add executable
   wire→model traces and negative vectors for every root/consent/lifetime boundary;
   retain old ABI vectors as historical regression evidence only.
8. **Gate the implementation in layers.** (a) Updated normative spec + operation
   adapter, (b) executable reference correspondence + bounded scheduling analysis,
   (c) authorization/lease/admission RTL with simulation and formal invariants,
   (d) timing/resource acceptance, (e) separately authorized physical qualification.
   No software proof here establishes progress, real-time bounds or board safety.

Required decisions before hardware: authenticator and root/picker realization;
physical reset/fencing mechanism; lease-recovery authority; ID exhaustion and
history retention; concurrency profile; namespace-qualified vs global exact
object sharing; and domain-specific persistence permissions. #130 supplies a
reviewable baseline, not implicit operator approval of these future realizations.
