import Proofs
namespace Anana

-- Ghost history, newest first. Only successful transitions extend a run.
-- Reads and rejections stutter. A fenced reset starts a separate run.
inductive Fact where
  | delegated (issuer : Principal) (a : Admin)
  | installed (issuer : Principal) (g : Grant)
  | attested (before : State) (issuer : Principal) (c : Consent)
  | redeemed (p : Principal) (nonce : Nat)
  | retired (p : Principal)
  | other

inductive Step (s : State) : Fact → State → Prop where
  | delegateOk (h : delegate s i a = some t) : Step s (.delegated i a) t
  | installOk (h : install s i g = some t) : Step s (.installed i g) t
  | attestOk (h : attest s i c = some t) : Step s (.attested s i c) t
  | redeemOk (h : redeem s p sid = some t) : Step s (.redeemed p sid) t
  | retireOk (p) : Step s (.retired p) (retire s p)
  | revokeOk (h : revoke s i p sel r = some t) : Step s .other t
  | stripOk (h : revokeAdmin s i p n = some t) : Step s .other t
  | withdrawOk (h : withdraw s i sid = some t) : Step s .other t
  | registerOk (h : register s p = some t) : Step s .other t
  | beginOk (h : beginSession s p sid = some t) : Step s .other t
  | endOk (p sid) : Step s .other (endSession s p sid)
  | bindOk (n v) : Step s .other (bind s n v)
  | invokeBindingOk (h : invokeBinding s p n r v = some t) : Step s .other t
  | environmentOk (signals suspended) : Step s .other (environment s signals suspended)
  | enqueueOk (h : enqueue s p sel r v = some t) : Step s .other t
  | deliverOk (h : deliver s p = some (e,t)) : Step s .other t
  | reserveOk (h : reserve s i p n d = some t) : Step s .other t
  | tickOk (d) : Step s .other (tick s d)
  | reclaimOk (h : reclaim s i n f b = some t) : Step s .other t

inductive Reachable (root picker : Principal) : List Fact → State → Prop where
  | boot (distinct : root.application ≠ picker.application) :
      Reachable root picker [] (reset root picker)
  | next : Reachable root picker log s → Step s f t → Reachable root picker (f :: log) t

variable {root picker : Principal} {log : List Fact} {s t : State} {f : Fact}

-- Prove preservation using the executable success branch in each case.
private theorem redeem_effect {p : Principal} {sid : Nat} (h : redeem s p sid = some t) :
    ∃ c ∈ s.consents, c.requester = p ∧ c.nonce = sid ∧
      t = { s with grants := c.grant :: s.grants,
                   consents := s.consents.filter (fun x => x.nonce != sid),
                   usedNonces := sid :: s.usedNonces } := by
  unfold redeem at h
  split at h
  · contradiction
  · rename_i c hc
    have he := List.find?_some hc
    simp only [Bool.and_eq_true, beq_iff_eq] at he
    split at h
    · cases h
      exact ⟨c, List.mem_of_find?_eq_some hc, he.2, he.1, rfl⟩
    · contradiction

-- Unfold only the outer transition. Keep the guards as hypotheses.
private theorem deliver_effect {p : Principal} {e : Event} (h : deliver s p = some (e,t)) :
    t = { s with queue := removeFirst e s.queue } := by
  unfold deliver at h
  split at h <;> cases h
  rfl

local macro "effects" : tactic => `(tactic|
  (case' redeemOk h => obtain ⟨_, _, _, _, he⟩ := redeem_effect h; subst_vars
   case' deliverOk h => have he := deliver_effect h; subst_vars
   all_goals
     try
       rename_i h
       simp only [delegate, install, attest, revoke, revokeAdmin, withdraw, register,
         beginSession, invokeBinding, enqueue, reserve, reclaim,
         Option.ite_none_right_eq_some, Option.some.injEq] at h
       obtain ⟨_, he⟩ := h
       subst_vars))

-- Retirement remains a tombstone across policy transitions. Execution restarts
-- reuse this state predicate without pretending to be a new generic boot run.
def RetirementSafe (s : State) : Prop := ∀ p ∈ s.retired, p ∉ s.live

theorem step_retired_monotonic (step : Step s f t) : s.retired ⊆ t.retired := by
  cases step
  effects
  all_goals try exact List.Subset.refl _
  simp [retire, invalidate]

theorem step_retirement_safe (step : Step s f t) (safe : RetirementSafe s) :
    RetirementSafe t := by
  cases step
  effects
  all_goals try exact safe
  all_goals
    simp_all [RetirementSafe, retire, invalidate, active] <;> grind

structure Isolated (s : State) (log : List Fact) : Prop where
  unique : s.live.Pairwise (fun p q => p.application ≠ q.application)
  dead : ∀ p ∈ s.retired, p ∉ s.live
  recorded : ∀ p, Fact.retired p ∈ log → p ∈ s.retired
  admins : ∀ a ∈ s.admins, a.subject ∈ s.live
  grants : ∀ g ∈ s.grants, g.subject ∈ s.live
  pending : ∀ c ∈ s.consents, c.grant.subject = c.requester ∧ c.requester ∈ s.live
  sessions : ∀ x ∈ s.sessions, x.1 ∈ s.live

theorem reachable_isolated (run : Reachable root picker log s) : Isolated s log := by
  induction run with
  | boot h => constructor <;> simp [reset, h]
  | @next log s f t _ step ih =>
    obtain ⟨hu, hd, hr, ha, hg, hc, hs⟩ := ih
    cases step
    effects
    all_goals
      try exact ⟨hu, hd, by intro p hp; exact hr p (by simpa using hp), ha, hg, hc, hs⟩
    all_goals
      try simp only [Bool.and_eq_true, beq_iff_eq, validGrant, active,
        List.contains_iff_mem] at *
      constructor <;> (try simp [retire, invalidate, endSession, List.mem_filterMap]) <;>
        first | assumption | grind [List.pairwise_cons, → right_removed]

theorem retired_stays_denied (run : Reachable root picker log s) (p : Principal)
    (h : Fact.retired p ∈ log) (sel : Selector) (r : Right) :
    authorized s p sel r = false ∧ canAdmin s p sel.name [r] = false := by
  have iso := reachable_isolated run
  have dead := iso.dead p (iso.recorded p h)
  simp [authorized, canAdmin, active, dead]

theorem registration_starts_empty (run : Reachable root picker log s) {p : Principal}
    (h : register s p = some t) :
    (∀ g ∈ t.grants, g.subject ≠ p) ∧ (∀ a ∈ t.admins, a.subject ≠ p) ∧
    (∀ c ∈ t.consents, c.requester ≠ p) ∧ (∀ x ∈ t.sessions, x.1 ≠ p) := by
  obtain ⟨_, _, _, ha, hg, hc, hs⟩ := reachable_isolated run
  simp only [register, Option.ite_none_right_eq_some, Option.some.injEq,
    Bool.and_eq_true, active, Bool.not_eq_true'] at h
  obtain ⟨_, rfl⟩ := h
  simp
  grind

-- A single actual root delegation in this run bounds the entire rights list.
def Bounded (root : Principal) (log : List Fact) (n : Name) (rs : List Right) : Prop :=
  ∃ a, Fact.delegated root a ∈ log ∧ a.name = n ∧ rs ⊆ a.rights

def Picked (picker : Principal) (log : List Fact) (c : Consent) : Prop :=
  ∃ b, Fact.attested b picker c ∈ log ∧ b.picker = picker ∧
    (picker, c.pickerSession) ∈ b.sessions ∧ validGrant b c.grant = true ∧
    c.grant.subject = c.requester

-- Revocation can subtract rights. All other fields must match the original.
def Sourced (root picker : Principal) (log : List Fact) (g : Grant) : Prop :=
  ∃ original : Grant, { g with rights := [] } = { original with rights := [] } ∧
    g.rights ⊆ original.rights ∧
    ((∃ i, Fact.installed i original ∈ log ∧
       (i = root ∨ Bounded root log original.selector.name original.rights)) ∨
     (∃ c, Picked picker log c ∧ c.grant = original ∧ Fact.redeemed c.requester c.nonce ∈ log))

structure Origins (root picker : Principal) (log : List Fact) (s : State) : Prop where
  kernel : s.root = root
  trusted : s.picker = picker
  scopes : ∀ a ∈ s.admins, Bounded root log a.name a.rights
  pending : ∀ c ∈ s.consents, Picked picker log c
  installed : ∀ g ∈ s.grants, Sourced root picker log g

private theorem Bounded.keep {n rs} (h : Bounded root log n rs) :
    Bounded root (f :: log) n rs := by
  obtain ⟨a, ha, hn, hs⟩ := h
  exact ⟨a, List.mem_cons_of_mem _ ha, hn, hs⟩

private theorem Picked.keep {c} (h : Picked picker log c) : Picked picker (f :: log) c := by
  obtain ⟨b, hb, hp⟩ := h
  exact ⟨b, List.mem_cons_of_mem _ hb, hp⟩

private theorem Origins.keep (h : Origins root picker log s) :
    Origins root picker (f :: log) s := by
  refine ⟨h.kernel, h.trusted, fun a ha => (h.scopes a ha).keep,
    fun c hc => (h.pending c hc).keep, ?_⟩
  intro g hg
  obtain ⟨o, he, hs, (⟨i, hi, hb⟩ | ⟨c, hc, hcg, hr⟩)⟩ := h.installed g hg
  · exact ⟨o, he, hs, .inl ⟨i, List.mem_cons_of_mem _ hi, hb.imp_right Bounded.keep⟩⟩
  · exact ⟨o, he, hs, .inr ⟨c, hc.keep, hcg, List.mem_cons_of_mem _ hr⟩⟩

theorem admin_origin (h : Origins root picker log s) {i n rs}
    (ok : canAdmin s i n rs = true) : i = root ∨ Bounded root log n rs := by
  by_cases hi : i = s.root
  · exact .inl (hi.trans h.kernel)
  obtain ⟨a, ha, _, hn, hs⟩ := admin_scope_witness s i n rs hi ok
  obtain ⟨b, hb, hbn, hbs⟩ := h.scopes a ha
  exact .inr ⟨b, hb, hbn.trans hn, fun _ hr => hbs (hs _ hr)⟩

theorem reachable_origins (run : Reachable root picker log s) :
    Origins root picker log s := by
  induction run with
  | boot => constructor <;> simp [reset]
  | @next log s f t _ step ih =>
    have kept := ih.keep (f := f)
    cases step
    effects
    all_goals try exact ⟨kept.kernel, kept.trusted, kept.scopes, kept.pending, kept.installed⟩
    case delegateOk i a h =>
      refine ⟨kept.kernel, kept.trusted, ?_, kept.pending, kept.installed⟩
      intro b hb
      rcases List.mem_cons.mp hb with rfl | hm
      · rcases admin_origin ih (Bool.and_eq_true _ _ |>.mp h).1 with hi | bound
        · exact ⟨b, by simp [hi], rfl, List.Subset.refl _⟩
        · exact bound.keep
      · exact kept.scopes b hm
    case installOk i g h =>
      refine ⟨kept.kernel, kept.trusted, kept.scopes, kept.pending, ?_⟩
      intro b hb
      rcases List.mem_cons.mp hb with rfl | hm
      · exact ⟨b, rfl, List.Subset.refl _, .inl ⟨i, by simp,
          admin_origin kept (Bool.and_eq_true _ _ |>.mp h).1⟩⟩
      · exact kept.installed b hm
    case attestOk i c h =>
      refine ⟨kept.kernel, kept.trusted, kept.scopes, ?_, kept.installed⟩
      intro b hb
      rcases List.mem_cons.mp hb with rfl | hm
      · simp only [Bool.and_eq_true, List.contains_iff_mem, beq_iff_eq] at h
        refine ⟨s, ?_, ih.trusted, ?_⟩ <;> have := ih.trusted <;> grind
      · exact kept.pending b hm
    case redeemOk =>
      refine ⟨kept.kernel, kept.trusted, kept.scopes,
        fun c hc => kept.pending c (List.mem_filter.mp hc).1, ?_⟩
      intro g hg
      rcases List.mem_cons.mp hg with rfl | hm
      · rename_i c hc _
        exact ⟨c.grant, rfl, List.Subset.refl _, .inr ⟨c, kept.pending c hc, rfl, by simp⟩⟩
      · exact kept.installed g hm
    case revokeOk =>
      refine ⟨kept.kernel, kept.trusted, kept.scopes,
        fun c hc => kept.pending c (List.mem_filter.mp hc).1, ?_⟩
      intro g hg
      obtain ⟨prior, hm, removed⟩ := List.mem_filterMap.mp hg
      obtain ⟨_, _, he, hs⟩ := right_removed removed
      obtain ⟨o, ho, sub, origin⟩ := kept.installed prior hm
      exact ⟨o, he.trans ho, fun _ hr => sub (hs hr), origin⟩
    all_goals
      obtain ⟨hk, ht, ha, hc, hg⟩ := kept
      constructor <;> (try simp [retire, invalidate, endSession]) <;> first | assumption | grind

theorem authorized_origin (run : Reachable root picker log s) {p sel r}
    (ok : authorized s p sel r = true) :
    active s p = true ∧ ∃ g ∈ s.grants, permits s p sel r g = true ∧ Sourced root picker log g := by
  obtain ⟨ha, g, hg, hp⟩ := authorization_sound s p sel r ok
  exact ⟨ha, g, hg, hp, (reachable_origins run).installed g hg⟩

-- Pending nonces identify one decision. Removed decisions cannot be reinserted.
def UniquePending (s : State) : Prop :=
  ∀ c ∈ s.consents, c.nonce ∈ s.issuedNonces ∧
    ∀ d ∈ s.consents, d.nonce = c.nonce → d = c

theorem pending_unique (run : Reachable root picker log s) : UniquePending s := by
  induction run with
  | boot => simp [UniquePending, reset]
  | next _ step ih =>
    cases step
    effects
    all_goals try exact ih
    all_goals
      unfold UniquePending at *
      try simp only [Bool.and_eq_true, Bool.not_eq_true', List.contains_iff_mem] at *
      simp [retire, invalidate, endSession]
      grind

def Spent (s : State) (nonce : Nat) : Prop :=
  nonce ∈ s.issuedNonces ∧ ∀ c ∈ s.consents, c.nonce ≠ nonce

inductive Continues (start : State) : State → Prop where
  | here : Continues start start
  | next {s t : State} {f : Fact} : Continues start s → Step s f t → Continues start t

theorem spent_forever {nonce} (spent : Spent s nonce) (later : Continues s t) :
    Spent t nonce := by
  induction later with
  | here => exact spent
  | next _ step ih =>
    cases step
    effects
    all_goals try exact ih
    all_goals
      unfold Spent at *
      try simp only [Bool.and_eq_true, Bool.not_eq_true', List.contains_iff_mem] at *
      simp [retire, invalidate, endSession]
      grind

theorem spent_denied {nonce} (spent : Spent s nonce) (later : Continues s t) (p : Principal) :
    redeem t p nonce = none := by
  have h := (spent_forever spent later).2
  unfold redeem
  rw [List.find?_eq_none.mpr (by simp; grind)]

theorem revoked_nonce_spent {i p sel r c} (run : Reachable root picker log s)
    (pending : c ∈ s.consents) (hit : targets p sel r c.grant = true)
    (ok : revoke s i p sel r = some t) : Spent t c.nonce := by
  obtain ⟨issued, unique⟩ := pending_unique run c pending
  simp only [revoke, Option.ite_none_right_eq_some, Option.some.injEq] at ok
  obtain ⟨_, rfl⟩ := ok
  refine ⟨issued, ?_⟩
  simp [invalidate]
  grind

theorem withdrawn_nonce_spent {i c} (run : Reachable root picker log s)
    (pending : c ∈ s.consents) (ok : withdraw s i c.nonce = some t) : Spent t c.nonce := by
  simp only [withdraw, Option.ite_none_right_eq_some, Option.some.injEq] at ok
  obtain ⟨_, rfl⟩ := ok
  exact ⟨(pending_unique run c pending).1, by simp⟩

theorem redeemed_nonce_spent {p nonce} (run : Reachable root picker log s)
    (ok : redeem s p nonce = some t) : Spent t nonce := by
  obtain ⟨c, pending, _, rfl, rfl⟩ := redeem_effect ok
  exact ⟨(pending_unique run c pending).1, by simp⟩

-- Capacity holds across every successful transition, not just enqueue.
private theorem removeFirst_length (e : Event) (q : List Event) :
    (removeFirst e q).length ≤ q.length := by
  induction q with
  | nil => simp [removeFirst]
  | cons x xs ih =>
    simp only [removeFirst]
    split <;> simp <;> omega

theorem reachable_queue_bounded (run : Reachable root picker log s) :
    s.queue.length ≤ queueLimit := by
  induction run with
  | boot => simp [reset, queueLimit]
  | next _ step ih =>
    cases step
    case enqueueOk h => exact enqueue_bounded _ _ _ _ _ _ h
    effects
    all_goals try exact ih
    case deliverOk => exact Nat.le_trans (removeFirst_length _ _) ih
    all_goals simp [retire, endSession, environment, invalidate, queueLimit]

-- Only reserve allocates a new fence. It cannot allocate an occupied name,
-- and the high-water counter is never reset within a run.
structure Reservations (s : State) : Prop where
  names : ∀ a ∈ s.leases, ∀ b ∈ s.leases, a.name = b.name → a = b
  fences : ∀ a ∈ s.leases, ∀ b ∈ s.leases, a.fence = b.fence → a = b
  allocated : ∀ a ∈ s.leases, a.fence < s.nextFence

theorem reachable_reservations (run : Reachable root picker log s) : Reservations s := by
  induction run with
  | boot => constructor <;> simp [reset]
  | next _ step ih =>
    obtain ⟨hn, hf, ha⟩ := ih
    cases step
    effects
    all_goals try exact ⟨hn, hf, ha⟩
    case reserveOk h =>
      simp only [Bool.and_eq_true, Bool.not_eq_true', List.any_eq_false,
        beq_iff_eq] at h
      constructor <;> simp only [List.mem_cons] <;> grind
    case reclaimOk =>
      constructor <;> simp only [List.mem_filter] <;> grind

theorem exclusive_owners (run : Reachable root picker log s)
    (a b : Principal) (n : Name) (fa fb : Nat)
    (ha : leaseAuthorized s a n fa = true) (hb : leaseAuthorized s b n fb = true) :
    a = b ∧ fa = fb := by
  obtain ⟨_, x, hx, hxa, hxn, hxf, _⟩ := lease_authorization_sound _ _ _ _ ha
  obtain ⟨_, y, hy, hyb, hyn, hyf, _⟩ := lease_authorization_sound _ _ _ _ hb
  have eq := (reachable_reservations run).names x hx y hy (hxn.trans hyn.symm)
  subst y
  exact ⟨hxa.symm.trans hyb, hxf.symm.trans hyf⟩

-- A spent fence lies below the allocation counter and has no remaining lease.
def SpentFence (s : State) (fence : Nat) : Prop :=
  fence < s.nextFence ∧ ∀ l ∈ s.leases, l.fence ≠ fence

theorem spent_fence_forever {fence} (spent : SpentFence s fence)
    (later : Continues s t) : SpentFence t fence := by
  induction later with
  | here => exact spent
  | next _ step ih =>
    cases step
    effects
    all_goals try exact ih
    all_goals unfold SpentFence at *
    case reserveOk => simp only [List.mem_cons]; grind
    case reclaimOk => simp only [List.mem_filter]; grind

theorem reclaimed_fence_spent (run : Reachable root picker log s) {i n fence ack}
    (ok : reclaim s i n fence ack = some t) : SpentFence t fence := by
  have inv := reachable_reservations run
  simp only [reclaim, Option.ite_none_right_eq_some, Option.some.injEq,
    Bool.and_eq_true, List.any_eq_true, beq_iff_eq] at ok
  obtain ⟨⟨_, l, hl, hguard⟩, rfl⟩ := ok
  have hn : l.name = n := hguard.1.1
  have hf : l.fence = fence := hguard.1.2
  refine ⟨by simpa [hf] using inv.allocated l hl, ?_⟩
  intro k hk eq
  have hkm := List.mem_filter.mp hk
  have same := inv.fences l hl k hkm.1 (hf.trans eq.symm)
  subst k
  simpa [hn] using hkm.2

theorem spent_fence_denied {fence} (spent : SpentFence s fence)
    (later : Continues s t) (p : Principal) (n : Name) (ack : Bool) :
    leaseAuthorized t p n fence = false ∧ reclaim t p n fence ack = none := by
  have absent := (spent_fence_forever spent later).2
  constructor
  · apply Bool.eq_false_iff.mpr
    intro h
    obtain ⟨_, l, hl, _, _, hf, _⟩ := lease_authorization_sound _ _ _ _ h
    exact absent l hl hf
  · unfold reclaim
    split
    · rename_i h
      simp only [Bool.and_eq_true, List.any_eq_true, beq_iff_eq] at h
      obtain ⟨_, l, hl, hg⟩ := h
      exact False.elim (absent l hl hg.1.2)
    · rfl

end Anana
