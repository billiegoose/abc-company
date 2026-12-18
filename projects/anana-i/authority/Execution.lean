import Lifecycle

namespace Anana.Execution

-- One global execution lane is a deliberate conservative bound. Permissions
-- remain reusable; only exclusive side effects occupy this lane.
structure Operation where
  id : Nat
  owner : Principal
  name : Name
  fence : Nat
  action : Right
  deadline : Nat
  deriving DecidableEq, Repr

structure Machine where
  policy : State
  operation : Option Operation := none
  draining : List Name := []
  nextOperation : Nat := 1
  deriving Repr

def beginOperation (m : Machine) (p : Principal) (n : Name) (r fence budget : Nat) : Option Machine :=
  if authorized m.policy p (.named n) r && leaseAuthorized m.policy p n fence &&
     !m.draining.contains n && m.operation.isNone && budget > 0 then
    some { m with operation := some ⟨m.nextOperation,p,n,fence,r,m.policy.clock + budget⟩,
                  nextOperation := m.nextOperation + 1 }
  else none

-- Trusted policy transition: inhibit new admission, retain already admitted work.
def drain (m : Machine) (n : Name) : Machine :=
  { m with draining := n :: m.draining }

def revokeUse (m : Machine) (issuer p : Principal) (sel : Selector) (r : Right) : Option Machine :=
  (revoke m.policy issuer p sel r).map (fun s => drain { m with policy := s } sel.name)

-- Completion evidence must come from a trusted enforcement adapter after all
-- handles, descendants and device work are drained; a client claim is insufficient.
def complete (m : Machine) (p : Principal) (reference : Operation) (quiescent : Bool) : Option Machine :=
  if active m.policy p && reference.owner == p && m.operation == some reference && quiescent then
    some { m with operation := none }
  else none

def elapse (m : Machine) (delta : Nat) : Machine :=
  { m with policy := tick m.policy delta }

def depart (m : Machine) (p : Principal) : Machine :=
  { m with policy := retire m.policy p }

-- The root receives evidence from a trusted fencer/reconciler. Only this entry
-- removes a reservation together with unresolved work, including a dead owner.
def reconcile (m : Machine) (issuer : Principal) (n : Name) (fence : Nat)
    (quiescent : Bool) : Option Machine :=
  if active m.policy issuer && issuer == m.policy.root && quiescent &&
     m.policy.leases.any (fun l => l.name == n && l.fence == fence) &&
     (m.operation.all (fun op => op.name == n && op.fence == fence)) then
    some { m with policy := { m.policy with leases := m.policy.leases.filter (fun l => l.name != n) },
                  operation := none, draining := m.draining.filter (· != n) }
  else none

-- An unfenced process restart drops volatile authority, preserves interlocks and
-- allocation high-water marks. Trusted identities survive only while still live
-- and not retired; restart cannot reinstall root or picker. Recovery of retired
-- boot authorities requires a fresh fenced domain with fresh trusted identities.
def restart (m : Machine) : Machine :=
  { m with policy := { reset m.policy.root m.policy.picker with
      live := m.policy.live.filter (fun p =>
        (p == m.policy.root || p == m.policy.picker) && !m.policy.retired.contains p)
      leases := m.policy.leases, nextFence := m.policy.nextFence, clock := m.policy.clock
      retired := m.policy.live.filter (fun p => p != m.policy.root && p != m.policy.picker) ++ m.policy.retired
      issuedNonces := m.policy.issuedNonces, usedNonces := m.policy.usedNonces
      usedSessions := m.policy.usedSessions } }

-- This holds even for inconsistent input: restart never makes a tombstoned
-- identity live and retires every previously live non-bootstrap principal.
theorem restart_retirement_safe (m : Machine) : RetirementSafe (restart m).policy := by
  simp only [RetirementSafe, restart, List.mem_append, List.mem_filter,
    Bool.and_eq_true, Bool.or_eq_true, Bool.not_eq_true', beq_iff_eq, bne_iff_ne]
  grind

-- Supporting transition facts.
theorem admission_effect {m t : Machine} {p n r f b}
    (h : beginOperation m p n r f b = some t) :
    t.operation = some ⟨m.nextOperation,p,n,f,r,m.policy.clock + b⟩ ∧
    t.nextOperation = m.nextOperation + 1 ∧ t.policy = m.policy := by
  unfold beginOperation at h
  split at h
  · cases h; exact ⟨rfl,rfl,rfl⟩
  · contradiction

theorem admission_authorized {m t : Machine} {p n r f b}
    (h : beginOperation m p n r f b = some t) :
    authorized m.policy p (.named n) r = true ∧
    leaseAuthorized m.policy p n f = true ∧ m.operation = none ∧ n ∉ m.draining := by
  unfold beginOperation at h
  split at h
  · rename_i guard
    simp only [Bool.and_eq_true, Bool.not_eq_true',
      Option.isNone_iff_eq_none] at guard
    rcases guard with ⟨⟨⟨⟨permission,lease⟩,noDrain⟩,empty⟩,_⟩
    exact ⟨permission,lease,empty,by simpa using noDrain⟩
  · contradiction

theorem unresolved_blocks {m : Machine} {op : Operation} (h : m.operation = some op)
    (p n r f b) : beginOperation m p n r f b = none := by simp [beginOperation, h]

theorem drained_blocks (m : Machine) (n : Name) (p r f b) :
    beginOperation (drain m n) p n r f b = none := by simp [beginOperation, drain]

theorem expiry_preserves_unresolved (m : Machine) (delta : Nat) :
    (elapse m delta).operation = m.operation ∧
    (elapse m delta).policy.leases = m.policy.leases := by exact ⟨rfl,rfl⟩

theorem death_preserves_unresolved (m : Machine) (p : Principal) :
    (depart m p).operation = m.operation ∧
    (depart m p).policy.leases = m.policy.leases := by exact ⟨rfl,rfl⟩

theorem restart_safety (m : Machine) (p : Principal) (sel : Selector) (r : Right) :
    (restart m).operation = m.operation ∧
    (restart m).policy.leases = m.policy.leases ∧
    authorized (restart m).policy p sel r = false := by
  simp [restart, reset, authorized]

theorem stale_completion_denied (m : Machine) (p : Principal) (op : Operation)
    (ack : Bool) (h : m.operation ≠ some op) : complete m p op ack = none := by
  simp [complete, h]

theorem no_unfenced_completion (m : Machine) (p : Principal) (op : Operation) :
    complete m p op false = none := by simp [complete]

theorem no_unfenced_reconciliation (m : Machine) (p : Principal) (n : Name) (f : Nat) :
    reconcile m p n f false = none := by simp [reconcile]

theorem reconciliation_evidence {m t : Machine} {p n f ack}
    (h : reconcile m p n f ack = some t) :
    p = m.policy.root ∧ ack = true ∧ t.operation = none ∧
    ∀ l ∈ t.policy.leases, l.name ≠ n := by
  unfold reconcile at h
  split at h
  · rename_i guard
    cases h
    simp only [Bool.and_eq_true, beq_iff_eq] at guard
    exact ⟨guard.1.1.1.2, guard.1.1.2, rfl, by simp⟩
  · contradiction

-- Only successful admission increases the operation counter. The relation
-- includes arbitrary generic policy steps, expiry, death and process restart.
inductive Step (m : Machine) : Machine → Prop where
  | policy (h : Anana.Step m.policy fact s) : Step m { m with policy := s }
  | beginOperation (h : beginOperation m p n r f b = some t) : Step m t
  | complete (h : complete m p op ack = some t) : Step m t
  | drain (n) : Step m (drain m n)
  | reconcile (h : reconcile m p n f ack = some t) : Step m t
  | restart : Step m (restart m)

inductive Reachable : Machine → Prop where
  | boot (root picker) : Reachable ⟨reset root picker, none, [], 1⟩
  | next : Reachable m → Step m t → Reachable t

theorem step_retired_monotonic {m t : Machine} (step : Step m t) :
    m.policy.retired ⊆ t.policy.retired := by
  cases step
  case policy h => exact Anana.step_retired_monotonic h
  case beginOperation h => rw [(admission_effect h).2.2]; exact List.Subset.refl _
  case drain => exact List.Subset.refl _
  case restart => simp [restart]
  case complete h => unfold complete at h; split at h <;> cases h; exact List.Subset.refl _
  case reconcile h => unfold reconcile at h; split at h <;> cases h; exact List.Subset.refl _

theorem reachable_retirement_safe {m : Machine} (run : Reachable m) : RetirementSafe m.policy := by
  induction run with
  | boot => simp [RetirementSafe, reset]
  | next _ step ih =>
    cases step
    case policy h => exact Anana.step_retirement_safe h ih
    case beginOperation h => rw [(admission_effect h).2.2]; exact ih
    case drain => exact ih
    case restart => exact restart_retirement_safe _
    case complete h => unfold complete at h; split at h <;> cases h; exact ih
    case reconcile h => unfold reconcile at h; split at h <;> cases h; exact ih

theorem operation_below_counter {m : Machine} (run : Reachable m) :
    ∀ op ∈ m.operation, op.id < m.nextOperation := by
  induction run with
  | boot => simp
  | next _ step ih =>
    cases step
    case policy => exact ih
    case beginOperation h =>
      obtain ⟨ho, hn, _⟩ := admission_effect h
      simp [ho, hn]
    case drain => exact ih
    case restart => exact ih
    case complete h => unfold complete at h; split at h <;> cases h; simp
    case reconcile h => unfold reconcile at h; split at h <;> cases h; simp

-- A completed reference cannot equal any subsequently allocated operation.
theorem fresh_operation_id {m t : Machine} (run : Reachable m) {old : Operation}
    (present : old ∈ m.operation) {p n r f b}
    (h : beginOperation { m with operation := none } p n r f b = some t) :
    ∀ fresh ∈ t.operation, fresh.id ≠ old.id := by
  have bound := operation_below_counter run old present
  obtain ⟨ho, _, _⟩ := admission_effect h
  simp only [ho, Option.mem_def, Option.some.injEq]
  intro fresh eq
  cases eq
  dsimp
  omega

-- No later transition can recycle a completed operation identifier.
def SpentOperation (m : Machine) (id : Nat) : Prop :=
  id < m.nextOperation ∧ ∀ op ∈ m.operation, op.id ≠ id

inductive Continues (start : Machine) : Machine → Prop where
  | here : Continues start start
  | next : Continues start m → Step m t → Continues start t

-- Unlike the generic-run theorem, this covers execution continuations containing
-- arbitrary policy steps and any number of unfenced restarts, including when
-- the retired principal is root or picker.
theorem retired_authority_stays_denied {m t : Machine} (run : Reachable m)
    {p : Principal} (retired : p ∈ m.policy.retired) (later : Continues m t)
    (sel : Selector) (action : Right) :
    active t.policy p = false ∧ authorized t.policy p sel action = false ∧
    canAdmin t.policy p sel.name [action] = false := by
  have preservation : Reachable t ∧ p ∈ t.policy.retired := by
    induction later with
    | here => exact ⟨run,retired⟩
    | next _ step ih => exact ⟨.next ih.1 step,step_retired_monotonic step ih.2⟩
  have dead := reachable_retirement_safe preservation.1 p preservation.2
  simp [active, authorized, canAdmin, dead]

theorem spent_operation_forever {m t : Machine} {id : Nat}
    (spent : SpentOperation m id) (later : Continues m t) : SpentOperation t id := by
  induction later with
  | here => exact spent
  | next _ step ih =>
    cases step
    case policy => exact ih
    case drain => exact ih
    case restart => exact ih
    case beginOperation h =>
      obtain ⟨ho, hn, _⟩ := admission_effect h
      simp only [SpentOperation, ho, hn, Option.mem_def, Option.some.injEq]
      have bound := ih.1
      constructor
      · omega
      · intro op eq
        cases eq
        dsimp
        have := ih.1
        omega
    case complete h =>
      unfold complete at h
      split at h
      · cases h; exact ⟨ih.1, by simp⟩
      · contradiction
    case reconcile h =>
      unfold reconcile at h
      split at h
      · cases h; exact ⟨ih.1, by simp⟩
      · contradiction

theorem completed_operation_spent {m t : Machine} (run : Reachable m) {p op ack}
    (h : complete m p op ack = some t) : SpentOperation t op.id := by
  unfold complete at h
  split at h
  · rename_i guard
    simp only [Bool.and_eq_true, beq_iff_eq] at guard
    have bound := operation_below_counter run op (by simp [guard.1.2])
    cases h
    exact ⟨bound, by simp⟩
  · contradiction

theorem stale_operation_forever {m t : Machine} {id : Nat}
    (spent : SpentOperation m id) (later : Continues m t) (p : Principal)
    (reference : Operation) (same : reference.id = id) (ack : Bool) :
    complete t p reference ack = none := by
  apply stale_completion_denied
  intro h
  have bad := (spent_operation_forever spent later).2 reference (by simp [h])
  exact bad same

end Anana.Execution
