import Std

namespace Anana

-- Identities are injected by the trusted ingress, never decoded from requests.
structure Principal where
  application : Nat
  incarnation : Nat
  deriving DecidableEq, Repr

structure Service where
  id : Nat
  deriving DecidableEq, Repr

structure Name where
  service : Service
  key : String
  deriving DecidableEq, Repr

-- Opaque identity in a trusted immutable catalog; never an unchecked digest.
structure Object where
  id : Nat
  deriving DecidableEq, Repr

-- Fixed across broker transitions; trusted service supplies the immutable mapping.
structure Catalog (Value : Type) where
  value : Object → Value

inductive Selector where
  | named (name : Name)
  | snapshot (name : Name) (object : Object)
  deriving DecidableEq, Repr

abbrev Right := Nat

abbrev Condition := Nat

inductive Lifetime where
  | session (id : Nat)
  | untilRevoked
  deriving DecidableEq, Repr

structure Grant where
  subject : Principal
  selector : Selector
  rights : List Right
  conditions : List Condition
  lifetime : Lifetime
  deriving DecidableEq, Repr

-- Administrative scopes are exact names; delegation cannot create new scopes.
structure Admin where
  subject : Principal
  name : Name
  rights : List Right
  deriving DecidableEq, Repr

structure Consent where
  nonce : Nat
  pickerSession : Nat
  requester : Principal
  grant : Grant
  deriving DecidableEq, Repr

structure Event where
  recipient : Principal
  selector : Selector
  epoch : Nat
  action : Right
  value : Option Object
  deriving DecidableEq, Repr

structure Lease where
  name : Name
  owner : Principal
  deadline : Nat
  fence : Nat
  deriving DecidableEq, Repr

structure State where
  root : Principal
  picker : Principal
  live : List Principal := []
  sessions : List (Principal × Nat) := []
  bindings : List (Name × Object) := []
  grants : List Grant := []
  admins : List Admin := []
  consents : List Consent := []
  issuedNonces : List Nat := []
  usedNonces : List Nat := []
  retired : List Principal := []
  usedSessions : List (Principal × Nat) := []
  signals : List (Principal × Condition) := []
  suspended : List Principal := []
  epoch : Nat := 0
  queue : List Event := []
  leases : List Lease := []
  clock : Nat := 0
  nextFence : Nat := 1
  deriving Repr

def Selector.name : Selector → Name
  | .named n => n
  | .snapshot n _ => n

def active (s : State) (p : Principal) : Bool := s.live.contains p

def current (s : State) (n : Name) : Option Object :=
  (s.bindings.find? (fun b => b.1 == n)).map Prod.snd

def holds (s : State) (p : Principal) (c : Condition) : Bool :=
  s.signals.contains (p,c)

def lifetimeOK (s : State) (p : Principal) : Lifetime → Bool
  | .untilRevoked => true
  | .session id => s.sessions.contains (p, id)

def targets (p : Principal) (sel : Selector) (r : Right) (g : Grant) : Bool :=
  g.subject == p && g.selector == sel && g.rights.contains r

def permits (s : State) (p : Principal) (sel : Selector) (r : Right) (g : Grant) : Bool :=
  targets p sel r g && !s.suspended.contains p &&
  g.conditions.all (holds s p) && lifetimeOK s p g.lifetime

-- Prefix checks reject oversized policy before evaluating it. This is a logical
-- work bound, not a wall-clock or hardware timing claim.
def small (limit : Nat) (xs : List α) : Bool := (xs.take (limit + 1)).length <= limit

def policyFits (s : State) : Bool :=
  small 32 s.live && small 32 s.grants && small 32 s.admins &&
  small 64 s.sessions && small 64 s.signals && small 32 s.suspended &&
  (s.grants.take 32).all (fun g => small 16 g.rights && small 16 g.conditions) &&
  (s.admins.take 32).all (fun a => small 16 a.rights)

def authorized (s : State) (p : Principal) (sel : Selector) (r : Right) : Bool :=
  if policyFits s then active s p && s.grants.any (permits s p sel r) else false

def canAdmin (s : State) (p : Principal) (n : Name) (rs : List Right) : Bool :=
  if small 16 rs && small 32 s.live && small 32 s.admins &&
     (s.admins.take 32).all (fun a => small 16 a.rights) then
    active s p && (p == s.root || s.admins.any (fun a =>
      a.subject == p && a.name == n && rs.all a.rights.contains))
  else false

-- Exact objects are selected from a current binding at issuance; the grant then
-- retains that identity across replacement. Services define operation meanings.
def selectable (s : State) : Selector → Bool
  | .named _ => true
  | .snapshot n o => current s n == some o

def validGrant (s : State) (g : Grant) : Bool :=
  active s g.subject && !g.rights.isEmpty && lifetimeOK s g.subject g.lifetime &&
  selectable s g.selector

def install (s : State) (issuer : Principal) (g : Grant) : Option State :=
  if canAdmin s issuer g.selector.name g.rights &&
     (validGrant s g && policyFits { s with grants := g :: s.grants }) then
    some { s with grants := g :: s.grants } else none

def invalidate (s : State) : State := { s with epoch := s.epoch + 1, queue := [] }

-- Revoke one right across every condition, lifetime and list ordering.
def removeRight (p : Principal) (sel : Selector) (r : Right) (g : Grant) : Option Grant :=
  if targets p sel r g then
    let remaining := g.rights.filter (· != r)
    if remaining.isEmpty then none else some { g with rights := remaining }
  else some g

def revoke (s : State) (issuer p : Principal) (sel : Selector) (r : Right) : Option State :=
  if canAdmin s issuer sel.name [r] then
    some (invalidate { s with
      grants := s.grants.filterMap (removeRight p sel r)
      consents := s.consents.filter (fun c => !targets p sel r c.grant) })
  else none

-- Root revokes all overlapping scopes for this administrator and exact name.
def revokeAdmin (s : State) (issuer p : Principal) (n : Name) : Option State :=
  if active s issuer && issuer == s.root then
    some { s with admins := s.admins.filter (fun a => !(a.subject == p && a.name == n)) }
  else none

def delegate (s : State) (issuer : Principal) (a : Admin) : Option State :=
  if canAdmin s issuer a.name a.rights &&
     (active s a.subject && policyFits { s with admins := a :: s.admins }) then
    some { s with admins := a :: s.admins } else none

-- Trusted dispatch supplies r for the selected service operation, never the
-- requestor. These helpers model effects; they do not define service verbs.
def resolve (s : State) (p : Principal) (sel : Selector) (r : Right) : Option Object :=
  if authorized s p sel r then
    match sel with
    | .named n => current s n
    | .snapshot _ o => some o
  else none

def resolveContent {Value : Type} (catalog : Catalog Value) (s : State)
    (p : Principal) (sel : Selector) (r : Right) : Option Value :=
  (resolve s p sel r).map catalog.value

def bind (s : State) (n : Name) (o : Option Object) : State :=
  let rest := s.bindings.filter (fun b => b.1 != n)
  { s with bindings := match o with | none => rest | some v => (n,v) :: rest }

def invokeBinding (s : State) (p : Principal) (n : Name) (r : Right) (o : Option Object) : Option State :=
  if authorized s p (.named n) r then some (bind s n o) else none

-- A trusted picker attests a pending, requester-bound consent. Nonces are never
-- recycled during a domain lifetime. The client cannot submit an arbitrary grant.
def attest (s : State) (picker : Principal) (c : Consent) : Option State :=
  if active s picker && picker == s.picker && active s c.requester &&
     c.grant.subject == c.requester && s.sessions.contains (picker, c.pickerSession) &&
     validGrant s c.grant && !s.usedNonces.contains c.nonce &&
     !s.issuedNonces.contains c.nonce && s.consents.length < 32 then
    some { s with consents := c :: s.consents, issuedNonces := c.nonce :: s.issuedNonces } else none

-- Idempotent cancellation of a pending decision. Never recycle its nonce.
def withdraw (s : State) (issuer : Principal) (nonce : Nat) : Option State :=
  if active s issuer && (issuer == s.picker || issuer == s.root) then
    some { s with consents := s.consents.filter (fun c => c.nonce != nonce) }
  else none

def redeem (s : State) (p : Principal) (nonce : Nat) : Option State :=
  match s.consents.find? (fun c => c.nonce == nonce && c.requester == p) with
  | none => none
  | some c =>
    if active s p && c.grant.subject == p && !s.usedNonces.contains nonce &&
       lifetimeOK s p c.grant.lifetime && active s s.picker &&
       s.sessions.contains (s.picker, c.pickerSession) &&
       policyFits { s with grants := c.grant :: s.grants } then
      some { s with grants := c.grant :: s.grants,
                    consents := s.consents.filter (fun x => x.nonce != nonce),
                    usedNonces := nonce :: s.usedNonces }
    else none

-- Trusted environment updates invalidate all queued events (conservative policy).
def environment (s : State) (signals : List (Principal × Condition))
    (suspended : List Principal) : State :=
  invalidate { s with signals, suspended }

def queueLimit : Nat := 8

-- Trusted service labels payloads with the service-defined observation action.
-- Overflow rejects the newest event; no implicit authorization for other actions.
def enqueue (s : State) (p : Principal) (sel : Selector) (r : Right) (value : Option Object) : Option State :=
  if authorized s p sel r && s.queue.length < queueLimit then
    let event := { recipient := p, selector := sel, epoch := s.epoch, action := r, value : Event }
    some { s with queue := s.queue ++ [event] }
  else none

def deliverable (s : State) (p : Principal) (e : Event) : Bool :=
  e.recipient == p && e.epoch == s.epoch && authorized s p e.selector e.action

-- Remove exactly the selected occurrence, preserving repeated identical events.
def removeFirst (e : Event) : List Event → List Event
  | [] => []
  | x :: xs => if x == e then xs else x :: removeFirst e xs

def deliver (s : State) (p : Principal) : Option (Event × State) :=
  match s.queue.find? (deliverable s p) with
  | none => none
  | some e => some (e, { s with queue := removeFirst e s.queue })

-- Trusted lifecycle entry points. Retired identities and used session IDs cannot
-- be reintroduced within this domain.
def register (s : State) (p : Principal) : Option State :=
  if p.incarnation > 0 && !active s p && !s.retired.contains p &&
     !(s.live.any (fun old => old.application == p.application)) &&
     policyFits { s with live := p :: s.live } then
    some { s with live := p :: s.live } else none

def beginSession (s : State) (p : Principal) (id : Nat) : Option State :=
  if active s p && !s.usedSessions.contains (p,id) && s.sessions.length < 64 then
    some { s with sessions := (p,id) :: s.sessions, usedSessions := (p,id) :: s.usedSessions }
  else none

def endSession (s : State) (p : Principal) (id : Nat) : State :=
  invalidate { s with
    sessions := s.sessions.filter (· != (p,id)),
    grants := s.grants.filter (fun g => !(g.subject == p && g.lifetime == .session id)),
    consents := s.consents.filter (fun c => !(c.requester == p && c.grant.lifetime == .session id) &&
      !(p == s.picker && c.pickerSession == id)) }

def retire (s : State) (p : Principal) : State :=
  invalidate { s with
    live := s.live.filter (· != p),
    retired := p :: s.retired,
    sessions := s.sessions.filter (fun x => x.1 != p),
    grants := s.grants.filter (fun g => g.subject != p),
    admins := s.admins.filter (fun a => a.subject != p),
    consents := if p == s.picker then [] else s.consents.filter (fun c => c.requester != p) }

-- Leases are separate trusted reservations. Expiry alone never removes one.
def reserve (s : State) (issuer owner : Principal) (n : Name) (duration : Nat) : Option State :=
  if active s issuer && issuer == s.root && active s owner && duration > 0 &&
     !(s.leases.any (fun l => l.name == n)) then
    some { s with
      leases := { name := n, owner, deadline := s.clock + duration, fence := s.nextFence } :: s.leases
      nextFence := s.nextFence + 1 }
  else none

-- Separate check for a service's exclusive side-effect boundary.
def leaseAuthorized (s : State) (owner : Principal) (n : Name) (fence : Nat) : Bool :=
  active s owner && s.leases.any (fun l =>
    l.owner == owner && l.name == n && l.fence == fence && s.clock < l.deadline)

def tick (s : State) (delta : Nat) : State := { s with clock := s.clock + delta }

-- Fence acknowledgement is supplied by trusted hardware only; it certifies all
-- old side effects are stopped. Never trust an acknowledgement from a client.
def reclaim (s : State) (issuer : Principal) (n : Name) (fence : Nat) (fenced : Bool) : Option State :=
  if active s issuer && issuer == s.root && fenced && s.leases.any (fun l =>
    l.name == n && l.fence == fence && (l.deadline <= s.clock || !active s l.owner)) then
    some { s with leases := s.leases.filter (fun l => l.name != n) }
  else none

-- Coordinated reset only after fencing all old endpoints and destroying sessions.
def reset (root picker : Principal) : State := { root, picker, live := [root,picker] }

end Anana
