import Results
open Anana

def root : Principal := ⟨1,1⟩
def picker : Principal := ⟨2,1⟩
def alice : Principal := ⟨3,1⟩
def bob : Principal := ⟨4,1⟩
def app : Principal := ⟨5,1⟩
def resource : Name := ⟨⟨7⟩,"instrument"⟩
def other : Name := ⟨⟨8⟩,"instrument"⟩
def old : Object := ⟨1⟩
def fresh : Object := ⟨2⟩
def inspect : Right := 10
def observe : Right := 11
def change : Right := 12

def check (label : String) (ok : Bool) : IO Unit :=
  if ok then IO.println ("PASS: " ++ label) else throw (IO.userError label)
def require (label : String) (value : Option α) : IO α :=
  match value with
  | some x => pure x
  | none => throw (IO.userError label)
def grant (p : Principal) (sel : Selector) (rights : List Right)
    (conditions : List Condition := []) (life : Lifetime := .untilRevoked) : Grant :=
  ⟨p,sel,rights,conditions,life⟩

def initial : IO State := do
  let s ← require "register alice" (register (reset root picker) alice)
  let s ← require "register bob" (register s bob)
  require "register app" (register s app)

def general : IO Unit := do
  let s ← initial
  let s ← require "picker session" (beginSession s picker 1)
  let s ← require "requester session" (beginSession s alice 1)
  let s := bind s resource (some old)
  let exactGrant := grant alice (.snapshot resource old) [inspect] [] (.session 1)
  let consent : Consent := ⟨1,1,alice,exactGrant⟩
  check "unauthorized issuance" (install s alice exactGrant).isNone
  check "picker impersonation" (attest s bob consent).isNone
  let s ← require "trusted selection" (attest s picker consent)
  check "confused deputy" (redeem s bob 1).isNone
  check "nonce cannot be attested twice" (attest s picker consent).isNone
  let s := bind s resource (some fresh)
  let s ← require "redeem selected old object" (redeem s alice 1)
  check "one-shot consent" (redeem s alice 1).isNone
  check "exact object survives replacement" (resolve s alice (.snapshot resource old) inspect == some old)
  let catalog : Catalog (List Nat) := ⟨fun o => if o == old then [1,2] else [3,4]⟩
  check "immutable catalog content retains exact identity"
    (resolveContent catalog s alice (.snapshot resource old) inspect == some [1,2])
  check "object ID alone is not authority" (resolve s bob (.snapshot resource old) inspect).isNone
  check "exact does not authorize current name" (resolve s alice (.named resource) inspect).isNone
  check "exact does not follow new value" (resolve s alice (.snapshot resource fresh) inspect).isNone
  let named := grant alice (.named resource) [inspect,observe,change]
  let s ← require "ordinary permission" (install s root named)
  check "permission reserves nothing" s.leases.isEmpty
  check "named grant follows replacement" (resolve s alice (.named resource) inspect == some fresh)
  let s ← require "authorized service mutation" (invokeBinding s alice resource change none)
  check "absence preserves name authority" (authorized s alice (.named resource) inspect && (current s resource).isNone)
  let s := bind s resource (some old)
  check "same-name recreation" (resolve s alice (.named resource) inspect == some old)
  let s := endSession s alice 1
  check "session grant ended" (resolve s alice (.snapshot resource old) inspect).isNone
  check "session ID cannot reopen" (beginSession s alice 1).isNone
  check "until-revoked grant survives" (authorized s alice (.named resource) inspect)
  let conditional := grant bob (.named resource) [observe] [42]
  let s ← require "conditional observer" (install s root conditional)
  check "missing trusted condition" (enqueue s bob (.named resource) observe (some old)).isNone
  let s := environment s [(bob,42)] []
  let s ← require "queue conditional observation" (enqueue s bob (.named resource) observe (some old))
  let stale ← require "queued event" s.queue.head?
  let s := environment s [] []
  check "condition epoch invalidates buffer" (s.queue.isEmpty && !deliverable s bob stale)
  let s := environment s [(bob,42)] []
  check "condition recovery does not replay" (deliver s bob).isNone
  let s ← require "queue after recovery" (enqueue s bob (.named resource) observe (some fresh))
  let (e,s) ← require "delivery reauthorization" (deliver s bob)
  check "abstract observation payload" (e.value == some fresh && e.action == observe)
  let s := environment s [(bob,42)] [bob]
  check "suspension blocks conditional and unconditional use" (!authorized s bob (.named resource) observe)
  let s := environment s [(bob,42)] []
  let mut q := s
  for _ in [:queueLimit] do q ← require "bounded queue" (enqueue q bob (.named resource) observe none)
  check "overflow drops newest" (enqueue q bob (.named resource) observe none).isNone
  let (_,drained) ← require "consume repeated event once" (deliver q bob)
  check "one occurrence removed" (drained.queue.length == queueLimit - 1)
  check "unauthorized revocation" (revoke drained alice bob (.named resource) observe).isNone
  let s ← require "revoke observer" (revoke drained root bob (.named resource) observe)
  check "revocation removes buffered events" (s.queue.isEmpty && !authorized s bob (.named resource) observe)
  let pending : Consent := ⟨2,1,alice,named⟩
  let s ← require "pending repeated decision" (attest s picker pending)
  let s ← require "overlapping duplicate rights" (install s root (grant alice (.named resource) [change,inspect,change]))
  let s ← require "remove all matching rights" (revoke s root alice (.named resource) change)
  check "no duplicate can restore revoked right" (!authorized s alice (.named resource) change && (redeem s alice 2).isNone)
  check "revoked consent nonce burned" (attest s picker pending).isNone
  let s ← require "new pending consent" (attest s picker { pending with nonce := 3 })
  let s ← require "withdraw consent" (withdraw s picker 3)
  check "withdrawal permanent" ((redeem s alice 3).isNone && (attest s picker { pending with nonce := 3 }).isNone)
  let s ← require "picker decision before session close" (attest s picker { pending with nonce := 4 })
  let s := endSession s picker 1
  check "picker session closure cancels decision" (redeem s alice 4).isNone
  check "picker session cannot reopen" (beginSession s picker 1).isNone
  let s ← require "new picker session" (beginSession s picker 2)
  check "new session cannot resurrect old decision" ((redeem s alice 4).isNone &&
    (attest s picker { pending with nonce := 4, pickerSession := 2 }).isNone)
  let s ← require "read scope" (delegate s root ⟨bob,resource,[inspect]⟩)
  check "delegation cannot widen actions" (delegate s bob ⟨alice,resource,[change]⟩).isNone
  check "delegation cannot widen namespace" (delegate s bob ⟨alice,other,[inspect]⟩).isNone
  let s ← require "independent scope" (delegate s root ⟨bob,resource,[change]⟩)
  check "independent scopes cannot be unioned" (delegate s bob ⟨alice,resource,[inspect,change]⟩).isNone
  let s ← require "delegated issuance" (install s bob (grant bob (.named resource) [inspect]))
  let s ← require "remove scoped administration" (revokeAdmin s root bob resource)
  check "former administrator cannot issue" (install s bob named).isNone
  check "issued grant survives admin revocation" (authorized s bob (.named resource) inspect)
  let s ← require "reserve resource" (reserve s root alice resource 5)
  check "ordinary authorized reader unaffected by reservation" (resolve s bob (.named resource) inspect == some old)
  check "second owner cannot reserve" (reserve s root bob resource 5).isNone
  let s := tick s 5
  check "expiry rejects lease use but keeps reservation" (!leaseAuthorized s alice resource 1 && s.leases.length == 1)
  check "unfenced reclamation rejected" (reclaim s root resource 1 false).isNone
  let s ← require "fenced reclamation" (reclaim s root resource 1 true)
  let s ← require "next lease" (reserve s root bob resource 100)
  check "stale fence cannot release newer lease" (reclaim s root resource 1 true).isNone
  let s ← require "observation before retirement" (enqueue s alice (.named resource) observe (some old))
  let s := retire s alice
  check "retirement invalidates queued observations" s.queue.isEmpty
  check "retired incarnation cannot return" (register s alice).isNone
  let next : Principal := ⟨alice.application,2⟩
  let s ← require "new incarnation" (register s next)
  check "new incarnation inherits no ordinary or administrative authority" (!authorized s next (.named resource) inspect && !canAdmin s next resource [inspect])
  check "reset clears grants" (reset root picker).grants.isEmpty
  let machine : Execution.Machine := ⟨s,none,[],1⟩
  let machine ← require "separate admitted operation" (Execution.beginOperation machine bob resource inspect 2 10)
  let op ← require "operation reference" machine.operation
  check "exclusive admission" (Execution.beginOperation machine bob resource inspect 2 10).isNone
  check "drain blocks new work" (Execution.beginOperation (Execution.drain machine resource) bob resource inspect 2 10).isNone
  check "completion requires trusted cleanup" (Execution.complete machine bob op false).isNone
  let expired := Execution.elapse machine 10000
  check "abandoned work survives deadline" (expired.operation == some op)
  let dead := Execution.depart expired bob
  check "dead client cannot clear unsafe work" (dead.operation == some op)
  let restarted := Execution.restart dead
  check "restart keeps unsafe interlock" (restarted.operation == some op)
  check "restart cannot revive old live incarnation" (register restarted.policy bob).isNone
  check "reconciliation requires fencing" (Execution.reconcile restarted root resource 2 false).isNone
  let cleared ← require "trusted reconcile" (Execution.reconcile restarted root resource 2 true)
  check "reconciled work and reservation removed" (cleared.operation.isNone && cleared.policy.leases.isEmpty)
  let done ← require "natural completion" (Execution.complete machine bob op true)
  let again ← require "next admitted operation" (Execution.beginOperation done bob resource inspect 2 10)
  check "operation IDs do not recycle" ((again.operation.map (·.id)) == some 2 && (Execution.complete again bob op true).isNone)

  let mut provisioned ← initial
  for _ in [:32] do
    provisioned ← require "provision grant profile" (install provisioned root (grant bob (.named resource) [inspect]))
  check "capacity rejects extra grant without disabling existing authority"
    ((install provisioned root (grant bob (.named resource) [inspect])).isNone &&
      authorized provisioned bob (.named resource) inspect)
  check "oversized administrative action set rejected"
    (delegate provisioned root ⟨bob,resource,List.replicate 17 inspect⟩).isNone

-- Trusted authorities obey the same retirement rule as every other principal.
def restartRetirement : IO Unit := do
  let s ← initial
  let s ← require "root ordinary grant" (install s root (grant root (.named resource) [inspect]))
  let s ← require "picker ordinary grant" (install s root (grant picker (.named resource) [inspect]))
  let machine : Execution.Machine := ⟨s,none,[],1⟩
  let liveRestart := Execution.restart machine
  check "restart retains currently live root and picker"
    (active liveRestart.policy root && active liveRestart.policy picker)
  for p in [root,picker] do
    let label := if p == root then "root" else "picker"
    let retired := Execution.depart machine p
    let restarted := Execution.restart retired
    let repeated := Execution.restart restarted
    check (label ++ " retirement survives restart")
      (restarted.policy.retired.contains p && !active restarted.policy p)
    check (label ++ " retirement survives repeated restart") (!active repeated.policy p)
    check (label ++ " cannot regain ordinary authority after restart")
      (!authorized restarted.policy p (.named resource) inspect)
    check (label ++ " cannot regain administration after restart")
      (!canAdmin restarted.policy p resource [inspect])
    check (label ++ " cannot re-register retired incarnation") (register restarted.policy p).isNone
    check (label ++ " cannot reopen a session after retirement and restart")
      (beginSession restarted.policy p 99).isNone
  let freshRoot : Principal := ⟨root.application,2⟩
  let freshPicker : Principal := ⟨picker.application,2⟩
  let freshDomain := reset freshRoot freshPicker
  check "fresh fenced domain uses distinct trusted incarnations"
    (canAdmin freshDomain freshRoot resource [inspect] &&
      !canAdmin freshDomain root resource [inspect] && !active freshDomain picker)
