import Broker
namespace Anana

-- The complete authorization witness, including live authenticated identity.
theorem authorization_sound (s : State) (p : Principal) (sel : Selector) (r : Right)
    (h : authorized s p sel r = true) :
    active s p = true ∧ ∃ g ∈ s.grants, permits s p sel r g = true := by
  unfold authorized at h
  split at h
  · simpa [Bool.and_eq_true, List.any_eq_true] using h
  · contradiction

theorem issue_denied (s : State) (p : Principal) (g : Grant)
    (h : canAdmin s p g.selector.name g.rights = false) : install s p g = none := by
  simp [install, h]

theorem revoke_denied (s : State) (i p : Principal) (sel : Selector) (r : Right)
    (h : canAdmin s i sel.name [r] = false) : revoke s i p sel r = none := by
  simp [revoke, h]

theorem delegation_denied (s : State) (p : Principal) (a : Admin)
    (h : canAdmin s p a.name a.rights = false) : delegate s p a = none := by
  simp [delegate, h]

theorem delegation_scope (s t : State) (p : Principal) (a : Admin)
    (h : delegate s p a = some t) : canAdmin s p a.name a.rights = true := by
  unfold delegate at h
  split at h <;> simp_all

theorem principal_isolation (s : State) (p : Principal) (sel : Selector) (r : Right) (g : Grant)
    (h : g.subject ≠ p) : permits s p sel r g = false := by
  simp [permits, targets, h]

theorem inactive_denied (s : State) (p : Principal) (sel : Selector) (r : Right)
    (h : active s p = false) : authorized s p sel r = false := by
  simp [authorized, h]

theorem snapshot_identity (s : State) (p : Principal) (n : Name) (action : Right) (o v : Object)
    (h : resolve s p (.snapshot n o) action = some v) : v = o := by
  unfold resolve at h
  split at h <;> simp_all

theorem selector_isolation (s : State) (p : Principal) (sel : Selector) (r : Right) (g : Grant)
    (h : g.selector ≠ sel) : permits s p sel r g = false := by
  simp [permits, targets, h]

theorem binding_preserves_authorization (s : State) (n : Name) (o : Option Object)
    (p : Principal) (sel : Selector) (r : Right) :
    authorized (bind s n o) p sel r = authorized s p sel r := by
  rfl

theorem snapshot_binding_independent (s : State) (p : Principal) (n changed : Name) (action : Right)
    (o : Object) (v : Option Object) :
    resolve (bind s changed v) p (.snapshot n o) action = resolve s p (.snapshot n o) action := by
  rfl

theorem read_ignores_reservations (s : State) (ls : List Lease) (p : Principal) (sel : Selector) (action : Right) :
    resolve { s with leases := ls } p sel action = resolve s p sel action := by rfl

theorem issue_does_not_reserve (s t : State) (p : Principal) (g : Grant)
    (h : install s p g = some t) : t.leases = s.leases := by
  unfold install at h
  split at h
  · cases h; rfl
  · simp_all

theorem publication_does_not_reserve (s t : State) (p : Principal) (n : Name) (action : Right) (o : Option Object)
    (h : invokeBinding s p n action o = some t) : t.leases = s.leases := by
  unfold invokeBinding at h
  split at h
  · cases h; rfl
  · simp_all

theorem delivery_sound (s : State) (p : Principal) (e : Event)
    (h : deliverable s p e = true) :
    e.recipient = p ∧ e.epoch = s.epoch ∧ authorized s p e.selector e.action = true := by
  simpa [deliverable, Bool.and_eq_true, and_assoc] using h

theorem old_epoch_denied (s : State) (p : Principal) (e : Event)
    (h : e.epoch ≠ s.epoch) : deliverable s p e = false := by
  simp [deliverable, h]

theorem environment_flush (s : State) (signals : List (Principal × Condition)) (suspended : List Principal) :
    (environment s signals suspended).queue = [] := by rfl

theorem session_flush (s : State) (p : Principal) (id : Nat) :
    (endSession s p id).queue = [] := by rfl

theorem retirement_flush (s : State) (p : Principal) : (retire s p).queue = [] := by rfl

theorem revoke_flush (s t : State) (i p : Principal) (sel : Selector) (r : Right)
    (h : revoke s i p sel r = some t) : t.queue = [] := by
  unfold revoke at h
  split at h
  · cases h; rfl
  · simp_all

theorem no_unfenced_reclamation (s : State) (p : Principal) (n : Name) (f : Nat) :
    reclaim s p n f false = none := by simp [reclaim]

theorem expiry_keeps_reservation (s : State) (d : Nat) : (tick s d).leases = s.leases := by rfl

theorem reset_no_grants (r p : Principal) : (reset r p).grants = [] := by rfl

theorem actual_delivery_sound (s t : State) (p : Principal) (e : Event)
    (h : deliver s p = some (e,t)) :
    e ∈ s.queue ∧ e.recipient = p ∧ e.epoch = s.epoch ∧
      authorized s p e.selector e.action = true := by
  unfold deliver at h
  split at h
  · contradiction
  · rename_i found hf
    have hm := List.mem_of_find?_eq_some hf
    have hd := List.find?_some hf
    cases h
    exact ⟨hm, delivery_sound s p e hd⟩

theorem enqueue_bounded (s t : State) (p : Principal) (sel : Selector) (action : Right) (v : Option Object)
    (h : enqueue s p sel action v = some t) : t.queue.length ≤ queueLimit := by
  unfold enqueue at h
  split at h
  · rename_i hc
    cases h
    simp only [Bool.and_eq_true, decide_eq_true_eq] at hc
    simp only [List.length_append, List.length_cons, List.length_nil]
    omega
  · contradiction

theorem named_binding_value (s : State) (p : Principal) (n : Name) (action : Right) (o : Object)
    (h : authorized s p (.named n) action = true) :
    resolve (bind s n (some o)) p (.named n) action = some o := by
  unfold resolve
  rw [binding_preserves_authorization, h]
  simp [current, bind]

theorem named_unbound (s : State) (p : Principal) (n : Name) (action : Right) :
    resolve (bind s n none) p (.named n) action = none := by
  unfold resolve
  split
  · simp only [current, bind]
    cases hf : (List.filter (fun b : Name × Object => b.1 != n) s.bindings).find? (fun b => b.1 == n) with
    | none => rfl
    | some b =>
      have hm := List.mem_filter.mp (List.mem_of_find?_eq_some hf)
      have he := List.find?_some hf
      simp_all
  · rfl

theorem read_denied (s : State) (p : Principal) (sel : Selector) (action : Right)
    (h : authorized s p sel action = false) : resolve s p sel action = none := by
  simp [resolve, h]

theorem edit_denied (s : State) (p : Principal) (n : Name) (action : Right) (o : Option Object)
    (h : authorized s p (.named n) action = false) : invokeBinding s p n action o = none := by
  simp [invokeBinding, h]

theorem subscribe_denied (s : State) (p : Principal) (sel : Selector) (action : Right) (v : Option Object)
    (h : authorized s p sel action = false) : enqueue s p sel action v = none := by
  simp [enqueue, h]

theorem picker_impersonation_denied (s : State) (p : Principal) (c : Consent)
    (h : p ≠ s.picker) : attest s p c = none := by
  simp [attest, h]

theorem replay_denied (s : State) (p : Principal) (nonce : Nat)
    (h : s.usedNonces.contains nonce = true) : redeem s p nonce = none := by
  unfold redeem
  split <;> simp_all

theorem consent_subject_sound (s t : State) (p : Principal) (nonce : Nat)
    (h : redeem s p nonce = some t) :
    ∃ c ∈ s.consents, c.requester = p ∧ c.grant.subject = p ∧
      t.grants = c.grant :: s.grants ∧ t.leases = s.leases := by
  unfold redeem at h
  split at h
  · contradiction
  · rename_i c hc
    have hm := List.mem_of_find?_eq_some hc
    have hp := List.find?_some hc
    split at h
    · rename_i hg
      cases h
      simp only [Bool.and_eq_true, beq_iff_eq, and_assoc] at hp hg
      exact ⟨c, hm, hp.2, hg.2.1, rfl, rfl⟩
    · contradiction

-- A non-root administrator must possess a matching scope and every requested right.
theorem admin_scope_witness (s : State) (p : Principal) (n : Name) (rs : List Right)
    (hn : p ≠ s.root) (h : canAdmin s p n rs = true) :
    ∃ a ∈ s.admins, a.subject = p ∧ a.name = n ∧ ∀ r ∈ rs, r ∈ a.rights := by
  unfold canAdmin at h
  split at h
  · simp [hn, Bool.and_eq_true, List.any_eq_true, List.all_eq_true, and_assoc] at h
    exact h.2
  · contradiction

theorem retired_inactive (s : State) (p : Principal) : active (retire s p) p = false := by
  simp [active, retire, invalidate]

theorem retired_authorization_denied (s : State) (p : Principal) (sel : Selector) (r : Right) :
    authorized (retire s p) p sel r = false := by
  exact inactive_denied _ _ _ _ (retired_inactive s p)

theorem environment_epoch (s : State) (signals : List (Principal × Condition)) (suspended : List Principal) :
    (environment s signals suspended).epoch = s.epoch + 1 := by rfl

theorem stale_event_after_environment (s : State) (p : Principal) (e : Event)
    (signals : List (Principal × Condition)) (suspended : List Principal) (h : e.epoch = s.epoch) :
    deliverable (environment s signals suspended) p e = false := by
  apply old_epoch_denied
  rw [environment_epoch, h]
  omega

theorem issued_nonce_not_reusable (s : State) (p : Principal) (c : Consent)
    (h : s.issuedNonces.contains c.nonce = true) : attest s p c = none := by
  have hm := List.contains_iff_mem.mp h
  simp [attest, hm]

theorem lease_inactive_denied (s : State) (p : Principal) (n : Name) (f : Nat)
    (h : active s p = false) : leaseAuthorized s p n f = false := by
  simp [leaseAuthorized, h]

theorem lease_authorization_sound (s : State) (p : Principal) (n : Name) (f : Nat)
    (h : leaseAuthorized s p n f = true) :
    active s p = true ∧ ∃ l ∈ s.leases,
      l.owner = p ∧ l.name = n ∧ l.fence = f ∧ s.clock < l.deadline := by
  simpa [leaseAuthorized, Bool.and_eq_true, List.any_eq_true, and_assoc] using h

theorem actual_read_authorized (s : State) (p : Principal) (sel : Selector) (action : Right) (o : Object)
    (h : resolve s p sel action = some o) : authorized s p sel action = true := by
  unfold resolve at h
  split at h <;> simp_all

variable {s t : State} {i p : Principal} {sel : Selector} {r : Right} {nonce : Nat}

theorem revoked_epoch_advanced (h : revoke s i p sel r = some t) :
    t.epoch = s.epoch + 1 := by
  simp only [revoke, Option.ite_none_right_eq_some, Option.some.injEq] at h
  obtain ⟨_, rfl⟩ := h
  rfl

theorem revoked_event_stale (recipient : Principal) (e : Event)
    (h : revoke s i p sel r = some t) (he : e.epoch = s.epoch) :
    deliverable t recipient e = false := by
  apply old_epoch_denied
  rw [revoked_epoch_advanced h, he]
  omega

theorem right_removed {g g' : Grant} (h : removeRight p sel r g = some g') :
    targets p sel r g' = false ∧ g'.subject = g.subject ∧
    { g' with rights := [] } = { g with rights := [] } ∧ g'.rights ⊆ g.rights := by
  unfold removeRight at h
  split at h
  · dsimp only at h
    split at h
    · contradiction
    · cases h
      simp [targets]
      exact fun _ hmem => (List.mem_filter.mp hmem).1
  · cases h
    simp_all

theorem revoked_right_denied (h : revoke s i p sel r = some t) :
    authorized t p sel r = false := by
  simp only [revoke, Option.ite_none_right_eq_some, Option.some.injEq] at h
  obtain ⟨_, rfl⟩ := h
  apply Bool.eq_false_iff.mpr
  intro ha
  obtain ⟨_, g, hg, hp⟩ := authorization_sound _ _ _ _ ha
  obtain ⟨_, _, he⟩ := List.mem_filterMap.mp hg
  have bad := (right_removed he).1
  simp [permits, bad] at hp

theorem revoked_pending_removed (h : revoke s i p sel r = some t) :
    ∀ c ∈ t.consents, targets p sel r c.grant = false := by
  simp only [revoke, Option.ite_none_right_eq_some, Option.some.injEq] at h
  obtain ⟨_, rfl⟩ := h
  simp [invalidate]

theorem withdraw_denied (hp : i ≠ s.picker) (hr : i ≠ s.root) :
    withdraw s i nonce = none := by simp [withdraw, hp, hr]

theorem withdrawal_sound (h : withdraw s i nonce = some t) :
    (i = s.picker ∨ i = s.root) ∧ redeem t p nonce = none ∧
    t.issuedNonces = s.issuedNonces ∧ t.grants = s.grants := by
  simp only [withdraw, Option.ite_none_right_eq_some, Option.some.injEq,
    Bool.and_eq_true, Bool.or_eq_true, beq_iff_eq] at h
  obtain ⟨⟨_, hi⟩, rfl⟩ := h
  refine ⟨hi, ?_, rfl, rfl⟩
  unfold redeem
  rw [List.find?_eq_none.mpr (by simp; grind)]

theorem revoke_admin_denied (n : Name) (h : i ≠ s.root) :
    revokeAdmin s i p n = none := by simp [revokeAdmin, h]

theorem admin_removed {n : Name} (rs : List Right) (hp : p ≠ s.root)
    (h : revokeAdmin s i p n = some t) :
    canAdmin t p n rs = false ∧ t.grants = s.grants := by
  simp only [revokeAdmin, Option.ite_none_right_eq_some, Option.some.injEq] at h
  obtain ⟨_, rfl⟩ := h
  simp [canAdmin, hp]
  grind

-- Catalog immutability is represented by one fixed function parameter, not an
-- unchecked hash or a mutable object table supplied by a caller.
theorem exact_content_identity {Value : Type} (catalog : Catalog Value)
    (s : State) (p : Principal) (n : Name) (o : Object) (action : Right) (value : Value)
    (ok : resolveContent catalog s p (.snapshot n o) action = some value) :
    value = catalog.value o := by
  unfold resolveContent resolve at ok
  split at ok <;> simp_all

end Anana
