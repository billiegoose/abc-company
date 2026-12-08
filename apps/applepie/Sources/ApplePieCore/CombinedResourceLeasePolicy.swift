import Foundation

/// One instance per broker process. Serialize calls on the broker's executor.
public final class CombinedResourceLeasePolicy {
    public static let tenure: Duration = .seconds(600)
    public static let idleTimeout: Duration = .seconds(3600)
    public static let ticketLifetime: Duration = .seconds(30)
    public static let maximumOperationBudget: Duration = .seconds(3600)
    public static let staleOperationGrace: Duration = .seconds(1200)

    public struct Ticket: Equatable, Sendable {
        fileprivate let epoch: UUID
        fileprivate let serial: UInt64
    }

    public struct Lease: Equatable, Sendable {
        public let client: String
        fileprivate let ticket: Ticket
        let checkedOutAt: Duration
    }

    public struct Operation: Equatable, Sendable {
        fileprivate let id: Ticket
        public let deadline: Duration
    }

    public enum Request: Equatable, Sendable {
        case checkedOut(Lease)
        case queued(Ticket)
    }

    public enum Denial: Error, Equatable, Sendable {
        case unauthorized
        case staleLease
        case staleTicket
        case yielding
        case operationInProgress
        case invalidOperationBudget
    }

    public struct Status: Equatable, Sendable {
        public let authorized: Bool
        public let owner: Lease?
        public let waitingClients: [String]
        public let activeOperation: Operation?
        public let draining: Bool
        public let idleRemaining: Duration?
    }

    private struct Waiter {
        let client: String
        let ticket: Ticket
        var expiresAt: Duration
    }

    private let now: () -> Duration
    private let epoch = UUID()
    private var serial: UInt64 = 0
    private var authorized = false
    private var idleSince: Duration?
    private var owner: Lease?
    private var waiters: [Waiter] = []
    private var operation: Operation?
    private var releasing = false

    /// Supply elapsed monotonic time. Each policy instance generates its own epoch.
    public init(now: @escaping () -> Duration) {
        self.now = now
    }

    public convenience init() {
        let clock = ContinuousClock()
        let origin = clock.now
        self.init { origin.duration(to: clock.now) }
    }

    public func authorize() {
        let time = now()
        reconcile(at: time)
        authorized = true
        reconcile(at: time)
    }

    public func revoke() {
        authorized = false
        idleSince = nil
        waiters.removeAll()
        releasing = owner != nil
        reconcile(at: now())
    }

    public func status() -> Status {
        let time = now()
        reconcile(at: time)
        return Status(authorized: authorized, owner: owner,
                      waitingClients: waiters.map(\.client), activeOperation: operation,
                      draining: releasing || owner.map { mustYield($0, at: time) } == true,
                      idleRemaining: idleSince.map { $0 + Self.idleTimeout - time })
    }

    public func request(client: String, claiming expected: Ticket? = nil) throws -> Request {
        let time = now()
        reconcile(at: time)
        guard authorized else { throw Denial.unauthorized }
        if let owner, owner.client == client, !releasing {
            guard expected == nil || expected == owner.ticket else { throw Denial.staleTicket }
            return .checkedOut(owner)
        }
        let ticket: Ticket
        if let index = waiters.firstIndex(where: { $0.client == client }) {
            guard expected == nil || expected == waiters[index].ticket else { throw Denial.staleTicket }
            ticket = waiters[index].ticket
            waiters[index].expiresAt = time + Self.ticketLifetime
        } else {
            guard expected == nil else { throw Denial.staleTicket }
            ticket = issueTicket()
            waiters.append(Waiter(client: client, ticket: ticket, expiresAt: time + Self.ticketLifetime))
        }

        reconcile(at: time)
        guard owner == nil, waiters.first?.ticket == ticket else { return .queued(ticket) }
        waiters.removeFirst()
        let lease = Lease(client: client, ticket: ticket, checkedOutAt: time)
        owner = lease
        return .checkedOut(lease)
    }

    func retryCheckout(_ lease: Lease) -> Bool {
        reconcile(at: now())
        return authorized && owner == lease && !releasing
    }

    public func refresh(_ ticket: Ticket) -> Bool {
        let time = now()
        reconcile(at: time)
        guard let index = waiters.firstIndex(where: { $0.ticket == ticket }) else { return false }
        waiters[index].expiresAt = time + Self.ticketLifetime
        return true
    }

    @discardableResult
    public func cancel(_ ticket: Ticket) -> Bool {
        let time = now()
        reconcile(at: time)
        guard let index = waiters.firstIndex(where: { $0.ticket == ticket }) else { return false }
        waiters.remove(at: index)
        reconcile(at: time)
        return true
    }

    @discardableResult
    public func checkIn(_ lease: Lease) -> Bool {
        let time = now()
        reconcile(at: time)
        guard owner == lease else { return false }
        releasing = true
        reconcile(at: time)
        return true
    }

    public func beginOperation(using lease: Lease, budget: Duration) throws -> Operation {
        let time = now()
        try checkOperationAdmission(using: lease, budget: budget, at: time)
        let admitted = Operation(id: issueTicket(), deadline: time + budget)
        operation = admitted
        return admitted
    }

    func checkOperationAdmission(using lease: Lease, budget: Duration) throws {
        try checkOperationAdmission(using: lease, budget: budget, at: now())
    }

    private func checkOperationAdmission(using lease: Lease, budget: Duration, at time: Duration) throws {
        reconcile(at: time)
        guard authorized else { throw Denial.unauthorized }
        guard let owner, owner == lease else { throw Denial.staleLease }
        guard !releasing, !mustYield(owner, at: time) else { throw Denial.yielding }
        guard operation == nil else { throw Denial.operationInProgress }
        guard budget > .zero, budget <= Self.maximumOperationBudget else {
            throw Denial.invalidOperationBudget
        }
    }

    @discardableResult
    public func finishOperation(_ completed: Operation) -> Bool {
        let time = now()
        reconcile(at: time)
        guard operation == completed else { return false }
        operation = nil
        reconcile(at: time)
        return true
    }

    /// Retire an abandoned operation and its checkout after the grace period.
    /// Expiry is an ownership decision, not a hardware verification result.
    @discardableResult
    func expireOperation(_ abandoned: Operation, processExited: Bool = false) -> Bool {
        let time = now()
        guard operation == abandoned, processExited || time >= abandoned.deadline + Self.staleOperationGrace else { return false }
        operation = nil
        owner = nil
        releasing = false
        reconcile(at: time)
        return true
    }

    private func issueTicket() -> Ticket {
        serial += 1
        return Ticket(epoch: epoch, serial: serial)
    }

    private func mustYield(_ lease: Lease, at time: Duration) -> Bool {
        !waiters.isEmpty && time - lease.checkedOutAt >= Self.tenure
    }

    private func reconcile(at time: Duration) {
        let lastTicketDeadline = waiters.map(\.expiresAt).max()
        if operation == nil, let owner {
            let tenureEnds = owner.checkedOutAt + Self.tenure
            // A handoff due between calls still counts if its tickets have since expired.
            let handoffDue = time >= tenureEnds && lastTicketDeadline.map { $0 > tenureEnds } == true
            if releasing || handoffDue {
                self.owner = nil
                releasing = false
            }
        }
        waiters.removeAll { $0.expiresAt <= time }

        if !authorized || owner != nil || operation != nil || !waiters.isEmpty {
            idleSince = nil
        } else {
            let start = idleSince ?? lastTicketDeadline ?? time
            idleSince = start
            if time - start >= Self.idleTimeout {
                authorized = false
                idleSince = nil
            }
        }
    }
}
