import Testing
@testable import ApplePieCore

private final class LeaseClock {
    var time: Duration = .zero

    func policy() -> CombinedResourceLeasePolicy {
        CombinedResourceLeasePolicy { self.time }
    }
}

private enum UnexpectedRequest: Error { case result }

private func checkout(_ policy: CombinedResourceLeasePolicy, _ client: String) throws
    -> CombinedResourceLeasePolicy.Lease {
    guard case let .checkedOut(lease) = try policy.request(client: client) else {
        Issue.record("Expected checkout for \(client)")
        throw UnexpectedRequest.result
    }
    return lease
}

private func queue(_ policy: CombinedResourceLeasePolicy, _ client: String) throws
    -> CombinedResourceLeasePolicy.Ticket {
    guard case let .queued(ticket) = try policy.request(client: client) else {
        Issue.record("Expected queue ticket for \(client)")
        throw UnexpectedRequest.result
    }
    return ticket
}

@Test func advanceAuthorizationFIFOAndCancellation() throws {
    let policy = LeaseClock().policy()
    #expect(throws: CombinedResourceLeasePolicy.Denial.unauthorized) {
        try policy.request(client: "A")
    }
    policy.authorize()
    #expect(policy.status().owner == nil)
    let a = try checkout(policy, "A")
    #expect(try checkout(policy, "A") == a)
    let b = try queue(policy, "B")
    let c = try queue(policy, "C")
    #expect(try queue(policy, "B") == b)
    #expect(policy.cancel(b))
    #expect(!policy.cancel(b))
    let replacement = try queue(policy, "B")
    #expect(replacement != b)
    #expect(policy.status().waitingClients == ["C", "B"])
    #expect(policy.checkIn(a))
    #expect(try queue(policy, "B") == replacement)
    let leaseC = try checkout(policy, "C")
    #expect(!policy.cancel(c))
    #expect(policy.checkIn(leaseC))
    #expect(try checkout(policy, "B").client == "B")
}

@Test func tenureBoundaryDrainsTheActiveOperation() throws {
    let clock = LeaseClock()
    let policy = clock.policy()
    policy.authorize()
    let a = try checkout(policy, "A")
    clock.time = .seconds(580)
    let b = try queue(policy, "B")
    clock.time = .seconds(599)
    #expect(try queue(policy, "B") == b)
    #expect(try checkout(policy, "A") == a)
    let operation = try policy.beginOperation(using: a, budget: .seconds(2))
    #expect(operation.deadline == .seconds(601))
    #expect(throws: CombinedResourceLeasePolicy.Denial.operationInProgress) {
        try policy.beginOperation(using: a, budget: .seconds(1))
    }
    clock.time = .seconds(600)
    #expect(throws: CombinedResourceLeasePolicy.Denial.yielding) {
        try policy.beginOperation(using: a, budget: .seconds(1))
    }
    clock.time = .seconds(602)
    #expect(try queue(policy, "B") == b)
    #expect(policy.status().owner == a)
    #expect(policy.finishOperation(operation))
    let leaseB = try checkout(policy, "B")
    #expect(!policy.checkIn(a))
    #expect(throws: CombinedResourceLeasePolicy.Denial.staleLease) {
        try policy.beginOperation(using: a, budget: .seconds(1))
    }
    let replacement = try policy.beginOperation(using: leaseB, budget: .seconds(1))
    #expect(!policy.finishOperation(operation))
    #expect(policy.status().activeOperation == replacement)
}

@Test func lateWaiterTriggersHandoffAndOwnerPreventsIdleExpiry() throws {
    let clock = LeaseClock()
    let policy = clock.policy()
    policy.authorize()
    let a = try checkout(policy, "A")
    clock.time = .seconds(4000)
    let operation = try policy.beginOperation(using: a, budget: .seconds(1))
    #expect(policy.finishOperation(operation))
    #expect(policy.status().owner == a)
    #expect(try checkout(policy, "B").client == "B")
}

@Test func idleStartsWithAuthorizationAndRestartsWhenAnUnclaimedQueueExpires() throws {
    let clock = LeaseClock()
    var policy = clock.policy()
    policy.authorize()
    clock.time = .seconds(3599)
    #expect(policy.status().authorized)
    policy.authorize()
    clock.time = .seconds(3600)
    #expect(!policy.status().authorized)

    policy = clock.policy()
    policy.authorize()
    let a = try checkout(policy, "A")
    _ = try queue(policy, "B")
    #expect(policy.checkIn(a))
    clock.time = .seconds(3629)
    #expect(policy.status().authorized)
    #expect(policy.status().waitingClients == ["B"])
    #expect(policy.status().owner == nil)
    clock.time = .seconds(7229)
    #expect(policy.status().authorized)
    #expect(policy.status().waitingClients.isEmpty)
    clock.time = .seconds(7230)
    #expect(!policy.status().authorized)
}

@Test func expiredTicketRejoinsBehindLiveWaiter() throws {
    let clock = LeaseClock()
    let policy = clock.policy()
    policy.authorize()
    let a = try checkout(policy, "A")
    let b = try queue(policy, "B")
    clock.time = .seconds(15)
    let c = try queue(policy, "C")
    clock.time = .seconds(30)
    #expect(try queue(policy, "B") != b)
    #expect(!policy.cancel(b))
    #expect(try queue(policy, "C") == c)
    #expect(policy.status().waitingClients == ["C", "B"])
    #expect(policy.checkIn(a))
    #expect(try checkout(policy, "C").client == "C")
}

@Test func revokeDrainsBeforeReauthorizingTheSameClient() throws {
    let clock = LeaseClock()
    let policy = clock.policy()
    policy.authorize()
    let a = try checkout(policy, "A")
    #expect(throws: CombinedResourceLeasePolicy.Denial.invalidOperationBudget) {
        try policy.beginOperation(using: a, budget: .zero)
    }
    let operation = try policy.beginOperation(using: a, budget: .seconds(1))
    _ = try queue(policy, "B")
    policy.revoke()
    #expect(!policy.status().authorized)
    #expect(policy.status().waitingClients.isEmpty)
    #expect(throws: CombinedResourceLeasePolicy.Denial.unauthorized) {
        try policy.beginOperation(using: a, budget: .seconds(1))
    }
    policy.authorize()
    _ = try queue(policy, "A")
    #expect(policy.finishOperation(operation))
    let replacement = try checkout(policy, "A")
    #expect(replacement != a)
}

@Test func restartRejectsHandlesWithMatchingClientsTimesAndIssuanceOrder() throws {
    let clock = LeaseClock()
    let original = clock.policy()
    original.authorize()
    let lease = try checkout(original, "A")
    let operation = try original.beginOperation(using: lease, budget: .seconds(1))
    let ticket = try queue(original, "B")

    let restarted = clock.policy()
    #expect(!restarted.status().authorized)
    restarted.authorize()
    let newLease = try checkout(restarted, "A")
    let newOperation = try restarted.beginOperation(using: newLease, budget: .seconds(1))
    let newTicket = try queue(restarted, "B")

    #expect(!restarted.checkIn(lease))
    #expect(throws: CombinedResourceLeasePolicy.Denial.staleLease) {
        try restarted.beginOperation(using: lease, budget: .seconds(1))
    }
    #expect(!restarted.cancel(ticket))
    #expect(!restarted.finishOperation(operation))
    #expect(restarted.status().owner == newLease)
    #expect(restarted.status().activeOperation == newOperation)
    #expect(restarted.cancel(newTicket))
    #expect(restarted.finishOperation(newOperation))
}

@Test func checkInDrainsAndCancellationStartsAFreshIdleInterval() throws {
    let clock = LeaseClock()
    let policy = clock.policy()
    policy.authorize()
    let a = try checkout(policy, "A")
    let operation = try policy.beginOperation(using: a, budget: .seconds(1))
    #expect(policy.checkIn(a))
    clock.time = .seconds(4000)
    let b = try queue(policy, "B")
    #expect(policy.status().owner == a)
    #expect(throws: CombinedResourceLeasePolicy.Denial.yielding) {
        try policy.beginOperation(using: a, budget: .seconds(1))
    }
    #expect(policy.finishOperation(operation))
    #expect(policy.status().owner == nil)
    clock.time = .seconds(4010)
    #expect(policy.cancel(b))
    clock.time = .seconds(7609)
    #expect(policy.status().authorized)
    clock.time = .seconds(7610)
    #expect(!policy.status().authorized)
}

@Test func unattendedHandoffAndExpiryAreIndependentOfPolling() throws {
    let clock = LeaseClock()
    let policy = clock.policy()
    policy.authorize()
    _ = try checkout(policy, "A")
    clock.time = .seconds(590)
    _ = try queue(policy, "B")
    clock.time = .seconds(4220)
    let status = policy.status()
    #expect(status.owner == nil)
    #expect(status.waitingClients.isEmpty)
    #expect(!status.authorized)
}
