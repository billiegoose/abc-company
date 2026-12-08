import Darwin
import Foundation

public struct OperatorLeaseStatus: Sendable {
    public let history: [LeaseHistoryEntry]
    public let authorized: Bool
    public let owner: LeaseDisplay?
    public let leaseAge: Duration?
    public let waiters: [LeaseDisplay]
    public let idleRemaining: Duration?
    public let operationActive: Bool
    public let draining: Bool
    public let reconciliationRequired: Bool
    public let recovery: RecoveryStatus?
}

/// Socket credentials never leave this actor except in replies to their holder.
public actor LocalLeaseCoordinator {
    private struct Waiter {
        let display: LeaseDisplay
        let token = UUID()
        let checkoutID: UUID
        let handle: CombinedResourceLeasePolicy.Ticket
    }

    private struct Owner {
        let token = UUID()
        let checkoutID: UUID
        let claimedTicket: UUID?
        let handle: CombinedResourceLeasePolicy.Lease
        let display: LeaseDisplay
    }

    private struct Work {
        let token = UUID()
        let handle: CombinedResourceLeasePolicy.Operation
        let sequence: Int?
        let budget: Int
        let scope: String?
    }

    private struct PendingCheckout {
        let request: LeaseRequest
        let revision: Int
        let reply: CheckedContinuation<CaptureResponse, Error>
    }

    private struct CheckoutKey: Hashable {
        let session: String
        let id: UUID
    }

    private let now: @Sendable () -> Duration
    private let policy: CombinedResourceLeasePolicy
    private let marker: URL
    private let recoveryStore: RecoveryStore
    private var incident: RecoveryIncident?
    private var recoveryToken: UUID?
    private enum RecoveryPhase: String { case quarantined, requested, approved, running, review }
    private var recoveryPhase: RecoveryPhase = .quarantined
    private var recoveryDeadline: Duration?
    private var approvalDeadline: Duration?
    private var captureExecuting = false
    private let interlockWorker = SerialWorker(label: "com.ananabanana.APPLEPIE.interlock")
    private let lookupMarker: @Sendable (URL) -> Bool
    // Unknown is fail-closed until startup or checkout verifies the interlock.
    private var markerBlocked = true
    private var startupProbed = false
    private var markerLookup: Task<Void, Never>?
    private var pendingCheckouts: [PendingCheckout] = []
    private var markerChanging = false
    private var revocations = 0
    private let checkoutEpoch = UUID()
    private var waiters: [String: Waiter] = [:]
    private var owner: Owner?
    private var history: [LeaseHistoryEntry] = []
    private var retiredCheckouts: Set<CheckoutKey> = []
    private var work: Work?
    private var completed: Work?
    private var captureCleanupFailed = false
    private var operationFailed = false

    public init(socketURL: URL, now: (@Sendable () -> Duration)? = nil) {
        self.init(socketURL: socketURL, now: now, markerLookup: Self.markerExists)
    }

    init(socketURL: URL, now: (@Sendable () -> Duration)?, markerLookup: @escaping @Sendable (URL) -> Bool) {
        self.lookupMarker = markerLookup
        marker = socketURL.deletingLastPathComponent().appendingPathComponent("operation-unresolved")
        let boardLock = socketURL == (try? LocalCaptureSocket.defaultSocketURL())
            ? FileManager.default.homeDirectoryForCurrentUser.appendingPathComponent(".yardmaster/resources/abc-company/basys3.lock")
            : socketURL.deletingLastPathComponent().appendingPathComponent("basys3.lock")
        recoveryStore = RecoveryStore(marker: marker, boardLock: boardLock)
        let clock = ContinuousClock()
        let origin = clock.now
        let elapsed: @Sendable () -> Duration = now ?? { origin.duration(to: clock.now) }
        self.now = elapsed
        policy = CombinedResourceLeasePolicy(now: elapsed)
    }

    public func authorize() { if (incident == nil || work != nil) && recoveryPhase == .quarantined && !operationFailed { policy.authorize() } }
    public func revoke() {
        revocations += 1
        policy.revoke()
        if recoveryPhase == .approved { recoveryToken = nil; recoveryPhase = .quarantined }
    }

    func checkStartupInterlock() async {
        if work == nil && !markerChanging { await startMarkerProbe().value }
    }

    public func operatorStatus() -> OperatorLeaseStatus {
        let status = synchronizedStatus()
        let reconciliation = recoveryPhase != .quarantined || captureCleanupFailed || operationFailed || work.map(isOverdue) == true || markerBlocked || (incident != nil && work == nil)
        return OperatorLeaseStatus(
            history: history, authorized: status.authorized, owner: owner?.display,
            leaseAge: status.owner.map { now() - $0.checkedOutAt },
            waiters: status.waitingClients.compactMap { waiters[$0]?.display },
            idleRemaining: reconciliation ? nil : status.idleRemaining,
            operationActive: status.activeOperation != nil, draining: status.draining,
            reconciliationRequired: reconciliation, recovery: recoveryStatus()
        )
    }

    private func synchronizedStatus() -> CombinedResourceLeasePolicy.Status {
        let status = policy.status()
        if let owner, owner.handle != status.owner {
            retireCheckout(owner.checkoutID, session: owner.handle.client)
            record(.released, thread: owner.display)
            self.owner = nil
            completed = nil
        }
        let waitingSessions = Set(status.waitingClients)
        for (session, entry) in waiters where !waitingSessions.contains(session) {
            retireCheckout(entry.checkoutID, session: session)
            waiters.removeValue(forKey: session)
        }
        return status
    }

    func handle(_ request: LeaseRequest, capture: LocalCaptureSocket.Handler) async -> CaptureResponse {
        let status = synchronizedStatus()
        do {
            switch request.command {
            case .status:
                if work == nil && incident == nil && !markerChanging && markerLookup == nil && markerBlocked { await startMarkerProbe().value }
                var reply = CaptureResponse.leaseReply()
                reply.leaseStatus = LeaseStatus(authorized: status.authorized, checkoutEpoch: checkoutEpoch,
                                               owner: owner?.display,
                                               waitingCount: status.waitingClients.count,
                                               operationUnresolved: work != nil || markerBlocked || incident != nil,
                                               operationOverdue: work.map(isOverdue), recovery: recoveryStatus())
                return reply
            case .recoveryRequest, .recoveryBegin, .recoveryReport:
                return try handleRecovery(request)
            case .checkout:
                if incident != nil && (work == nil || recoveryPhase != .quarantined || operationFailed) {
                    return failure("operation_unresolved", "Inspect the incident and request restricted recovery")
                }
                return try await checkout(request)
            case .refresh, .cancel:
                guard let waiter = waiters[request.session], waiter.token == request.ticket,
                      request.command == .refresh ? policy.refresh(waiter.handle) : policy.cancel(waiter.handle) else {
                    throw CombinedResourceLeasePolicy.Denial.staleTicket
                }
                if request.command == .cancel {
                    retireCheckout(waiter.checkoutID, session: request.session)
                    waiters.removeValue(forKey: request.session)
                }
                var reply = CaptureResponse.leaseReply()
                if request.command == .refresh { reply.ticket = waiter.token }
                return reply
            default:
                guard let owner, owner.handle.client == request.session, owner.token == request.lease else {
                    throw CombinedResourceLeasePolicy.Denial.staleLease
                }
                switch request.command {
                case .checkIn:
                    guard policy.checkIn(owner.handle) else { throw CombinedResourceLeasePolicy.Denial.staleLease }
                    retireCheckout(owner.checkoutID, session: request.session)
                    return .leaseReply()
                case .beginOperation:
                    guard recoveryPhase == .quarantined, !operationFailed, !markerChanging else { throw CombinedResourceLeasePolicy.Denial.operationInProgress }
                    guard let sequence = request.sequence, let budget = request.budget else {
                        return failure("invalid_request", "Supply an operation sequence and budget")
                    }
                    if let existing = work, existing.sequence == sequence {
                        guard existing.budget == budget, existing.scope == request.scope else {
                            return failure("invalid_sequence", "A retry must use the original budget")
                        }
                        return admissionReply(existing)
                    }
                    if completed?.sequence == sequence {
                        return failure("operation_already_completed", "This sequence has already finished")
                    }
                    guard sequence > (completed?.sequence ?? 0) else {
                        return failure("invalid_sequence", "Use an increasing operation sequence within this lease")
                    }
                    return admissionReply(try await begin(owner, sequence: sequence, budget: budget, scope: request.scope))
                case .failOperation:
                    guard let work, work.sequence != nil, work.token == request.operation,
                          recoveryPhase == .quarantined, !markerChanging, var record = incident else {
                        return failure("stale_operation", "Supply the active operation token")
                    }
                    record.failure = request.evidence
                    try recoveryStore.save(record)
                    incident = record; operationFailed = true
                    policy.revoke()
                    return .leaseReply()
                case .finishOperation:
                    if completed?.token == request.operation { return .leaseReply() }
                    guard let work, work.sequence != nil, work.token == request.operation else {
                        return failure("stale_operation", "Supply the operation token admitted under this lease")
                    }
                    guard recoveryPhase == .quarantined, !operationFailed else { return failure("operation_unresolved", "Recovery fencing has begun; report drain evidence to the operator") }
                    try await finish(work)
                    return .leaseReply()
                case .capture:
                    guard let camera = request.camera else { return failure("invalid_request", "Supply a camera") }
                    let admitted = try await begin(owner, sequence: nil, budget: Int(CaptureProtocol.captureTimeout), scope: "camera:" + camera.rawValue)
                    captureExecuting = true
                    defer { captureExecuting = false }
                    let result: CaptureResponse
                    let overdue: Bool
                    do {
                        let deadline = CaptureDeadline(end: admitted.handle.deadline, now: now)
                        var captureRequest = CaptureRequest(
                            version: LeaseRequest.version, camera: camera, session: request.session
                        )
                        captureRequest.thread = owner.display
                        result = try await capture(captureRequest, deadline)
                        overdue = isOverdue(admitted)
                        try await finish(admitted)
                    } catch {
                        captureCleanupFailed = true
                        if var record = incident {
                            record.failure = "Camera cleanup not confirmed"
                            try? recoveryStore.save(record)
                            incident = record
                        }
                        throw error
                    }
                    if overdue { return failure("operation_overdue", "Capture exceeded its admitted budget") }
                    return result.withVersion(LeaseRequest.version)
                default:
                    return failure("unsupported_command", "Unsupported lease command")
                }
            }
        } catch let denial as CombinedResourceLeasePolicy.Denial {
            switch denial {
            case .unauthorized: return failure("unauthorized", "Ask the operator to authorize checkout")
            case .staleTicket: return failure("stale_ticket", "Request a new checkout with a fresh checkout_id and no ticket")
            case .staleLease: return failure("stale_lease", "Supply the current lease token and its session")
            case .yielding: return failure("lease_yielding", "This lease is draining for check-in or FIFO handoff")
            case .operationInProgress: return failure("operation_in_progress", "The active operation must finish first")
            case .invalidOperationBudget: return failure("invalid_budget", "Supply a budget of one to 3600 seconds")
            }
        } catch {
            return failure("operation_unresolved", "Inspect the unresolved incident and request restricted recovery in APPLEPIE")
        }
    }

    private func checkout(_ request: LeaseRequest) async throws -> CaptureResponse {
        if work != nil { return try registerCheckout(request) }
        guard !markerChanging else { throw CombinedResourceLeasePolicy.Denial.operationInProgress }

        return try await withCheckedThrowingContinuation { reply in
            pendingCheckouts.append(PendingCheckout(request: request, revision: revocations, reply: reply))
            startMarkerProbe()
        }
    }

    private func registerCheckout(_ request: LeaseRequest) throws -> CaptureResponse {
        guard let checkoutID = request.checkoutID, let display = request.display else {
            return failure("invalid_request", "Supply checkout identity and display metadata")
        }
        guard request.checkoutEpoch == checkoutEpoch else {
            return failure("stale_checkout_epoch", "Read status and start a new checkout with its checkout_epoch")
        }
        let key = CheckoutKey(session: request.session, id: checkoutID)
        var reply = CaptureResponse.leaseReply()
        let waiter = waiters[request.session]
        if let owner, owner.handle.client == request.session {
            guard owner.checkoutID == checkoutID else { throw CombinedResourceLeasePolicy.Denial.staleLease }
            if let ticket = request.ticket, owner.claimedTicket != ticket {
                throw CombinedResourceLeasePolicy.Denial.staleTicket
            }
            if !retiredCheckouts.contains(key) && policy.retryCheckout(owner.handle) {
                reply.leaseToken = owner.token
                return reply
            }
            retireCheckout(checkoutID, session: request.session)
        }
        if retiredCheckouts.contains(key) {
            if request.ticket != nil { throw CombinedResourceLeasePolicy.Denial.staleTicket }
            return failure("checkout_retired", "Start a new checkout with a fresh checkout_id")
        }
        if let waiter, waiter.checkoutID != checkoutID {
            throw CombinedResourceLeasePolicy.Denial.staleTicket
        }
        if let ticket = request.ticket, waiter?.token != ticket {
            throw CombinedResourceLeasePolicy.Denial.staleTicket
        }
        switch try policy.request(client: request.session, claiming: waiter?.handle) {
        case .checkedOut(let handle):
            if owner?.handle != handle {
                owner = Owner(checkoutID: checkoutID, claimedTicket: waiter?.token, handle: handle, display: waiter?.display ?? display)
                record(.checkedOut, thread: owner!.display)
                completed = nil
            }
            waiters.removeValue(forKey: request.session)
            reply.leaseToken = owner?.token
        case .queued(let handle):
            let entry = waiter.flatMap { $0.handle == handle ? $0 : nil } ?? Waiter(display: display, checkoutID: checkoutID, handle: handle)
            waiters[request.session] = entry
            reply.ticket = entry.token
        }
        return reply
    }

    private func record(_ event: LeaseHistoryEntry.Event, thread: LeaseDisplay) {
        history.insert(LeaseHistoryEntry(event: event, thread: thread), at: 0)
        if history.count > 500 { history.removeLast(history.count - 500) }
    }

    private func retireCheckout(_ id: UUID, session: String) {
        retiredCheckouts.insert(CheckoutKey(session: session, id: id))
    }

    private func isOverdue(_ work: Work) -> Bool {
        now() >= work.handle.deadline
    }

    private func admissionReply(_ work: Work) -> CaptureResponse {
        var reply = isOverdue(work)
            ? failure("operation_overdue", "The budget has elapsed. Use this token only to report verified completion.")
            : CaptureResponse.leaseReply()
        reply.operationToken = work.token
        return reply
    }

    static func markerExists(_ marker: URL) -> Bool {
        var attributes = stat()
        return lstat(marker.path, &attributes) == 0 || errno != ENOENT
    }

    @discardableResult
    private func startMarkerProbe() -> Task<Void, Never> {
        if let markerLookup { return markerLookup }
        let task = Task {
            markerBlocked = (try? await interlockWorker.run { [lookupMarker, marker] in lookupMarker(marker) }) ?? true
            let startup = !startupProbed
            startupProbed = true
            if !markerBlocked && work == nil && incident == nil {
                // A lock may outlive a lost finish reply or a crash between operations.
                // A live new client holds the controller fence; do not quarantine that reservation.
                do {
                    let orphan = startup ? try recoveryStore.snapshot() : try recoveryStore.withDrainedController { try recoveryStore.snapshot() }
                    if let orphan {
                        let record = RecoveryIncident(owner: nil, kind: "orphan-reservation", scope: nil, reservation: orphan)
                        markerBlocked = true
                        try recoveryStore.save(record)
                        incident = record
                    }
                } catch {
                    // Startup cannot establish a trustworthy reservation identity.
                    if startup { markerBlocked = true }
                }
            }
            if markerBlocked && incident == nil {
                do {
                    if let existing = try recoveryStore.inspect() { incident = existing }
                    else if try recoveryStore.isEmptyLegacyMarker() {
                        incident = RecoveryIncident(owner: nil, kind: "legacy", scope: nil, reservation: try recoveryStore.snapshot())
                    }
                } catch {
                    incident = try? recoveryStore.damagedIncident(error)
                    markerBlocked = true
                }
            }
            // Register the batch on this actor before any resumed caller can race for a lease.
            for pending in pendingCheckouts {
                pending.reply.resume(with: Result {
                    guard pending.revision == revocations else { throw CombinedResourceLeasePolicy.Denial.unauthorized }
                    guard !markerBlocked else {
                        return failure("operation_unresolved", "Inspect the unresolved incident and request restricted recovery in APPLEPIE")
                    }
                    _ = synchronizedStatus()
                    return try registerCheckout(pending.request)
                })
            }
            pendingCheckouts.removeAll()
            markerLookup = nil
        }
        markerLookup = task
        return task
    }

    private func begin(_ owner: Owner, sequence: Int?, budget: Int, scope: String?) async throws -> Work {
        guard recoveryPhase == .quarantined, !operationFailed, !markerChanging, markerLookup == nil else { throw CombinedResourceLeasePolicy.Denial.operationInProgress }
        let duration = Duration.seconds(budget)
        try policy.checkOperationAdmission(using: owner.handle, budget: duration)
        guard !markerBlocked else { throw LocalSocketError.systemCall("create operation interlock", EEXIST) }
        markerChanging = true
        defer { markerChanging = false }
        let record = RecoveryIncident(owner: owner.display, kind: sequence == nil ? "capture" : "fpga", scope: scope, reservation: try recoveryStore.snapshot(), session: owner.handle.client, budget: budget, sequence: sequence)
        do {
            try await interlockWorker.run { [marker, recoveryStore] in
                guard !Self.markerExists(marker) else { throw LocalSocketError.systemCall("create operation interlock", EEXIST) }
                try recoveryStore.save(record)
            }
        } catch {
            markerBlocked = true
            throw error
        }
        do {
            // Revoke, check-in or a tenure boundary may have retired the lease during the write.
            let handle = try policy.beginOperation(using: owner.handle, budget: duration)
            let admitted = Work(handle: handle, sequence: sequence, budget: budget, scope: scope)
            incident = record
            work = admitted
            return admitted
        } catch {
            try await clearMarker()
            throw error
        }
    }

    private func finish(_ finished: Work) async throws {
        guard !markerChanging, recoveryPhase == .quarantined else { throw CombinedResourceLeasePolicy.Denial.operationInProgress }
        markerChanging = true
        defer { markerChanging = false }
        // Only called after the cooperative executor confirms quiescence.
        try await clearMarker()
        policy.finishOperation(finished.handle)
        work = nil
        if finished.sequence != nil { completed = finished }
    }

    private func clearMarker() async throws {
        do {
            try await interlockWorker.run { [marker] in
                guard unlink(marker.path) == 0 || errno == ENOENT else {
                    throw LocalSocketError.systemCall("clear operation interlock", errno)
                }
            }
            markerBlocked = false
            incident = nil
        } catch {
            markerBlocked = true
            throw error
        }
    }

    private func recoveryStatus() -> RecoveryStatus? {
        guard let incident else { return nil }
        let phase = work != nil && recoveryPhase == .quarantined && !operationFailed && !captureCleanupFailed && work.map(isOverdue) != true ? "active" : recoveryPhase.rawValue
        return RecoveryStatus(incidentID: incident.id, kind: incident.kind, scope: incident.scope,
                              reservation: incident.reservation, phase: phase, attempt: incident.attempts.last, failure: incident.failure, owner: incident.owner, session: incident.session, budget: incident.budget, sequence: incident.sequence, created: incident.created, attempts: incident.attempts, damagedRecord: incident.damagedRecord)
    }

    private func handleRecovery(_ request: LeaseRequest) throws -> CaptureResponse {
        guard !markerChanging, markerLookup == nil, !captureExecuting else {
            return failure("operation_in_progress", "Wait for the admitted capture or bookkeeping to drain")
        }
        switch request.command {
        case .recoveryRequest:
            if recoveryPhase == .approved, let deadline = approvalDeadline, now() >= deadline {
                recoveryToken = nil; recoveryPhase = .quarantined
            }
            guard recoveryPhase != .review else { return failure("recovery_busy", "Operator must review the retained recovery result first") }
            guard work == nil || work.map(isOverdue) == true || captureCleanupFailed || operationFailed else {
                return failure("operation_in_progress", "The existing operation is still within its admitted budget")
            }
            if recoveryPhase == .running {
                guard let deadline = recoveryDeadline, now() >= deadline else {
                    return failure("recovery_busy", "Recovery is already running; verify its controller has stopped before retrying")
                }
                // A timeout alone never releases anything. Operator must approve a new drain.
                recoveryToken = nil
                recoveryPhase = .quarantined
            }
            if incident == nil {
                let reservation = try recoveryStore.snapshot()
                guard markerBlocked || LocalLeaseCoordinator.markerExists(marker) || reservation != nil else {
                    return failure("no_incident", "No unresolved operation or compatibility reservation")
                }
                do {
                    let prior = try recoveryStore.inspect()
                    incident = prior ?? RecoveryIncident(owner: owner?.display, kind: "legacy", scope: nil, reservation: reservation)
                } catch {
                    incident = try recoveryStore.damagedIncident(error)
                }
            }
            guard var record = incident, let plan = request.plan else { return failure("invalid_request", "Supply a recovery plan digest") }
            guard plan.range(of: "^(diagnose|restore|operator-evidence):[0-9a-f]{64}$", options: .regularExpression) != nil else {
                return failure("invalid_request", "Supply a recognized recovery plan identity")
            }
            // Only the specifically retained legacy incident may use this adapter.
            if record.reservation?.hasSuffix(RecoveryStore.task14OwnerDigest) == true, plan.hasPrefix("operator-evidence:") {
                return failure("recovery_scope_denied", "Task 14 requires the independently verified flash adapter")
            }
            if plan.hasPrefix("restore:") || plan.hasPrefix("diagnose:") {
                guard ["legacy", "damaged-record"].contains(record.kind), record.reservation?.hasSuffix(RecoveryStore.task14OwnerDigest) == true,
                      plan.hasSuffix(RecoveryStore.task14AuthorizationDigest) else {
                    return failure("recovery_scope_denied", "Prior authorization is not bound to this incident")
                }
            }
            if recoveryPhase == .requested || recoveryPhase == .approved {
                guard record.attempts.last?.session == request.session, record.attempts.last?.plan == plan else {
                    return failure("recovery_busy", "Another recovery request awaits operator review")
                }
            } else {
                record.attempts.append(RecoveryAttempt(id: UUID(), session: request.session, plan: plan, requested: Date()))
                try recoveryStore.preserveDamagedRecord(record)
                try recoveryStore.save(record)
                incident = record
                recoveryPhase = .requested
                policy.revoke()
                // Once recovery is requested, the old normal operation may never clear the incident.
                if work != nil { operationFailed = true }
            }
            var reply = CaptureResponse.leaseReply()
            reply.recovery = recoveryStatus()
            if recoveryPhase == .approved { reply.recoveryToken = recoveryToken }
            return reply
        case .recoveryBegin:
            guard recoveryPhase == .approved, let deadline = approvalDeadline, now() < deadline, request.recoveryToken == recoveryToken,
                  incident?.attempts.last?.session == request.session else {
                return failure("stale_recovery", "Request and obtain fresh operator recovery approval")
            }
            guard let record = incident, try recoveryStore.matches(record) else { return failure("operation_unresolved", "Reservation identity changed") }
            recoveryPhase = .running
            recoveryDeadline = now() + .seconds(600)
            var reply = CaptureResponse.leaseReply(); reply.recovery = recoveryStatus(); return reply
        case .recoveryReport:
            guard recoveryPhase == .running, request.recoveryToken == recoveryToken,
                  var record = incident, record.attempts.last?.session == request.session else {
                return failure("stale_recovery", "Recovery credential is no longer current")
            }
            let index = record.attempts.count - 1
            record.attempts[index].result = (recoveryDeadline.map { now() >= $0 } == true) ? "failed" : request.result
            record.attempts[index].evidence = request.evidence
            try recoveryStore.save(record)
            incident = record
            recoveryToken = nil
            recoveryPhase = record.attempts[index].result == "verified" ? .review : .quarantined
            var reply = CaptureResponse.leaseReply(); reply.recovery = recoveryStatus(); return reply
        default: return failure("unsupported_command", "Unsupported recovery command")
        }
    }

    /// Called only by the operator UI, never the socket. The operator verifies
    /// old controllers (including legacy processes) and reviews the exact plan.
    public func approveRecovery(attemptID: UUID, drain: String) throws {
        guard recoveryPhase == .requested, !markerChanging, !captureExecuting,
              var record = incident, record.attempts.last?.id == attemptID,
              !drain.trimmingCharacters(in: .whitespacesAndNewlines).isEmpty else { throw ProtocolError.invalidFields }
        try recoveryStore.withDrainedController {
            guard try recoveryStore.matches(record) else { throw LocalSocketError.occupiedByOtherFile }
            record.attempts[record.attempts.count-1].drain = drain
            try recoveryStore.save(record)
            policy.revoke()
            if let work { _ = policy.finishOperation(work.handle) }
            work = nil; completed = nil; captureCleanupFailed = false; operationFailed = false
            _ = synchronizedStatus()
            incident = record; markerBlocked = true
            recoveryToken = UUID(); recoveryPhase = .approved; approvalDeadline = now() + .seconds(600)
        }
    }

    public func rejectRecovery(attemptID: UUID, reason: String) throws {
        guard !captureExecuting, !markerChanging, var record = incident,
              record.attempts.last?.id == attemptID else { throw ProtocolError.invalidFields }
        try recoveryStore.withDrainedController {
            record.attempts[record.attempts.count-1].review = reason
            try recoveryStore.save(record)
            incident = record; recoveryToken = nil; recoveryPhase = .quarantined
            if work != nil { operationFailed = true }
        }
    }

    public func completeRecovery(attemptID: UUID, review: String) throws {
        guard recoveryPhase == .review, var record = incident,
              record.attempts.last?.id == attemptID, record.attempts.last?.result == "verified",
              !review.trimmingCharacters(in: .whitespacesAndNewlines).isEmpty else { throw ProtocolError.invalidFields }
        try recoveryStore.withDrainedController {
            record.attempts[record.attempts.count-1].review = review
            try recoveryStore.resolve(record)
            incident = nil; markerBlocked = false; recoveryPhase = .quarantined
            policy.revoke()
        }
    }

    private func failure(_ code: String, _ message: String) -> CaptureResponse {
        .failure(code, message).withVersion(LeaseRequest.version)
    }
}
