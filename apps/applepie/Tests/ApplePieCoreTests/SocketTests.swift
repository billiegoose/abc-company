import Darwin
import Foundation
import Testing
@testable import ApplePieCore

@Test func localSocketGatesMockCaptureAndRejectsInvalidRequests() async throws {
    let temporary = URL(fileURLWithPath: "/tmp/applepie-\(UUID().uuidString.prefix(8))", isDirectory: true)
    defer { try? FileManager.default.removeItem(at: temporary) }
    let socketURL = temporary.appendingPathComponent("lab.sock")
    let server = LocalCaptureSocket(socketURL: socketURL) { request, _ in
        #expect(request.thread == LeaseDisplay(threadID: "root-session", displayName: "Thread root-session"))
        return .failure("test_capture_denied", "Mock camera deliberately denied", camera: request.camera)
    }
    try server.start()
    defer { server.stop() }
    let secondServer = LocalCaptureSocket(socketURL: socketURL) { _, _ in .failure("unreachable", "Blocked") }
    #expect(throws: LocalSocketError.self) { try secondServer.start() }
    let overlong = try LocalCaptureClient.sendRaw(
        Data(repeating: 65, count: CaptureProtocol.maximumRequestBytes + 2) + Data([10]),
        socketURL: socketURL
    )
    #expect(overlong.code == "request_too_large")
    let response = try LocalCaptureClient.request(.init(camera: .board, session: "root-session"), socketURL: socketURL)
    #expect(response.ok == false)
    #expect(response.code == "lease_required")
    let client = try TestClient(socketURL: socketURL, session: "root-session")
    #expect(try client.checkout().code == "unauthorized")
    await server.leases.authorize()
    let lease = try #require(client.checkout().leaseToken)
    #expect(try client.send("capture", ["lease_token": UUID().uuidString, "camera": "board"]).code == "stale_lease")
    let capture = try client.send("capture", ["lease_token": lease.uuidString, "camera": "board"])
    #expect(capture.code == "test_capture_denied")
    #expect(capture.camera == .board)
    #expect(try client.send("capture", ["lease_token": lease.uuidString, "camera": "board", "thread_id": "forged"]).code == "invalid_request")
    let invalid = try LocalCaptureClient.sendRaw(
        Data(#"{"version":2,"camera":"board","command":"delete","session":"root-session"}"#.utf8) + Data([10]),
        socketURL: socketURL
    )
    #expect(invalid.code == "unsupported_command")
    let traversal = try LocalCaptureClient.sendRaw(
        Data(#"{"version":2,"camera":"monitor","command":"capture","session":"root-session","path":"../../secret"}"#.utf8) + Data([10]),
        socketURL: socketURL
    )
    #expect(traversal.code == "lease_required")
    #expect(try client.send("capture", ["lease_token": lease.uuidString, "camera": "board", "path": "../../secret"]).code == "invalid_request")
    #expect(try client.send("status", ["version": 999]).code == "unsupported_version")
    #expect(try client.send("status", ["version": true]).code == "invalid_request")
    #expect(try client.send("checkout", ["thread_id": "thread", "display_name": String(repeating: "é", count: 65)]).code == "invalid_metadata")
    #expect(try LocalCaptureClient.sendRaw(Data("{bad json\n".utf8), socketURL: socketURL).code == "invalid_request")
    var attributes = stat()
    #expect(lstat(socketURL.path, &attributes) == 0)
    #expect(attributes.st_mode & mode_t(0o777) == mode_t(0o600))
}

@Test func localSocketDoesNotOverwriteUnrelatedFiles() throws {
    let dir = FileManager.default.temporaryDirectory.appendingPathComponent("applepie-file-\(UUID().uuidString)")
    try FileManager.default.createDirectory(at: dir, withIntermediateDirectories: true)
    defer { try? FileManager.default.removeItem(at: dir) }
    let path = dir.appendingPathComponent("lab.sock")
    try Data("important".utf8).write(to: path)
    let server = LocalCaptureSocket(socketURL: path) { _, _ in .failure("denied", "Denied") }
    #expect(throws: LocalSocketError.self) { try server.start() }
    #expect(try String(contentsOf: path, encoding: .utf8) == "important")
}

private struct TestClient: Sendable {
    let socketURL: URL
    let session: String
    let checkoutID = UUID()
    let checkoutEpoch: UUID

    init(socketURL: URL, session: String) throws {
        self.socketURL = socketURL
        self.session = session
        checkoutEpoch = try #require(Self.send("status", [:], socketURL: socketURL, session: session)
            .leaseStatus?.checkoutEpoch)
    }

    func send(_ command: String, _ fields: [String: Any] = [:]) throws -> CaptureResponse {
        try Self.send(command, fields, socketURL: socketURL, session: session)
    }

    private static func send(_ command: String, _ fields: [String: Any], socketURL: URL, session: String) throws -> CaptureResponse {
        var request: [String: Any] = ["version": 3, "command": command, "session": session]
        request.merge(fields) { _, override in override }
        return try LocalCaptureClient.sendRaw(JSONSerialization.data(withJSONObject: request) + Data([10]),
                                              socketURL: socketURL)
    }

    func checkout(ticket: UUID? = nil) throws -> CaptureResponse {
        var fields = ["checkout_id": checkoutID.uuidString, "checkout_epoch": checkoutEpoch.uuidString,
                      "thread_id": session, "display_name": "Thread \(session)"]
        fields["ticket"] = ticket?.uuidString
        return try send("checkout", fields)
    }
}

private final class TestTime: @unchecked Sendable {
    private let lock = NSLock()
    private var seconds = 0

    func set(_ seconds: Int) { lock.withLock { self.seconds = seconds } }
    func now() -> Duration { lock.withLock { .seconds(seconds) } }
}

@Test func concurrentCheckoutPreservesFIFOAndQueueLiveness() async throws {
    let dir = URL(fileURLWithPath: "/tmp/applepie-\(UUID().uuidString.prefix(8))", isDirectory: true)
    defer { try? FileManager.default.removeItem(at: dir) }
    let url = dir.appendingPathComponent("lab.sock")
    let time = TestTime()
    let server = LocalCaptureSocket(socketURL: url, now: time.now) { _, _ in .failure("unexpected", "Unexpected capture") }
    try server.start()
    defer { server.stop() }
    await server.leases.authorize()

    let a = try TestClient(socketURL: url, session: "a")
    let b = try TestClient(socketURL: url, session: "b")
    let c = try TestClient(socketURL: url, session: "c")
    let d = try TestClient(socketURL: url, session: "d")
    async let aReply = Task.detached { try a.checkout() }.value
    async let bReply = Task.detached { try b.checkout() }.value
    let (first, second) = try await (aReply, bReply)
    #expect([first, second].filter { $0.leaseToken != nil }.count == 1)
    let (holder, queued, grant, queuedReply) = first.leaseToken != nil
        ? (a, b, first, second) : (b, a, second, first)
    let lease = try #require(grant.leaseToken)
    let ticket = try #require(queuedReply.ticket)
    #expect(try holder.checkout().leaseToken == lease)
    #expect(try TestClient(socketURL: url, session: holder.session).checkout().code == "stale_lease")
    let cTicket = try #require(c.checkout().ticket)
    let dTicket = try #require(d.checkout().ticket)
    #expect(try c.send("refresh", ["ticket": ticket.uuidString]).code == "stale_ticket")
    #expect(try queued.send("check_in", ["lease_token": lease.uuidString]).code == "stale_lease")
    #expect(try c.send("status").leaseStatus?.owner?.threadID == holder.session)
    #expect(try c.send("status").leaseToken == nil)

    time.set(20)
    #expect(try c.send("refresh", ["ticket": cTicket.uuidString]).ticket == cTicket)
    #expect(try queued.send("refresh", ["ticket": ticket.uuidString]).ticket == ticket)
    time.set(30)
    #expect(try d.checkout(ticket: dTicket).code == "stale_ticket")
    #expect(try holder.send("check_in", ["lease_token": lease.uuidString]).ok)
    #expect(try holder.checkout().code == "checkout_retired")
    #expect(try c.send("refresh", ["ticket": cTicket.uuidString]).ticket == cTicket)
    #expect(try c.checkout(ticket: cTicket).ticket == cTicket)
    let next = try #require(queued.checkout(ticket: ticket).leaseToken)
    #expect(try queued.checkout(ticket: ticket).leaseToken == next)
    #expect(try c.send("cancel", ["ticket": cTicket.uuidString]).ok)
    #expect(try c.checkout(ticket: cTicket).code == "stale_ticket")
    #expect(try holder.send("check_in", ["lease_token": lease.uuidString]).code == "stale_lease")
    #expect(try queued.send("check_in", ["lease_token": next.uuidString]).ok)
    #expect(try queued.checkout().code == "checkout_retired")
    #expect(try queued.send("status").leaseStatus?.owner == nil)
    let fresh = try TestClient(socketURL: url, session: queued.session)
    let freshLease = try #require(fresh.checkout().leaseToken)
    #expect(freshLease != next)

    time.set(3631)
    #expect(try holder.send("status").leaseStatus?.authorized == true)
    #expect(try holder.checkout().code == "checkout_retired")
    #expect(try holder.send("status").leaseStatus?.waitingCount == 0)
    #expect(try fresh.send("check_in", ["lease_token": freshLease.uuidString]).ok)
    #expect(try holder.checkout().code == "checkout_retired")
    #expect(try holder.send("status").leaseStatus?.owner == nil)
}

@Test func unresolvedOperationBlocksHandoffAndSurvivesBrokerRestart() async throws {
    let dir = URL(fileURLWithPath: "/tmp/applepie-\(UUID().uuidString.prefix(8))", isDirectory: true)
    defer { try? FileManager.default.removeItem(at: dir) }
    let url = dir.appendingPathComponent("lab.sock")
    let marker = dir.appendingPathComponent("operation-unresolved")
    let time = TestTime()
    let server = LocalCaptureSocket(socketURL: url, now: time.now) { _, _ in .failure("unexpected", "Unexpected capture") }
    try server.start()
    defer { server.stop() }
    await server.leases.authorize()

    let a = try TestClient(socketURL: url, session: "a")
    let b = try TestClient(socketURL: url, session: "b")
    let lease = try #require(a.checkout().leaseToken)
    var begin: [String: Any] = ["lease_token": lease.uuidString, "sequence": 1, "budget_seconds": 1]
    let token = try #require(a.send("begin_operation", begin).operationToken)
    let retry = try a.send("begin_operation", begin)
    #expect(retry.ok && retry.operationToken == token)
    #expect(try a.send("status").leaseStatus?.operationOverdue == false)
    time.set(1)
    let overdue = try a.send("begin_operation", begin)
    #expect(!overdue.ok && overdue.code == "operation_overdue" && overdue.operationToken == token)
    #expect(try a.send("status").leaseStatus?.operationOverdue == true)
    #expect(try a.send("begin_operation", ["lease_token": lease.uuidString, "sequence": 2, "budget_seconds": 1]).code == "operation_in_progress")
    #expect(try a.send("finish_operation", ["lease_token": lease.uuidString, "operation_token": UUID().uuidString]).code == "stale_operation")
    time.set(601)
    let ticket = try #require(b.checkout().ticket)
    #expect(try a.send("check_in", ["lease_token": lease.uuidString]).ok)
    #expect(try a.checkout().code == "checkout_retired")
    #expect(try b.send("status").leaseStatus?.waitingCount == 1)
    #expect(try b.checkout(ticket: ticket).ticket == ticket)
    #expect(try b.send("status").leaseStatus?.operationUnresolved == true)

    let finish = ["lease_token": lease.uuidString, "operation_token": token.uuidString]
    #expect(try a.send("finish_operation", finish).ok)
    #expect(try a.checkout().code == "checkout_retired")
    let bLease = try #require(b.checkout(ticket: ticket).leaseToken)
    #expect(try b.send("finish_operation", ["lease_token": bLease.uuidString, "operation_token": token.uuidString]).code == "stale_operation")
    begin["lease_token"] = bLease.uuidString
    let bToken = try #require(b.send("begin_operation", begin).operationToken)
    let bFinish = ["lease_token": bLease.uuidString, "operation_token": bToken.uuidString]
    #expect(try b.send("finish_operation", bFinish).ok)
    #expect(try b.send("finish_operation", bFinish).ok)
    #expect(try b.send("begin_operation", begin).code == "operation_already_completed")
    begin["sequence"] = 2
    let unresolved = try #require(b.send("begin_operation", begin).operationToken)
    #expect(try Data(contentsOf: marker).isEmpty)
    server.stop()

    let restarted = LocalCaptureSocket(socketURL: url) { _, _ in .failure("unexpected", "Unexpected capture") }
    try restarted.start()
    defer { restarted.stop() }
    #expect(try a.send("status").leaseStatus?.authorized == false)
    #expect(try a.send("status").leaseStatus?.operationUnresolved == true)
    #expect(try a.send("status").leaseStatus?.operationOverdue == nil)
    await restarted.leases.authorize()
    #expect(try a.checkout().code == "operation_unresolved")
    #expect(try b.send("finish_operation", ["lease_token": bLease.uuidString, "operation_token": unresolved.uuidString]).code == "stale_lease")
    // Age the persisted deadline; a restart clears the expired interlock automatically.
    restarted.stop()
    try FileManager.default.setAttributes([.modificationDate: Date().addingTimeInterval(-1201)], ofItemAtPath: marker.path)
    let reconciled = LocalCaptureSocket(socketURL: url) { _, _ in .failure("unexpected", "Unexpected capture") }
    try reconciled.start()
    defer { reconciled.stop() }
    let fresh = try TestClient(socketURL: url, session: a.session)
    #expect(try fresh.checkout().code == "unauthorized")
    await reconciled.leases.authorize()
    #expect(try a.checkout().code == "stale_checkout_epoch")
    #expect(try fresh.checkout().leaseToken != nil)
}


@Test func captureWithUnconfirmedCleanupKeepsTheInterlock() async throws {
    struct UnconfirmedCleanup: Error {}
    let dir = URL(fileURLWithPath: "/tmp/applepie-\(UUID().uuidString.prefix(8))", isDirectory: true)
    defer { try? FileManager.default.removeItem(at: dir) }
    let url = dir.appendingPathComponent("lab.sock")
    let server = LocalCaptureSocket(socketURL: url) { _, _ in throw UnconfirmedCleanup() }
    try server.start()
    defer { server.stop() }
    await server.leases.authorize()

    let a = try TestClient(socketURL: url, session: "a")
    let b = try TestClient(socketURL: url, session: "b")
    let lease = try #require(a.checkout().leaseToken)
    let capture = try a.send("capture", ["lease_token": lease.uuidString, "camera": "board"])
    #expect(capture.code == "operation_unresolved")
    #expect(capture.operationToken == nil)
    #expect(await server.leases.operatorStatus().reconciliationRequired)
    #expect(try a.send("check_in", ["lease_token": lease.uuidString]).ok)
    #expect(try b.checkout().ticket != nil)
    #expect(try b.send("status").leaseStatus?.operationUnresolved == true)
    #expect(FileManager.default.fileExists(atPath: dir.appendingPathComponent("operation-unresolved").path))
}

@Test(.timeLimit(.minutes(1)))
func operatorStatusTracksCaptureDrainAndIdleWithoutClientTraffic() async throws {
    let dir = URL(fileURLWithPath: "/tmp/applepie-\(UUID().uuidString.prefix(8))", isDirectory: true)
    defer { try? FileManager.default.removeItem(at: dir) }
    let url = dir.appendingPathComponent("lab.sock")
    let time = TestTime()
    let (started, start) = AsyncStream<Void>.makeStream()
    let (release, complete) = AsyncStream<Void>.makeStream()
    defer { complete.finish() }
    let server = LocalCaptureSocket(socketURL: url, now: time.now) { request, _ in
        start.yield()
        for await _ in release { break }
        return .failure("mock_completed", "Synthetic capture finished", camera: request.camera)
    }
    try server.start()
    defer { server.stop() }

    #expect(await !server.leases.operatorStatus().authorized)
    await server.leases.checkStartupInterlock()
    await server.leases.authorize()
    #expect(await server.leases.operatorStatus().idleRemaining == .seconds(3600))
    time.set(10)
    #expect(await server.leases.operatorStatus().idleRemaining == .seconds(3590))

    let a = try TestClient(socketURL: url, session: "a")
    let b = try TestClient(socketURL: url, session: "b")
    let c = try TestClient(socketURL: url, session: "c")
    let lease = try #require(a.checkout().leaseToken)
    let fields = ["lease_token": lease.uuidString, "camera": "board"]
    time.set(609)
    let bTicket = try #require(b.checkout().ticket)
    let cTicket = try #require(c.checkout().ticket)
    #expect(try b.send("capture", fields).code == "stale_lease")
    let pending = Task.detached { try a.send("capture", fields) }
    var events = started.makeAsyncIterator()
    await events.next()
    time.set(610)
    let draining = await server.leases.operatorStatus()
    #expect(draining.owner?.displayName == "Thread a")
    #expect(draining.owner?.threadID == "a")
    #expect(draining.leaseAge == .seconds(600))
    #expect(draining.waiters.map(\.threadID) == ["b", "c"])
    #expect(draining.operationActive && draining.draining)
    #expect(draining.idleRemaining == nil)
    #expect(try a.send("capture", fields).code == "lease_yielding")
    #expect(try b.checkout(ticket: bTicket).ticket == bTicket)
    complete.finish()
    #expect(try await pending.value.code == "mock_completed")
    #expect(await server.leases.operatorStatus().idleRemaining == nil)
    let next = try #require(b.checkout(ticket: bTicket).leaseToken)
    #expect(try c.send("cancel", ["ticket": cTicket.uuidString]).ok)
    #expect(try b.send("check_in", ["lease_token": next.uuidString]).ok)
    #expect(await server.leases.operatorStatus().idleRemaining == .seconds(3600))
    time.set(4210)
    let expired = await server.leases.operatorStatus()
    #expect(!expired.authorized && expired.idleRemaining == nil)
}

@MainActor
@Test(.timeLimit(.minutes(1)))
func operatorCanRevokeWhileCameraWorkerIsStalled() async throws {
    let dir = URL(fileURLWithPath: "/tmp/applepie-\(UUID().uuidString.prefix(8))", isDirectory: true)
    defer { try? FileManager.default.removeItem(at: dir) }
    let url = dir.appendingPathComponent("lab.sock")
    let time = TestTime()
    let worker = SerialWorker(label: "test.camera")
    let (enteredWorker, entered) = AsyncStream<Void>.makeStream()
    let allowCleanup = DispatchSemaphore(value: 0)
    defer { allowCleanup.signal() }

    let backend: @MainActor @Sendable (CaptureRequest) async throws -> CaptureResponse = { request in
        try await worker.run {
            entered.yield()
            guard allowCleanup.wait(timeout: .now() + .seconds(10)) == .success else {
                return .failure("mock_timed_out", "Operator was unable to release the stalled camera")
            }
            return .failure("mock_completed", "Camera worker confirmed cleanup", camera: request.camera)
        }
    }
    let server = LocalCaptureSocket(socketURL: url, now: time.now) { request, _ in
        try await backend(request)
    }
    try server.start()
    defer { server.stop() }
    await server.leases.authorize()

    let owner = try TestClient(socketURL: url, session: "owner")
    let waiter = try TestClient(socketURL: url, session: "waiter")
    let lease = try #require(owner.checkout().leaseToken)
    let fields = ["lease_token": lease.uuidString, "camera": "board"]
    let pending = Task.detached { try owner.send("capture", fields) }
    var events = enteredWorker.makeAsyncIterator()
    await events.next()

    #expect(await server.leases.operatorStatus().leaseAge == .zero)
    time.set(21)
    let overdue = await server.leases.operatorStatus()
    #expect(overdue.leaseAge == .seconds(21))
    #expect(overdue.reconciliationRequired && overdue.operationActive)
    #expect(try waiter.checkout().ticket != nil)

    await server.leases.revoke()
    let draining = await server.leases.operatorStatus()
    #expect(!draining.authorized && draining.draining && draining.operationActive)
    #expect(draining.owner?.threadID == "owner" && draining.waiters.isEmpty)
    #expect(try owner.send("capture", fields).code == "unauthorized")
    #expect(FileManager.default.fileExists(atPath: dir.appendingPathComponent("operation-unresolved").path))

    allowCleanup.signal()
    #expect(try await pending.value.code == "operation_overdue")
    let finished = await server.leases.operatorStatus()
    #expect(!finished.authorized && !finished.operationActive && finished.owner == nil)
    #expect(!finished.reconciliationRequired)
}

@Test func captureBudgetSpansStartupAndTheFrameLatch() async throws {
    let dir = URL(fileURLWithPath: "/tmp/applepie-\(UUID().uuidString.prefix(8))", isDirectory: true)
    defer { try? FileManager.default.removeItem(at: dir) }
    let url = dir.appendingPathComponent("lab.sock")
    let time = TestTime()
    let server = LocalCaptureSocket(socketURL: url, now: time.now) { _, budget in
        #expect(budget.remaining == .seconds(20))
        time.set(19)
        #expect(budget.remaining == .seconds(1))
        let latch = FrameCaptureLatch()
        latch.arm(request: 1, deadline: budget)
        time.set(20)
        #expect(latch.consume() == nil)
        #expect(throws: CaptureDeadline.Expired.self) { try budget.check() }
        latch.arm(request: 2, deadline: budget)
        #expect(latch.consume() == nil)
        return .failure("mock_done", "Synthetic camera reached its deadline")
    }
    try server.start()
    defer { server.stop() }
    await server.leases.authorize()

    let owner = try TestClient(socketURL: url, session: "owner")
    let lease = try #require(owner.checkout().leaseToken)
    #expect(try owner.send("capture", ["lease_token": lease.uuidString, "camera": "board"]).code == "operation_overdue")
    #expect(await !server.leases.operatorStatus().operationActive)
}

@Test(.timeLimit(.minutes(1)))
func stalledInterlockLookupLeavesStatusAndRevokeResponsive() async throws {
    let dir = URL(fileURLWithPath: "/tmp/applepie-\(UUID().uuidString.prefix(8))", isDirectory: true)
    defer { try? FileManager.default.removeItem(at: dir) }
    let url = dir.appendingPathComponent("lab.sock")
    let time = TestTime()
    let (started, entered) = AsyncStream<Void>.makeStream()
    let resumeLookup = DispatchSemaphore(value: 0)
    defer { resumeLookup.signal() }
    let server = LocalCaptureSocket(socketURL: url, now: time.now, markerLookup: { marker in
        if time.now() == .seconds(1) {
            entered.yield()
            guard resumeLookup.wait(timeout: .now() + .seconds(10)) == .success else { return true }
        }
        return LocalLeaseCoordinator.markerExists(marker)
    }) { _, _ in .failure("unexpected", "Unexpected capture") }
    try server.start()
    defer { server.stop() }
    await server.leases.authorize()

    let a = try TestClient(socketURL: url, session: "a")
    let b = try TestClient(socketURL: url, session: "b")
    _ = try #require(a.checkout().leaseToken)
    time.set(1)
    let pending = Task.detached { try b.checkout() }
    var events = started.makeAsyncIterator()
    await events.next()

    #expect(await server.leases.operatorStatus().leaseAge == .seconds(1))
    time.set(2)
    let status = await server.leases.operatorStatus()
    #expect(status.owner?.threadID == "a" && status.leaseAge == .seconds(2))
    #expect(try a.send("status").leaseStatus?.operationUnresolved == false)
    await server.leases.revoke()
    let revoked = await server.leases.operatorStatus()
    #expect(!revoked.authorized && revoked.owner == nil && revoked.waiters.isEmpty)
    await server.leases.authorize()

    resumeLookup.signal()
    #expect(try await pending.value.code == "unauthorized")
    #expect(await server.leases.operatorStatus().owner == nil)
}

@Test func atomicMarkerCreationRejectsAnInterlockAppearingAfterCheckout() async throws {
    let dir = URL(fileURLWithPath: "/tmp/applepie-\(UUID().uuidString.prefix(8))", isDirectory: true)
    defer { try? FileManager.default.removeItem(at: dir) }
    let url = dir.appendingPathComponent("lab.sock")
    let server = LocalCaptureSocket(socketURL: url) { _, _ in
        Issue.record("Capture must not start with an unresolved interlock")
        return .failure("unexpected", "Unexpected capture")
    }
    try server.start()
    defer { server.stop() }
    await server.leases.authorize()
    let client = try TestClient(socketURL: url, session: "owner")
    let lease = try #require(client.checkout().leaseToken)

    let marker = dir.appendingPathComponent("operation-unresolved")
    try Data("existing interlock".utf8).write(to: marker)
    #expect(try client.send("capture", ["lease_token": lease.uuidString, "camera": "board"]).code == "operation_unresolved")
    #expect(await server.leases.operatorStatus().reconciliationRequired)
    #expect(try String(contentsOf: marker, encoding: .utf8) == "existing interlock")
}

@Test(.timeLimit(.minutes(1)), arguments: [false, true])
func checkoutPreservesArrivalOrderAcrossBlockedInterlockLookup(existingHolder: Bool) async throws {
    let dir = URL(fileURLWithPath: "/tmp/applepie-\(UUID().uuidString.prefix(8))", isDirectory: true)
    defer { try? FileManager.default.removeItem(at: dir) }
    let url = dir.appendingPathComponent("lab.sock")
    let time = TestTime()
    let (lookups, lookupStarted) = AsyncStream<Void>.makeStream()
    let (arrivals, secondArrived) = AsyncStream<Void>.makeStream()
    let resumeLookup = DispatchSemaphore(value: 0)
    defer { resumeLookup.signal() }
    let server = LocalCaptureSocket(socketURL: url, now: {
        let instant = time.now()
        // Only the second checkout enters the coordinator at this clock value.
        if instant == .seconds(11) { secondArrived.yield() }
        return instant
    }, markerLookup: { marker in
        if time.now() == .seconds(10) {
            lookupStarted.yield()
            guard resumeLookup.wait(timeout: .now() + .seconds(10)) == .success else { return true }
        }
        return LocalLeaseCoordinator.markerExists(marker)
    }) { _, _ in .failure("unexpected", "Unexpected capture") }
    try server.start()
    defer { server.stop() }
    await server.leases.checkStartupInterlock()
    await server.leases.authorize()

    if existingHolder {
        let holder = try TestClient(socketURL: url, session: "holder")
        #expect(try holder.checkout().leaseToken != nil)
    }
    let first = try TestClient(socketURL: url, session: "first")
    let second = try TestClient(socketURL: url, session: "second")
    time.set(10)
    let firstPending = Task.detached { try first.checkout() }
    var lookupEvents = lookups.makeAsyncIterator()
    await lookupEvents.next()
    time.set(11)
    let secondPending = Task.detached { try second.checkout() }
    var arrivalEvents = arrivals.makeAsyncIterator()
    await arrivalEvents.next()
    time.set(12)
    resumeLookup.signal()

    let firstReply = try await firstPending.value
    let secondReply = try await secondPending.value
    let status = await server.leases.operatorStatus()
    #expect(secondReply.ticket != nil && secondReply.leaseToken == nil)
    if existingHolder {
        #expect(firstReply.ticket != nil && firstReply.leaseToken == nil)
        #expect(status.owner?.threadID == "holder")
        #expect(status.waiters.map(\.threadID) == ["first", "second"])
    } else {
        #expect(firstReply.leaseToken != nil && firstReply.ticket == nil)
        #expect(status.owner?.threadID == "first")
        #expect(status.waiters.map(\.threadID) == ["second"])
    }
}

@Test(.timeLimit(.minutes(1)))
func liveFIFOTicketDefersIdleExpiryUntilAnHourAfterAbandonment() async throws {
    let dir = URL(fileURLWithPath: "/tmp/applepie-\(UUID().uuidString.prefix(8))", isDirectory: true)
    defer { try? FileManager.default.removeItem(at: dir) }
    let url = dir.appendingPathComponent("lab.sock")
    let time = TestTime()
    let server = LocalCaptureSocket(socketURL: url, now: time.now) { _, _ in
        .failure("unexpected_capture", "This test exercises lease traffic only")
    }
    try server.start()
    defer { server.stop() }
    await server.leases.checkStartupInterlock()
    await server.leases.authorize()

    let owner = try TestClient(socketURL: url, session: "owner")
    let waiter = try TestClient(socketURL: url, session: "waiter")
    let lease = try #require(owner.checkout().leaseToken)
    let ticket = try #require(waiter.checkout().ticket)
    #expect(try owner.send("check_in", ["lease_token": lease.uuidString]).ok)

    for second in stride(from: 25, through: 3625, by: 25) {
        time.set(second)
        #expect(try waiter.send("refresh", ["ticket": ticket.uuidString]).ticket == ticket)
    }
    let live = await server.leases.operatorStatus()
    #expect(live.authorized && live.owner == nil && live.idleRemaining == nil)
    #expect(live.waiters.map(\.threadID) == ["waiter"])

    time.set(3655)
    let abandoned = await server.leases.operatorStatus()
    #expect(abandoned.authorized && abandoned.waiters.isEmpty)
    #expect(abandoned.idleRemaining == .seconds(3600))
    time.set(7254)
    #expect(await server.leases.operatorStatus().authorized)
    time.set(7255)
    #expect(await !server.leases.operatorStatus().authorized)
    let fresh = try TestClient(socketURL: url, session: "owner")
    #expect(try fresh.checkout().code == "unauthorized")
    await server.leases.authorize()
    #expect(try fresh.checkout().leaseToken != nil)
}

@Test func checkoutHistoryCapturesBriefLeasesWithoutDuplicateRetries() async throws {
    let dir = URL(fileURLWithPath: "/tmp/applepie-\(UUID().uuidString.prefix(8))")
    defer { try? FileManager.default.removeItem(at: dir) }
    let server = LocalCaptureSocket(socketURL: dir.appendingPathComponent("lab.sock")) { _, _ in
        .failure("unused", "No physical capture")
    }
    try server.start()
    defer { server.stop() }
    await server.leases.authorize()
    let first = try TestClient(socketURL: server.socketURL, session: "thread-first")
    let second = try TestClient(socketURL: server.socketURL, session: "thread-second")
    let lease = try #require(first.checkout().leaseToken)
    #expect(try first.checkout().leaseToken == lease)
    let ticket = try #require(second.checkout().ticket)
    #expect(try first.send("check_in", ["lease_token": lease.uuidString]).ok)
    #expect(try second.checkout(ticket: ticket).leaseToken != nil)
    await server.leases.revoke()
    let history = await server.leases.operatorStatus().history
    #expect(history.map(\.event) == [.released, .checkedOut, .released, .checkedOut])
    #expect(history.map(\.thread.threadID) == ["thread-second", "thread-second", "thread-first", "thread-first"])
    let store = LeaseHistoryStore(fileURL: dir.appendingPathComponent("history.json"))
    try store.save(history)
    #expect(try store.load() == history)
    let json = try String(contentsOf: store.fileURL, encoding: .utf8)
    #expect(!json.contains(lease.uuidString))
    #expect(!json.contains(ticket.uuidString))
    let attributes = try FileManager.default.attributesOfItem(atPath: store.fileURL.path)
    #expect((attributes[.posixPermissions] as? NSNumber)?.intValue == 0o600)
}

@Test func leaseHistoryRetentionAndCorruptionAreExplicit() throws {
    let dir = FileManager.default.temporaryDirectory.appendingPathComponent(UUID().uuidString)
    defer { try? FileManager.default.removeItem(at: dir) }
    let store = LeaseHistoryStore(fileURL: dir.appendingPathComponent("history.json"))
    #expect(try store.load().isEmpty)
    let entries = (0..<510).map { index in
        LeaseHistoryEntry(event: .checkedOut, thread: LeaseDisplay(threadID: "thread-\(index)", displayName: "Work \(index)"))
    }
    try store.save(entries)
    #expect(try store.load() == Array(entries.prefix(500)))
    try Data("corrupt".utf8).write(to: store.fileURL)
    #expect(throws: DecodingError.self) { try store.load() }
    #expect(try String(contentsOf: store.fileURL, encoding: .utf8) == "corrupt")
}

@Test func abandonedOperationAutomaticallyReleasesCheckout() async throws {
    let dir = URL(fileURLWithPath: "/tmp/applepie-\(UUID().uuidString.prefix(8))", isDirectory: true)
    defer { try? FileManager.default.removeItem(at: dir) }
    let url = dir.appendingPathComponent("lab.sock")
    let time = TestTime()
    let server = LocalCaptureSocket(socketURL: url, now: time.now) { _, _ in .failure("unexpected", "Unexpected capture") }
    try server.start()
    defer { server.stop() }
    await server.leases.authorize()
    let a = try TestClient(socketURL: url, session: "a")
    let b = try TestClient(socketURL: url, session: "b")
    let lease = try #require(a.checkout().leaseToken)
    let token = try #require(a.send("begin_operation", ["lease_token": lease.uuidString, "sequence": 1, "budget_seconds": 1, "pid": getpid()]).operationToken)
    time.set(1200)
    let ticket = try #require(b.checkout().ticket)
    #expect(try b.send("status").leaseStatus?.operationUnresolved == true)
    time.set(1201)
    let next = try #require(b.checkout(ticket: ticket).leaseToken)
    #expect(next != lease)
    #expect(try a.send("finish_operation", ["lease_token": lease.uuidString, "operation_token": token.uuidString]).code == "stale_lease")
    #expect(try b.send("status").leaseStatus?.operationUnresolved == false)
}

@Test func exitedExecutorReleasesCheckoutWithoutWaiting() async throws {
    let dir = URL(fileURLWithPath: "/tmp/applepie-\(UUID().uuidString.prefix(8))", isDirectory: true)
    defer { try? FileManager.default.removeItem(at: dir) }
    let url = dir.appendingPathComponent("lab.sock")
    let server = LocalCaptureSocket(socketURL: url) { _, _ in .failure("unexpected", "Unexpected capture") }
    try server.start()
    defer { server.stop() }
    await server.leases.authorize()
    let a = try TestClient(socketURL: url, session: "a")
    let b = try TestClient(socketURL: url, session: "b")
    let child = Process()
    child.executableURL = URL(fileURLWithPath: "/bin/sleep")
    child.arguments = ["60"]
    try child.run()
    defer { if child.isRunning { child.terminate(); child.waitUntilExit() } }
    let lease = try #require(a.checkout().leaseToken)
    let token = try #require(a.send("begin_operation", ["lease_token": lease.uuidString, "sequence": 1, "budget_seconds": 180, "pid": child.processIdentifier]).operationToken)
    let ticket = try #require(b.checkout().ticket)
    child.terminate()
    child.waitUntilExit()
    #expect(try b.checkout(ticket: ticket).leaseToken != nil)
    #expect(try a.send("finish_operation", ["lease_token": lease.uuidString, "operation_token": token.uuidString]).code == "stale_lease")
}
