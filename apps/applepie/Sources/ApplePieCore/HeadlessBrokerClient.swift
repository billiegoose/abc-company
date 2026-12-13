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

/// Transport only. All lease and operation state belongs to the headless service.
public struct HeadlessBrokerClient: Sendable {
    private struct Client: Decodable, Sendable {
        struct T3: Decodable, Sendable {
            let threadId: String
            let displayName: String
            let provider: String?
            let environmentId: String?
        }
        let clientId: String
        let displayName: String
        let t3: T3?
        var display: LeaseDisplay {
            LeaseDisplay(threadID: t3?.threadId ?? clientId, displayName: t3?.displayName ?? displayName,
                         provider: t3?.provider, environmentID: t3?.environmentId)
        }
    }
    private struct Event: Decodable, Sendable {
        let eventId: UUID
        let event: String
        let timestamp: String
        let client: Client?
        var entry: LeaseHistoryEntry? {
            guard let client, let kind = ["checked_out": LeaseHistoryEntry.Event.checkedOut,
                                          "released": .released][event] else { return nil }
            let formatter = ISO8601DateFormatter()
            formatter.formatOptions = [.withInternetDateTime, .withFractionalSeconds]
            let date = formatter.date(from: timestamp) ?? ISO8601DateFormatter().date(from: timestamp)
            guard let date else { return nil }
            return LeaseHistoryEntry(id: eventId, date: date, event: kind, thread: client.display)
        }
    }
    private struct Reply: Decodable, Sendable {
        let version: Int
        let ok: Bool
        let code: String?
        let authorized: Bool?
        let owner: Client?
        let waiting: [Client]?
        let leaseAge: Double?
        let idleRemaining: Double?
        let operationUnresolved: Bool?
        let draining: Bool?
        let recoveryRequired: Bool?
        let operationToken: UUID?
        let client: Client?
        let events: [Event]?
    }
    private struct Unavailable: Error {}
    private struct Denial: Error { let code: String }
    public let directory: URL
    private let worker = SerialWorker(label: "com.ananabanana.APPLEPIE.headless-broker")

    public init(directory: URL = FileManager.default.homeDirectoryForCurrentUser
        .appendingPathComponent(".local/state/anana-lab-broker")) {
        self.directory = directory
    }

    private func privateFile(_ path: URL, kind: mode_t, mode: mode_t) throws {
        var info = stat()
        guard lstat(path.path, &info) == 0, info.st_uid == getuid(),
              info.st_mode & mode_t(S_IFMT) == kind, info.st_mode & 0o7777 == mode else { throw Unavailable() }
    }

    private func adminToken() throws -> String {
        let path = directory.appendingPathComponent("admin.key")
        let fd = Darwin.open(path.path, O_RDONLY | O_NOFOLLOW | O_NONBLOCK | O_CLOEXEC)
        guard fd >= 0 else { throw Unavailable() }
        defer { Darwin.close(fd) }
        var info = stat()
        guard fstat(fd, &info) == 0, info.st_uid == getuid(), info.st_nlink == 1,
              info.st_mode & mode_t(S_IFMT) == mode_t(S_IFREG), info.st_mode & 0o7777 == 0o600 else { throw Unavailable() }
        var bytes = [UInt8](repeating: 0, count: 65)
        let count = Darwin.read(fd, &bytes, bytes.count)
        guard count == 64, bytes.prefix(64).allSatisfy({ (48...57).contains($0) || (97...102).contains($0) }) else { throw Unavailable() }
        return String(decoding: bytes.prefix(64), as: UTF8.self)
    }

    private func call(_ command: String, fields: [String: String] = [:], admin: Bool = false) async throws -> Reply {
        try await worker.run {
            try privateFile(directory, kind: mode_t(S_IFDIR), mode: 0o700)
            let path = directory.appendingPathComponent("broker.sock")
            try privateFile(path, kind: mode_t(S_IFSOCK), mode: 0o600)
            var payload = fields.merging(["command": command]) { _, new in new } as [String: Any]
            payload["version"] = 1
            if admin { payload["admin_token"] = try adminToken() }
            let request = try JSONSerialization.data(withJSONObject: payload) + Data([10])
            let bytes = try LocalCaptureClient.exchange(request, socketURL: path, timeout: 2, maximumBytes: 262144)
            let decoder = JSONDecoder()
            decoder.keyDecodingStrategy = .convertFromSnakeCase
            let reply = try decoder.decode(Reply.self, from: bytes)
            guard reply.version == 1 else { throw Unavailable() }
            guard reply.ok else { throw Denial(code: reply.code ?? "request_rejected") }
            return reply
        }
    }

    public func setAuthorization(_ authorized: Bool) async throws {
        _ = try await call(authorized ? "authorize" : "revoke", admin: true)
    }

    public func operatorStatus() async throws -> OperatorLeaseStatus {
        let status = try await call("status")
        let history = try await call("history")
        guard let authorized = status.authorized, let waiting = status.waiting,
              let active = status.operationUnresolved, let draining = status.draining,
              let recovery = status.recoveryRequired, let events = history.events else { throw Unavailable() }
        return OperatorLeaseStatus(history: events.compactMap(\.entry), authorized: authorized,
            owner: status.owner?.display, leaseAge: status.leaseAge.map { .seconds($0) },
            waiters: waiting.map(\.display), idleRemaining: status.idleRemaining.map { .seconds($0) },
            operationActive: active, draining: draining, reconciliationRequired: recovery)
    }

    func handle(_ request: LeaseRequest, capture: LocalCaptureSocket.Handler) async -> CaptureResponse {
        func failure(_ code: String) -> CaptureResponse {
            .failure(code, "Headless broker camera adapter: \(code)", camera: request.camera).withVersion(LeaseRequest.version)
        }
        guard request.command == .capture, let camera = request.camera, let lease = request.lease else {
            return failure("unsupported_command") // FPGA clients use broker.sock directly.
        }
        let budget = CaptureDeadline(timeout: .seconds(20)) // starts before admission
        let identity = ["client_id": request.session, "lease_token": lease.uuidString.lowercased()]
        let admitted: Reply
        do { admitted = try await call("begin_capture", fields: identity) }
        catch let denial as Denial { return failure(denial.code) }
        catch is Unavailable { return failure("broker_unavailable") }
        catch { return failure("operation_unresolved") } // lost admission may have committed
        guard let operation = admitted.operationToken, let client = admitted.client else { return failure("operation_unresolved") }
        var captureRequest = CaptureRequest(version: LeaseRequest.version, camera: camera, session: request.session)
        captureRequest.thread = client.display
        let result: CaptureResponse
        do {
            if budget.remaining > .zero {
                result = try await capture(captureRequest, budget)
            } else {
                result = failure("operation_overdue") // no camera work started
            }
        } catch { return failure("operation_unresolved") } // executor could not confirm drain
        let overdue = budget.remaining <= .zero
        do {
            _ = try await call("finish_operation", fields: identity.merging(["operation_token": operation.uuidString.lowercased()]) { _, new in new })
        } catch { return failure("operation_unresolved") }
        return overdue || budget.remaining <= .zero ? failure("operation_overdue") : result.withVersion(LeaseRequest.version)
    }
}
