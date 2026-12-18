import ApplePie

-- Public security results. Proofs.lean and Lifecycle.lean contain the supporting
-- transition algebra and inductive invariant proofs; none are extra assumptions.
namespace Anana.Results

-- M1. Every authorized relationship has an actual issuance or consent origin.
theorem authority_provenance {root picker : Principal} {log : List Fact} {s : State}
    (run : Reachable root picker log s) {p sel r}
    (ok : authorized s p sel r = true) :
    active s p = true ∧ ∃ g ∈ s.grants,
      g.subject = p ∧ g.selector = sel ∧ r ∈ g.rights ∧ p ∉ s.suspended ∧
      (∀ c ∈ g.conditions, holds s p c = true) ∧ lifetimeOK s p g.lifetime = true ∧
      Sourced root picker log g := by
  obtain ⟨ha,g,hg,hp,origin⟩ := authorized_origin run ok
  simp only [permits, targets, Bool.and_eq_true, beq_iff_eq,
    List.contains_iff_mem, List.all_eq_true, Bool.not_eq_true'] at hp
  rcases hp with ⟨⟨⟨⟨⟨subject,selector⟩,action⟩,suspension⟩,conditions⟩,lifetime⟩
  exact ⟨ha,g,hg,subject,selector,action,by simpa using suspension,conditions,lifetime,origin⟩

-- M2. Delegated scope is bounded by an actual root delegation, without unioning
-- independently delegated rights or changing the exact administrative name.
theorem root_scoped_administration {root picker : Principal} {log : List Fact} {s : State}
    (run : Reachable root picker log s) (a : Admin) (present : a ∈ s.admins) :
    Bounded root log a.name a.rights := (reachable_origins run).scopes a present

-- M3. A retired incarnation stays denied throughout a reachable run.
theorem incarnation_retirement {root picker : Principal} {log : List Fact} {s : State}
    (run : Reachable root picker log s) (p : Principal) (retired : Fact.retired p ∈ log)
    (sel : Selector) (r : Right) :
    authorized s p sel r = false ∧ canAdmin s p sel.name [r] = false :=
  retired_stays_denied run p retired sel r

-- M3, execution scope: retirement also survives arbitrary execution
-- continuations, including unfenced restarts of a retired root or picker.
theorem execution_incarnation_retirement {m t : Execution.Machine}
    (run : Execution.Reachable m) {p : Principal} (retired : p ∈ m.policy.retired)
    (later : Execution.Continues m t) (sel : Selector) (action : Right) :
    active t.policy p = false ∧ authorized t.policy p sel action = false ∧
    canAdmin t.policy p sel.name [action] = false :=
  Execution.retired_authority_stays_denied run retired later sel action

-- M4. Exact identities are independent of replacement of any named binding.
theorem exact_object_independent (s : State) (p : Principal) (n changed : Name)
    (o : Object) (value : Option Object) (action : Right) :
    resolve (bind s changed value) p (.snapshot n o) action =
      resolve s p (.snapshot n o) action := snapshot_binding_independent s p n changed action o value

-- M5. Successful revocation removes every matching occurrence and pending consent.
theorem revocation_safety {s t : State} {issuer p sel r}
    (ok : revoke s issuer p sel r = some t) :
    authorized t p sel r = false ∧ t.queue = [] ∧
    ∀ c ∈ t.consents, targets p sel r c.grant = false :=
  ⟨revoked_right_denied ok, revoke_flush _ _ _ _ _ _ ok, revoked_pending_removed ok⟩

-- M6. Suspension blocks ordinary use, including unconditional installed grants.
theorem suspension_safety (s : State) (p : Principal) (sel : Selector) (r : Right)
    (suspended : p ∈ s.suspended) : authorized s p sel r = false := by
  simp [authorized, permits, suspended]

-- M7. Closed sessions cannot justify session authority; unrelated until-revoked
-- grants may still authorize the same action.
theorem session_end_safety (s : State) (p : Principal) (id : Nat) :
    lifetimeOK (endSession s p id) p (.session id) = false ∧
    (endSession s p id).queue = [] := by simp [lifetimeOK, endSession, invalidate]

-- M8. Delivery reauthorizes the actual queued event; queue size is a run invariant.
theorem observation_safety {root picker : Principal} {log : List Fact} {s t : State}
    (run : Reachable root picker log s) {p e} (ok : deliver s p = some (e,t)) :
    e ∈ s.queue ∧ e.recipient = p ∧ e.epoch = s.epoch ∧
    authorized s p e.selector e.action = true ∧ s.queue.length ≤ queueLimit := by
  obtain ⟨hm,hr,he,ha⟩ := actual_delivery_sound s t p e ok
  exact ⟨hm,hr,he,ha,reachable_queue_bounded run⟩

-- M9. Spent consent cannot be resurrected by later transitions or another subject.
theorem consent_replay_safety {s t : State} {nonce : Nat}
    (spent : Spent s nonce) (later : Continues s t) (p : Principal) :
    redeem t p nonce = none := spent_denied spent later p

-- M10. Ordinary grant issuance changes no reservation.
theorem permissions_do_not_reserve {s t : State} {issuer g}
    (ok : install s issuer g = some t) : t.leases = s.leases :=
  issue_does_not_reserve _ _ _ _ ok

-- M11. A reachable reservation has one owner and one current fence per name.
theorem exclusive_reservation {root picker : Principal} {log : List Fact} {s : State}
    (run : Reachable root picker log s) (a b : Principal) (n : Name) (fa fb : Nat)
    (ha : leaseAuthorized s a n fa = true) (hb : leaseAuthorized s b n fb = true) :
    a = b ∧ fa = fb := exclusive_owners run a b n fa fb ha hb

-- M12. Death, arbitrary time passage and process restart together cannot free an
-- unresolved operation or beginOperation replacement work. No failure-detector hypothesis.
theorem unresolved_survives (m : Execution.Machine) (op : Execution.Operation)
    (pending : m.operation = some op) (departing p : Principal) (delta : Nat)
    (n : Name) (r fence budget : Nat) :
    let later := Execution.restart (Execution.depart (Execution.elapse m delta) departing)
    later.operation = some op ∧ Execution.beginOperation later p n r fence budget = none := by
  have kept : (Execution.restart (Execution.depart (Execution.elapse m delta) departing)).operation = some op := pending
  exact ⟨kept, Execution.unresolved_blocks kept _ _ _ _ _⟩

-- M13. Reset carries no ordinary authorization into the new fenced domain.
theorem reset_safety (root picker p : Principal) (sel : Selector) (r : Right) :
    authorized (reset root picker) p sel r = false := by simp [authorized, reset]

end Anana.Results
