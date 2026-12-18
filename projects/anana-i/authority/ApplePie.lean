import Execution

namespace Anana.ApplePie
open Execution

-- Domain vocabulary lives here, never in the authority kernel.
def lab : Name := ⟨⟨1⟩,"basys3-and-cameras"⟩
def fpga : Right := 0
def camera : Right := 1

inductive Kind where
  | agent | shell | application
  deriving DecidableEq, Repr

structure Client where
  principal : Principal
  kind : Kind
  -- Trusted ingress results, not caller-supplied assertions.
  authenticated : Bool
  processLive : Bool := true
  deriving DecidableEq, Repr

structure Ticket where
  id : Nat
  client : Client
  expires : Nat
  deriving DecidableEq, Repr

structure Holder where
  client : Client
  fence : Nat
  since : Nat
  releasing : Bool := false
  used : Bool := false
  deriving DecidableEq, Repr

structure Lab where
  machine : Machine
  authorized : Bool := false
  registered : List Nat := []
  shells : List Principal := []
  waiters : List Ticket := []
  holder : Option Holder := none
  idleSince : Option Nat := none
  nextTicket : Nat := 1
  retiredTickets : List Nat := []
  deriving Repr

def eligible (l : Lab) (c : Client) : Bool :=
  active l.machine.policy c.principal && c.authenticated && c.processLive &&
  match c.kind with
  | .agent => true -- cooperative same-account route, not hardware attestation
  | .shell => l.shells.contains c.principal
  | .application => l.registered.contains c.principal.application

def registerApplication (l : Lab) (issuer : Principal) (id : Nat) : Option Lab :=
  if active l.machine.policy issuer && issuer == l.machine.policy.root then
    some { l with registered := id :: l.registered }
  else none

def authorizeShell (l : Lab) (issuer : Principal) (c : Client) : Option Lab :=
  if l.authorized && active l.machine.policy issuer && issuer == l.machine.policy.root &&
     c.kind == .shell && c.authenticated && c.processLive then
    some { l with shells := c.principal :: l.shells }
  else none

def authorize (l : Lab) : Lab := { l with authorized := true }

def join (l : Lab) (c : Client) : Option (Ticket × Lab) :=
  if l.authorized && eligible l c && l.waiters.length < 8 then
    let ticket := { id := l.nextTicket, client := c, expires := l.machine.policy.clock + 30 : Ticket }
    some (ticket, { l with waiters := l.waiters ++ [ticket], nextTicket := l.nextTicket + 1 })
  else none

def refresh (l : Lab) (c : Client) (id : Nat) : Option Lab :=
  if l.waiters.any (fun t => t.id == id && t.client == c && l.machine.policy.clock < t.expires) then
    some { l with waiters := l.waiters.map (fun t =>
      if t.id == id then { t with expires := l.machine.policy.clock + 30 } else t) }
  else none

def cancel (l : Lab) (c : Client) (id : Nat) : Option Lab :=
  if l.waiters.any (fun t => t.id == id && t.client == c) then
    some { l with waiters := l.waiters.filter (fun t => t.id != id), retiredTickets := id :: l.retiredTickets }
  else none

-- The production protocol joins and claims in one serialized request. Splitting
-- them here exposes FIFO. duration is the model's explicit reservation horizon;
-- production agents have no such fixed checkout lifetime (see audit).
def claim (l : Lab) (c : Client) (id duration : Nat) : Option Lab := do
  let head ← l.waiters.head?
  if l.authorized && eligible l c && l.holder.isNone && l.machine.operation.isNone &&
     head.id == id && head.client == c && l.machine.policy.clock < head.expires then
    let rights := if c.kind == .application then [fpga] else [fpga,camera]
    let grant : Grant := ⟨c.principal,.named lab,rights,[],.untilRevoked⟩
    let policy ← install l.machine.policy l.machine.policy.root grant
    let policy ← reserve policy policy.root c.principal lab duration
    let holder : Holder := ⟨c, l.machine.policy.nextFence, l.machine.policy.clock, false, false⟩
    pure { l with machine := { l.machine with policy }, holder := some holder,
                  waiters := l.waiters.tail, idleSince := none }
  else none

-- Native camera checks remain independent of lab authorization. They are trusted
-- endpoint evidence (role assignment/connection, automation allowlist, macOS TCC).
structure CameraGate where
  roleEnabled : Bool
  connected : Bool
  macOSAllowed : Bool
  deriving Repr

def start (l : Lab) (c : Client) (action budget : Nat) (gate : CameraGate) : Option Lab := do
  let h ← l.holder
  if l.authorized && eligible l c && h.client == c && !h.releasing &&
     !(l.waiters.length > 0 && l.machine.policy.clock >= h.since + 600) &&
     (action == fpga || action == camera) &&
     (if c.kind == .application then action == fpga && !h.used else true) &&
     (if action == camera then gate.roleEnabled && gate.connected && gate.macOSAllowed else true) &&
     budget > 0 && budget <= 3600 then
    let machine ← beginOperation l.machine c.principal lab action h.fence (if action == camera then 20 else budget)
    pure { l with machine, holder := some { h with used := true } }
  else none

def checkIn (l : Lab) : Lab :=
  { l with holder := l.holder.map (fun h => { h with releasing := true }),
           machine := drain l.machine lab }

def revokeAuthorization (l : Lab) : Lab :=
  { checkIn l with
    authorized := false
    shells := []
    waiters := []
    retiredTickets := l.waiters.map Ticket.id ++ l.retiredTickets }

def revokeApplication (l : Lab) (issuer : Principal) (p : Principal) : Option Lab :=
  if active l.machine.policy issuer && issuer == l.machine.policy.root then
    (revoke l.machine.policy issuer p (.named lab) fpga).map (fun policy => { l with
      registered := l.registered.filter (· != p.application)
      machine := { l.machine with policy }
      waiters := l.waiters.filter (fun t => t.client.principal.application != p.application)
      holder := l.holder.map (fun h => if h.client.principal.application == p.application
        then { h with releasing := true } else h) })
  else none

-- Safe policy reconciliation. Expiry/death never clear an unresolved operation.
-- Match current contested-tenure accounting: consult the pre-expiration queue
-- only while no operation is active. Expired waiters are not remembered as a
-- future handoff obligation while an operation drains.
def advance (l : Lab) (delta : Nat) : Lab := Id.run do
  let mut l := { l with machine := elapse l.machine delta }
  let now := l.machine.policy.clock
  let living := l.waiters.filter (fun t => t.client.processLive)
  let lastExpiry := living.foldl (fun latest t => max latest t.expires) 0
  let expired := l.waiters.filter (fun t => t.expires <= now || !t.client.processLive)
  let waiting := living.filter (fun t => now < t.expires)
  if let some h := l.holder then
    let contested := l.machine.operation.isNone && now >= h.since + 600 && lastExpiry > h.since + 600
    let appLifetime := h.client.kind == .application && l.machine.operation.isNone && now >= h.since + 30
    let releasing := h.releasing || contested || appLifetime || !h.client.processLive
    l := { l with holder := some { h with releasing } }
    if releasing && l.machine.operation.isNone then
      if let some machine := reconcile l.machine l.machine.policy.root lab h.fence true then
        l := { l with machine, holder := none }
  l := { l with waiters := waiting, retiredTickets := expired.map Ticket.id ++ l.retiredTickets }
  if !l.authorized || l.holder.isSome || l.machine.operation.isSome || !l.waiters.isEmpty then
    return { l with idleSince := none }
  else
    let since : Nat := l.idleSince.getD (if lastExpiry > 0 then lastExpiry else now)
    if now >= since + 3600 then
      return { l with authorized := false, shells := [], idleSince := none }
    return { l with idleSince := some since }

def finish (l : Lab) (c : Client) (op : Operation) (quiescent : Bool) : Option Lab :=
  (complete l.machine c.principal op quiescent).map (fun machine => { l with machine })

def restart (l : Lab) : Lab :=
  { l with
    machine := Execution.restart l.machine
    authorized := false
    holder := none
    waiters := []
    shells := []
    idleSince := none }

-- Faithful projection of broker.py:167-174. This is intentionally NOT the safe
-- reconciliation path. The false evidence is journaled by the real implementation.
def currentExpiryProjection (m : Machine) (executorExited : Bool) : Machine :=
  match m.operation with
  | none => m
  | some op => if executorExited || m.policy.clock >= op.deadline + 1200 then
      { m with operation := none, policy := { m.policy with leases := [] } }
    else m

inductive Outcome where
  | attempted | committed | verified | noOp | failed | uncertain
  deriving DecidableEq, Repr

def establishesWrite : Outcome → Bool
  | .committed | .verified => true
  | _ => false

-- Adapter properties: the safety theorems reuse the generic kernel.
theorem registration_is_not_authorization {l t : Lab} {issuer id}
    (h : registerApplication l issuer id = some t) : t.authorized = l.authorized := by
  unfold registerApplication at h
  split at h <;> cases h
  rfl

theorem revoke_blocks_start (l : Lab) (c : Client) (r b : Nat) (gate : CameraGate) :
    start (revokeAuthorization l) c r b gate = none := by
  simp [start, revokeAuthorization, checkIn]

theorem fifo_no_bypass (l : Lab) (c : Client) (id duration : Nat)
    (h : (l.waiters.head?).all (fun t => t.id != id) = true) :
    claim l c id duration = none := by
  unfold claim
  cases he : l.waiters.head? with
  | none => simp
  | some head =>
    simp only [he, Option.all_some, bne_iff_ne] at h
    simp [h]

theorem camera_requires_macOS (l : Lab) (c : Client) (budget : Nat) (role connected : Bool) :
    start l c camera budget ⟨role,connected,false⟩ = none := by
  unfold start
  cases l.holder <;> simp [camera, fpga]

theorem app_cannot_capture (l : Lab) (c : Client) (budget : Nat) (gate : CameraGate)
    (h : c.kind = .application) : start l c camera budget gate = none := by
  unfold start
  cases l.holder <;> simp [h, camera, fpga]

theorem restart_preserves_interlock (l : Lab) :
    (restart l).machine.operation = l.machine.operation ∧
    (restart l).registered = l.registered ∧ (restart l).authorized = false := by
  exact ⟨rfl,rfl,rfl⟩

theorem attempt_is_not_write : establishesWrite .attempted = false ∧
    establishesWrite .failed = false ∧ establishesWrite .uncertain = false ∧
    establishesWrite .noOp = false := by decide

theorem current_death_clears_without_fence (m : Machine) (op : Operation)
    (h : m.operation = some op) : (currentExpiryProjection m true).operation = none := by
  simp [currentExpiryProjection, h]

theorem refresh_preserves_fifo {l t : Lab} {c id}
    (h : refresh l c id = some t) : t.waiters.map Ticket.id = l.waiters.map Ticket.id := by
  unfold refresh at h
  split at h
  · cases h
    simp only [List.map_map]
    congr 1
    funext ticket
    dsimp
    split <;> rfl
  · contradiction

theorem empty_idle_expiration (l : Lab) (delta since : Nat)
    (owner : l.holder = none) (operation : l.machine.operation = none)
    (queue : l.waiters = []) (idle : l.idleSince = some since) (auth : l.authorized = true)
    (expired : since + 3600 <= l.machine.policy.clock + delta) :
    (advance l delta).authorized = false := by
  simp [advance, elapse, tick, owner, operation, queue, idle, auth, expired]

theorem revoke_application_blocks {l t : Lab} {issuer : Principal} {c : Client}
    (kind : c.kind = .application)
    (h : revokeApplication l issuer c.principal = some t) (r b : Nat) (gate : CameraGate) :
    start t c r b gate = none := by
  unfold revokeApplication at h
  split at h
  · simp only [Option.map_eq_some_iff] at h
    obtain ⟨policy, _, rfl⟩ := h
    unfold start
    cases l.holder <;> simp [eligible, kind]
  · contradiction

-- This is source fidelity, not a fairness guarantee: active work does not latch
-- tenure into releasing, unless check-in/revocation/death had already set it.
theorem active_operation_does_not_latch_handoff (l : Lab) (holder : Holder)
    (op : Operation) (delta : Nat) (owner : l.holder = some holder)
    (operation : l.machine.operation = some op) (live : holder.client.processLive = true) :
    (advance l delta).holder.map Holder.releasing = some holder.releasing := by
  simp [advance, elapse, tick, owner, operation, live]

end Anana.ApplePie
