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
        let pid: Int32?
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
    private let interlockWorker = SerialWorker(label: "com.ananabanana.APPLEPIE.interlock")
    private let lookupMarker: @Sendable (URL) -> Bool
    // Unknown is fail-closed until startup or checkout verifies the interlock.
    private var markerBlocked = true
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

    public init(socketURL: URL, now: (@Sendable () -> Duration)? = nil) {
        self.init(socketURL: socketURL, now: now, markerLookup: Self.markerExists)
    }

    init(socketURL: URL, now: (@Sendable () -> Duration)?, markerLookup: @escaping @Sendable (URL) -> Bool) {
        self.lookupMarker = markerLookup
        marker = socketURL.deletingLastPathComponent().appendingPathComponent("operation-unresolved")
        let clock = ContinuousClock()
        let origin = clock.now
        let elapsed: @Sendable () -> Duration = now ?? { origin.duration(to: clock.now) }
        self.now = elapsed
        policy = CombinedResourceLeasePolicy(now: elapsed)
    }

    public func authorize() { policy.authorize() }
    public func revoke() {
        revocations += 1
        policy.revoke()
    }

    func checkStartupInterlock() async {
        if work == nil && !markerChanging { await startMarkerProbe().value }
    }

    public func operatorStatus() async -> OperatorLeaseStatus {
        await expireStaleWork()
        if work == nil && markerBlocked && !markerChanging && markerLookup == nil { startMarkerProbe() }
        let status = synchronizedStatus()
        let reconciliation = captureCleanupFailed || work.map(isOverdue) == true || markerBlocked
        return OperatorLeaseStatus(
            history: history, authorized: status.authorized, owner: owner?.display,
            leaseAge: status.owner.map { now() - $0.checkedOutAt },
            waiters: status.waitingClients.compactMap { waiters[$0]?.display },
            idleRemaining: reconciliation ? nil : status.idleRemaining,
            operationActive: status.activeOperation != nil, draining: status.draining,
            reconciliationRequired: reconciliation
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
        await expireStaleWork()
        let status = synchronizedStatus()
        do {
            switch request.command {
            case .status:
                if work == nil && markerBlocked && !markerChanging && markerLookup == nil { startMarkerProbe() }
                var reply = CaptureResponse.leaseReply()
                reply.leaseStatus = LeaseStatus(authorized: status.authorized, checkoutEpoch: checkoutEpoch,
                                               owner: owner?.display,
                                               waitingCount: status.waitingClients.count,
                                               operationUnresolved: work != nil || markerBlocked,
                                               operationOverdue: work.map(isOverdue))
                return reply
            case .checkout:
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
                    guard !markerChanging else { throw CombinedResourceLeasePolicy.Denial.operationInProgress }
                    guard let sequence = request.sequence, let budget = request.budget else {
                        return failure("invalid_request", "Supply an operation sequence and budget")
                    }
                    if let existing = work, existing.sequence == sequence {
                        guard existing.budget == budget, existing.pid == request.pid else {
                            return failure("invalid_sequence", "A retry must use the original budget and process ID")
                        }
                        return admissionReply(existing)
                    }
                    if completed?.sequence == sequence {
                        return failure("operation_already_completed", "This sequence has already finished")
                    }
                    guard sequence > (completed?.sequence ?? 0) else {
                        return failure("invalid_sequence", "Use an increasing operation sequence within this lease")
                    }
                    return admissionReply(try await begin(owner, sequence: sequence, budget: budget, pid: request.pid))
                case .finishOperation:
                    if completed?.token == request.operation { return .leaseReply() }
                    guard let work, work.sequence != nil, work.token == request.operation else {
                        return failure("stale_operation", "Supply the operation token admitted under this lease")
                    }
                    try await finish(work)
                    return .leaseReply()
                case .capture:
                    guard let camera = request.camera else { return failure("invalid_request", "Supply a camera") }
                    let admitted = try await begin(owner, sequence: nil, budget: Int(CaptureProtocol.captureTimeout))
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
                        if work?.token == admitted.token { captureCleanupFailed = true }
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
            return failure("operation_unresolved", "Previous operation is unresolved; it expires automatically 20 minutes after its budget")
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
            ? failure("operation_overdue", "The budget has elapsed. The abandoned operation expires automatically after 20 minutes.")
            : CaptureResponse.leaseReply()
        reply.operationToken = work.token
        return reply
    }

    static func processExited(_ pid: Int32?) -> Bool {
        guard let pid, pid > 1 else { return false }
        return Darwin.kill(pid, 0) == -1 && errno == ESRCH
    }

    static func markerExists(_ marker: URL) -> Bool {
        var attributes = stat()
        guard lstat(marker.path, &attributes) == 0 else { return errno != ENOENT }
        // New markers store the admitted deadline as mtime. Legacy empty
        // markers use their original mtime and expire by the same rule.
        let deadline = Double(attributes.st_mtimespec.tv_sec) + Double(attributes.st_mtimespec.tv_nsec) / 1e9
        guard attributes.st_mode & S_IFMT == S_IFREG, attributes.st_uid == getuid(),
              attributes.st_size <= 32 else {
            // Old structured markers also expire by age; never follow symlinks.
            guard attributes.st_mode & S_IFMT == S_IFREG, attributes.st_uid == getuid(), Date().timeIntervalSince1970 >= deadline + 1200 else { return true }
            return unlink(marker.path) != 0 && errno != ENOENT
        }
        let pid = (try? String(contentsOf: marker, encoding: .utf8)).flatMap(Int32.init)
        guard processExited(pid) || Date().timeIntervalSince1970 >= deadline + 1200 else { return true }
        return unlink(marker.path) != 0 && errno != ENOENT
    }

    private func expireStaleWork() async {
        guard let abandoned = work, !markerChanging,
              Self.processExited(abandoned.pid) || now() >= abandoned.handle.deadline + CombinedResourceLeasePolicy.staleOperationGrace else { return }
        markerChanging = true
        defer { markerChanging = false }
        do {
            let exited = Self.processExited(abandoned.pid)
            try await clearMarker()
            guard policy.expireOperation(abandoned.handle, processExited: exited) else { return }
            work = nil
            completed = nil
            captureCleanupFailed = false
            _ = synchronizedStatus()
        } catch {
            // Retry on the next request or UI status refresh.
            markerBlocked = true
        }
    }

    @discardableResult
    private func startMarkerProbe() -> Task<Void, Never> {
        if let markerLookup { return markerLookup }
        let task = Task {
            markerBlocked = (try? await interlockWorker.run { [lookupMarker, marker] in lookupMarker(marker) }) ?? true
            // Register the batch on this actor before any resumed caller can race for a lease.
            for pending in pendingCheckouts {
                pending.reply.resume(with: Result {
                    guard pending.revision == revocations else { throw CombinedResourceLeasePolicy.Denial.unauthorized }
                    guard !markerBlocked else {
                        return failure("operation_unresolved", "Previous operation is unresolved; it expires automatically 20 minutes after its budget")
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

    private func begin(_ owner: Owner, sequence: Int?, budget: Int, pid: Int32? = nil) async throws -> Work {
        guard !markerChanging, markerLookup == nil else { throw CombinedResourceLeasePolicy.Denial.operationInProgress }
        if Self.processExited(pid) { throw CombinedResourceLeasePolicy.Denial.staleLease }
        let duration = Duration.seconds(budget)
        try policy.checkOperationAdmission(using: owner.handle, budget: duration)
        guard !markerBlocked else { throw LocalSocketError.systemCall("create operation interlock", EEXIST) }
        markerChanging = true
        defer { markerChanging = false }
        do {
            let deadline = Date().addingTimeInterval(Double(budget))
            try await interlockWorker.run { [marker] in
                let fd = Darwin.open(marker.path, O_WRONLY | O_CREAT | O_EXCL | O_NOFOLLOW | O_CLOEXEC, 0o600)
                guard fd >= 0 else { throw LocalSocketError.systemCall("create operation interlock", errno) }
                if let pid {
                    let bytes = Array(String(pid).utf8)
                    let written = bytes.withUnsafeBytes { Darwin.write(fd, $0.baseAddress, $0.count) }
                    if written != bytes.count { Darwin.close(fd); throw LocalSocketError.systemCall("write operation interlock", EIO) }
                }
                Darwin.close(fd)
                // Keep the expiry deadline across a broker restart.
                try FileManager.default.setAttributes([.modificationDate: deadline], ofItemAtPath: marker.path)
            }
        } catch {
            markerBlocked = true
            throw error
        }
        do {
            // Revoke, check-in or a tenure boundary may have retired the lease during the write.
            let handle = try policy.beginOperation(using: owner.handle, budget: duration)
            let admitted = Work(handle: handle, sequence: sequence, budget: budget, pid: pid)
            work = admitted
            return admitted
        } catch {
            try await clearMarker()
            throw error
        }
    }

    private func finish(_ finished: Work) async throws {
        guard work?.token == finished.token else { throw CombinedResourceLeasePolicy.Denial.staleLease }
        guard !markerChanging else { throw CombinedResourceLeasePolicy.Denial.operationInProgress }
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
        } catch {
            markerBlocked = true
            throw error
        }
    }

    private func failure(_ code: String, _ message: String) -> CaptureResponse {
        .failure(code, message).withVersion(LeaseRequest.version)
    }
}
