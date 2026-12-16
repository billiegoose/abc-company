import Darwin
import Foundation
import Testing
@testable import ApplePieCore

/// Every test owns a short, private namespace. Never start the production service.
private final class Fixture: @unchecked Sendable {
    let root = URL(fileURLWithPath: "/tmp/lab92-\(UUID().uuidString.prefix(8))")
    let process = Process()
    var state: URL { root.appendingPathComponent("state") }
    var endpoint: URL { root.appendingPathComponent("capture.sock") }
    var broker: HeadlessBrokerClient { HeadlessBrokerClient(directory: state) }

    init() throws {
        try FileManager.default.createDirectory(at: root, withIntermediateDirectories: true, attributes: [.posixPermissions: 0o700])
        try FileManager.default.createDirectory(at: root.appendingPathComponent("operation-unresolved"), withIntermediateDirectories: false, attributes: [.posixPermissions: 0o700])
        let repo = URL(fileURLWithPath: #filePath).deletingLastPathComponent().deletingLastPathComponent().deletingLastPathComponent().deletingLastPathComponent().deletingLastPathComponent()
        process.currentDirectoryURL = repo.appendingPathComponent("platform/lab_broker")
        process.executableURL = URL(fileURLWithPath: "/usr/bin/env")
        process.arguments = ["python3", "-m", "lab_broker", "--state-dir", state.path, "serve"]
        do {
            try process.run()
            for _ in 0..<200 {
                if (try? send("status")) != nil { return }
                if !process.isRunning { break }
                Thread.sleep(forTimeInterval: 0.025)
            }
            throw ProtocolError.invalidJSON
        } catch {
            close()
            throw error
        }
    }

    func close() {
        if process.isRunning { process.terminate(); process.waitUntilExit() }
        try? FileManager.default.removeItem(at: root)
    }

    func send(_ command: String, _ fields: [String: Any] = [:]) throws -> [String: Any] {
        var request: [String: Any] = ["version": 1, "command": command]
        request.merge(fields) { _, new in new }
        let bytes = try LocalCaptureClient.exchange(JSONSerialization.data(withJSONObject: request) + Data([10]), socketURL: state.appendingPathComponent("broker.sock"), timeout: 3, maximumBytes: 262144)
        return try #require(JSONSerialization.jsonObject(with: bytes) as? [String: Any])
    }

    func checkout(_ client: String) throws -> String {
        let epoch = try #require(send("status")["checkout_epoch"] as? String)
        return try #require(send("checkout", ["client_id": client, "display_name": "Mock \(client)", "checkout_epoch": epoch, "checkout_id": UUID().uuidString.lowercased(), "t3": ["thread_id": "thread-\(client)", "display_name": "Thread \(client)"]])["lease_token"] as? String)
    }

    func capture(_ client: String, _ token: String, extra: [String: Any] = [:]) throws -> CaptureResponse {
        var fields: [String: Any] = ["version": 3, "command": "capture", "session": client, "lease_token": token, "camera": "board"]
        fields.merge(extra) { _, new in new }
        return try LocalCaptureClient.sendRaw(JSONSerialization.data(withJSONObject: fields) + Data([10]), socketURL: endpoint)
    }
}

@Test func cameraEndpointUsesRealBrokerAndDoesNotOwnLease() async throws {
    let fixture = try Fixture()
    defer { fixture.close() }
    let broker = fixture.broker
    try await broker.setAuthorization(true)
    let lease = try fixture.checkout("a")
    let server = LocalCaptureSocket(socketURL: fixture.endpoint, broker: broker) { request, budget in
        #expect(request.thread == LeaseDisplay(threadID: "thread-a", displayName: "Thread a", isT3: true))
        #expect(budget.remaining > .zero && budget.remaining <= .seconds(20))
        return .failure("camera_not_allowed", "Synthetic camera allowlist denial", camera: request.camera)
    }
    try server.start()
    defer { server.stop() }
    let duplicate = LocalCaptureSocket(socketURL: fixture.endpoint, broker: broker) { _, _ in .failure("unexpected", "unused") }
    #expect(throws: LocalSocketError.self) { try duplicate.start() }
    #expect(try fixture.capture("b", lease).code == "stale_lease")
    #expect(try fixture.capture("a", lease, extra: ["thread_id": "forged"]).code == "invalid_request")
    #expect(try fixture.capture("a", lease, extra: ["path": "../../secret"]).code == "invalid_request")
    #expect(try fixture.capture("a", lease, extra: ["version": 2]).code == "lease_required")
    #expect(try fixture.capture("a", lease, extra: ["version": true]).code == "invalid_request")
    #expect(try fixture.capture("a", lease).code == "camera_not_allowed")
    let status = try await broker.operatorStatus()
    #expect(status.owner?.threadID == "thread-a")
    #expect(!status.operationActive)
    #expect(try await broker.historyPage(after: 0).events.filter(\.isVisible).map(\.event) == ["checked_out"])
    server.stop()
    #expect(throws: (any Error).self) { try fixture.capture("a", lease) }
    #expect(try await broker.operatorStatus().owner?.threadID == "thread-a")
    let restarted = LocalCaptureSocket(socketURL: fixture.endpoint, broker: broker) { _, _ in .failure("camera_disconnected", "Synthetic disconnect") }
    try restarted.start()
    defer { restarted.stop() }
    #expect(try fixture.capture("a", lease).code == "camera_disconnected")
    try await broker.setAuthorization(false)
    #expect(try await broker.operatorStatus().owner == nil)
    #expect(try await broker.historyPage(after: 0).events.filter(\.isVisible).map(\.event) == ["checked_out", "released"])
}

@Test func cameraDrainExcludesFPGAAndRevocation() async throws {
    let fixture = try Fixture()
    defer { fixture.close() }
    let broker = fixture.broker
    try await broker.setAuthorization(true)
    let lease = try fixture.checkout("a")
    let identity: [String: Any] = ["client_id": "a", "lease_token": lease]
    let fpga = try fixture.send("begin_operation", identity.merging(["sequence": 1, "budget_seconds": 30]) { _, new in new })
    let op = try #require(fpga["operation_token"] as? String)
    let (entered, signal) = AsyncStream<Void>.makeStream()
    let (release, done) = AsyncStream<Void>.makeStream()
    defer { done.finish() }
    let server = LocalCaptureSocket(socketURL: fixture.endpoint, broker: broker) { _, _ in
        signal.yield()
        for await _ in release { break }
        return .failure("mock_completed", "Mock capture drained")
    }
    try server.start()
    defer { server.stop() }
    #expect(try fixture.capture("a", lease).code == "operation_in_progress")
    #expect(try fixture.send("finish_operation", identity.merging(["operation_token": op]) { _, new in new })["ok"] as? Bool == true)
    let pending = Task.detached { try fixture.capture("a", lease) }
    var events = entered.makeAsyncIterator()
    await events.next()
    #expect(try fixture.send("begin_operation", identity.merging(["sequence": 2, "budget_seconds": 30]) { _, new in new })["code"] as? String == "operation_in_progress")
    let epoch = try #require(fixture.send("status")["checkout_epoch"] as? String)
    let queued = try fixture.send("checkout", ["client_id": "b", "display_name": "Generic B", "checkout_id": UUID().uuidString.lowercased(), "checkout_epoch": epoch])
    #expect(queued["ticket"] != nil)
    #expect(try await broker.operatorStatus().waiters.map(\.displayName) == ["Generic B"])
    try await broker.setAuthorization(false)
    let draining = try await broker.operatorStatus()
    #expect(!draining.authorized && draining.draining && draining.operationActive)
    done.finish()
    #expect(try await pending.value.code == "mock_completed")
    #expect(try await broker.operatorStatus().owner == nil)
    #expect(try await !broker.operatorStatus().operationActive)
}

@Test func unconfirmedCameraCleanupKeepsBrokerInterlock() async throws {
    struct CleanupUnconfirmed: Error {}
    let fixture = try Fixture()
    defer { fixture.close() }
    try await fixture.broker.setAuthorization(true)
    let lease = try fixture.checkout("a")
    let server = LocalCaptureSocket(socketURL: fixture.endpoint, broker: fixture.broker) { _, _ in throw CleanupUnconfirmed() }
    try server.start()
    defer { server.stop() }
    #expect(try fixture.capture("a", lease).code == "operation_unresolved")
    #expect(try await fixture.broker.operatorStatus().operationActive)
    server.stop()
    #expect(try await fixture.broker.operatorStatus().operationActive)
    #expect(try fixture.send("begin_operation", ["client_id": "a", "lease_token": lease, "sequence": 1, "budget_seconds": 30])["code"] as? String == "operation_in_progress")
}

@Test func endpointRefusesLegacyAuthorityAndUnfencedStartup() throws {
    let fixture = try Fixture()
    defer { fixture.close() }
    let server = LocalCaptureSocket(socketURL: fixture.endpoint, broker: fixture.broker) { _, _ in .failure("unused", "unused") }
    let fd = Darwin.open(fixture.root.appendingPathComponent("capture.lock").path, O_CREAT | O_RDWR, 0o600)
    defer { Darwin.close(fd) }
    #expect(flock(fd, LOCK_EX | LOCK_NB) == 0)
    #expect(throws: LocalSocketError.self) { try server.start() }
    #expect(flock(fd, LOCK_UN) == 0)
    try FileManager.default.removeItem(at: fixture.root.appendingPathComponent("operation-unresolved"))
    #expect(throws: LocalSocketError.self) { try server.start() }
    try Data("important".utf8).write(to: fixture.endpoint)
    #expect(throws: LocalSocketError.self) { try server.start() }
    #expect(try String(contentsOf: fixture.endpoint, encoding: .utf8) == "important")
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
