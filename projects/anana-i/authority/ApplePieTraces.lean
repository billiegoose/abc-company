import Traces
open Anana Anana.Execution Anana.ApplePie

def agentClient : Client := ⟨alice,.agent,true,true⟩
def shellClient : Client := ⟨bob,.shell,true,true⟩
def appClient : Client := ⟨app,.application,true,true⟩
def enabled : CameraGate := ⟨true,true,true⟩
def labInitial : IO Lab := do
  let policy ← initial
  pure ⟨⟨policy,none,[],1⟩,false,[],[],[],none,none,1,[]⟩
def checkoutFixture (l : Lab) (c : Client) : IO Lab := do
  let (t,l) ← require "join FIFO" (join l c)
  require "claim FIFO head" (claim l c t.id 100000)

def applepie : IO Unit := do
  let l ← labInitial
  check "unregistered application denied" (join (authorize l) appClient).isNone
  let l ← require "operator registration" (registerApplication l root app.application)
  check "registration is not authorization" (!l.authorized && (join l appClient).isNone)
  check "shell needs separate approval" (join (authorize l) shellClient).isNone
  let base ← require "approve live authenticated shell" (authorizeShell (authorize l) root shellClient)
  check "cooperative identity result required" (join base { agentClient with authenticated := false }).isNone
  let l ← checkoutFixture base agentClient
  let (first,l) ← require "shell queues" (join l shellClient)
  let (second,l) ← require "application queues" (join l appClient)
  check "second waiter cannot bypass FIFO" (claim { l with holder := none } appClient second.id 100000).isNone
  let l ← require "cancel second waiter" (cancel l appClient second.id)
  check "cancel removes exact waiter" (l.waiters.map Ticket.id == [first.id])
  let l := advance l 30
  check "waiter expires at boundary" (l.waiters.isEmpty && (refresh l shellClient first.id).isNone)
  let l := advance l 4000
  check "active checkout keeps authorization" l.authorized
  let held ← checkoutFixture base agentClient
  let held := advance held 590
  let (_,held) ← require "waiter before known death" (join held shellClient)
  let held := { held with waiters := held.waiters.map (fun t =>
    { t with client := { t.client with processLive := false } }) }
  let held := advance held 10
  check "dead waiter retires before contested-tenure accounting" (held.holder.isSome && held.waiters.isEmpty)
  let idle := advance (authorize (← labInitial)) 0
  check "status does not refresh idle authority" ((advance idle 3599).authorized && !(advance idle 3600).authorized)
  let delayed ← checkoutFixture base agentClient
  let delayed := advance delayed 590
  let (_,delayed) ← require "waiter without active operation" (join delayed shellClient)
  let delayed := advance delayed 30
  check "delayed handoff without active work observes pre-expiration waiter"
    (delayed.holder.isNone && delayed.waiters.isEmpty)
  let l ← checkoutFixture base agentClient
  let l ← require "agent FPGA admission" (start l agentClient fpga 1000 enabled)
  let op ← require "agent operation" l.machine.operation
  let l := advance l 590
  let (ticket,l) ← require "waiter at tenure end" (join l shellClient)
  let liveWaiter := advance l 10
  check "live contested waiter blocks new work" (start liveWaiter agentClient camera 20 enabled).isNone
  let liveWaiter ← require "finish with waiter still live" (finish liveWaiter agentClient op true)
  check "live waiter receives handoff after drain" (advance liveWaiter 0).holder.isNone
  let l := advance l 30
  check "expired waiter during work does not latch handoff"
    (!(l.holder.any Holder.releasing) && l.waiters.isEmpty && l.machine.operation == some op)
  check "active operation blocks another admission" (start l agentClient camera 20 enabled).isNone
  let l ← require "admitted work drains naturally" (finish l agentClient op true)
  let l := advance l 0
  check "current policy retains owner after waiter expires during work" l.holder.isSome
  let l ← require "current policy permits next operation after lost contention" (start l agentClient fpga 60 enabled)
  let nextOp ← require "second agent operation" l.machine.operation
  check "new admission uses a fresh operation ID" (nextOp.id != op.id)
  let l ← require "finish retained owner's next operation" (finish l agentClient nextOp true)
  let l := advance (checkIn l) 0
  check "explicit check-in releases drained owner" (l.holder.isNone && l.machine.policy.leases.isEmpty)
  check "expired ticket cannot be claimed" (claim l shellClient ticket.id 100000).isNone
  let l ← checkoutFixture l shellClient
  check "macOS camera permission independent" (start l shellClient camera 20 ⟨true,true,false⟩).isNone
  check "camera role must be enabled" (start l shellClient camera 20 ⟨false,true,true⟩).isNone
  check "camera must be connected" (start l shellClient camera 20 ⟨true,false,true⟩).isNone
  let l ← require "shell camera admission" (start l shellClient camera 20 enabled)
  let op ← require "camera operation" l.machine.operation
  check "camera and board serialize" (start l shellClient fpga 10 enabled).isNone
  let revoked := revokeAuthorization l
  check "revoke stops admissions, retains camera cleanup" ((start revoked shellClient fpga 10 enabled).isNone && revoked.machine.operation == some op)
  let done ← require "finish after revocation" (finish revoked shellClient op true)
  check "revocation releases after drain" (advance done 0).holder.isNone
  let l ← checkoutFixture base appClient
  check "unused app checkout expires at 30 seconds" ((advance l 29).holder.isSome && (advance l 30).holder.isNone)
  check "registered apps cannot capture" (start l appClient camera 20 enabled).isNone
  let l ← require "one application operation" (start l appClient fpga 60 enabled)
  let op ← require "app operation" l.machine.operation
  let revoked ← require "revoke registration" (revokeApplication l root app)
  check "app revocation retains admitted work" (revoked.machine.operation == some op)
  check "revoked app cannot start work" (start revoked appClient fpga 60 enabled).isNone
  let done ← require "revoked app drains" (finish revoked appClient op true)
  check "revoked app owner releases" (advance done 0).holder.isNone
  let done ← require "ordinary app completion" (finish l appClient op true)
  check "second operation rejected in app checkout" (start done appClient fpga 60 enabled).isNone
  let aged := advance l 60
  let finished ← require "app completes after checkout age cutoff" (finish aged appClient op true)
  check "completed app releases after 30-second checkout age" (advance finished 0).holder.isNone
  let deadHolder := { l with holder := l.holder.map (fun h =>
    { h with client := { h.client with processLive := false } }) }
  let lost := advance deadHolder 10000
  check "departed app cannot clear admitted operation" (lost.machine.operation == some op)
  check "safe model retains uncertain app work beyond grace" (lost.machine.operation == some op)
  check "current broker expiry projection differs" (currentExpiryProjection lost.machine false).operation.isNone
  check "current broker executor death is not a safe fence" (currentExpiryProjection l.machine true).operation.isNone
  let restarted := Anana.ApplePie.restart l
  check "restart drops authorization, preserves registration and unsafe work" (!restarted.authorized && restarted.registered == l.registered && restarted.machine.operation == some op)
  check "old checkout cannot admit after restart" (start restarted appClient fpga 60 enabled).isNone
  check "untrusted recovery rejected" (Execution.reconcile restarted.machine alice lab 1 true).isNone
  let cleared ← require "trusted restart reconciliation" (Execution.reconcile restarted.machine root lab 1 true)
  check "safe restart reconciliation" (cleared.operation.isNone && cleared.policy.leases.isEmpty)
  check "attempt/failed/no-op/uncertain do not imply write" (!establishesWrite .attempted && !establishesWrite .failed && !establishesWrite .noOp && !establishesWrite .uncertain)

def main : IO Unit := do
  general
  restartRetirement
  applepie
