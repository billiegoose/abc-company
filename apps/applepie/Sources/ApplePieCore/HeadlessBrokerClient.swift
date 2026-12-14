import Darwin
import Foundation

public struct OperatorLeaseStatus: Sendable {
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
    private struct Reply: Decodable, Sendable {
        let version: Int
        let ok: Bool
        let code: String?
        let authorized: Bool?
        let owner: BrokerHistoryClient?
        let waiting: [BrokerHistoryClient]?
        let leaseAge: Double?
        let idleRemaining: Double?
        let operationUnresolved: Bool?
        let draining: Bool?
        let recoveryRequired: Bool?
        let operationToken: UUID?
        let client: BrokerHistoryClient?
        let events: [BrokerHistoryEvent]?
        let nextCursor: Int64?
        let hasMore: Bool?
        let applications: [RegisteredApplication]?
    }
    private struct Unavailable: Error {}
    private struct Denial: Error { let code: String }
    public let directory: URL
    private let applicationWorker = SerialWorker(label: "com.ananabanana.APPLEPIE.application-admin")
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

    private func exchange(_ command: String, fields: [String: String] = [:], after: Int64? = nil, admin: Bool = false) throws -> Reply {
        try privateFile(directory, kind: mode_t(S_IFDIR), mode: 0o700)
        let path = directory.appendingPathComponent("broker.sock")
        try privateFile(path, kind: mode_t(S_IFSOCK), mode: 0o600)
        var payload = fields.merging(["command": command]) { _, new in new } as [String: Any]
        payload["version"] = 1
        if let after { payload["after"] = after }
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

    private func call(_ command: String, fields: [String: String] = [:], after: Int64? = nil, admin: Bool = false) async throws -> Reply {
        try await worker.run { try exchange(command, fields: fields, after: after, admin: admin) }
    }

    private func registeredApplications() throws -> [RegisteredApplication] {
        let reply = try exchange("list_apps", admin: true)
        guard let apps = reply.applications, apps.allSatisfy({ ApplicationID.isValid($0.name) }),
              Set(apps.map(\.name)).count == apps.count else { throw Unavailable() }
        return apps.sorted { $0.name < $1.name }
    }

    public func applications(in store: ApplicationCredentialStore = .defaultStore) async throws -> [ApplicationRegistration] {
        try await applicationWorker.run {
            do {
                return try registeredApplications().map {
                    ApplicationRegistration(name: $0.name, revoked: $0.revoked, credential: store.status($0.name))
                }
            } catch { throw ApplicationAdminError.brokerUnavailable }
        }
    }

    // Called only by the native operator UI after confirmation. Never routed through capture IPC.
    public func administerApplication(_ name: String, register: Bool,
                                      in store: ApplicationCredentialStore = .defaultStore) async throws {
        guard ApplicationID.isValid(name) else { throw ApplicationAdminError.invalidName }
        try await applicationWorker.run {
            try store.withLock {
                do {
                    if register {
                        var key: String
                        do { key = try store.read(name) }
                        catch ApplicationAdminError.missingCredential {
                            guard try !registeredApplications().contains(where: { $0.name == name && !$0.revoked }) else {
                                throw ApplicationAdminError.activeCredentialMissing
                            }
                            key = try store.create(name)
                        }
                        do { _ = try exchange("register_app", fields: ["app_name": name, "app_key": key], admin: true) }
                        catch let denial as Denial where denial.code == "app_key_revoked" {
                            // Recover a retired key left behind by interrupted revocation.
                            // Do not replace it if a different active registration exists.
                            guard try !registeredApplications().contains(where: { $0.name == name && !$0.revoked }) else {
                                throw ApplicationAdminError.duplicate
                            }
                            key = try store.create(name)
                            _ = try exchange("register_app", fields: ["app_name": name, "app_key": key], admin: true)
                        }
                    } else {
                        _ = try exchange("revoke_app", fields: ["app_name": name], admin: true)
                        // Never delete the local credential before broker revocation commits.
                        try store.remove(name)
                    }
                } catch let error as ApplicationAdminError { throw error }
                catch let denial as Denial {
                    switch denial.code {
                    case "app_already_registered": throw ApplicationAdminError.duplicate
                    case "app_unknown": throw ApplicationAdminError.unknown
                    case "unauthorized_admin": throw ApplicationAdminError.adminRejected
                    default: throw ApplicationAdminError.requestRejected
                    }
                } catch { throw ApplicationAdminError.outcomeUncertain }
            }
        }
    }

    public func setAuthorization(_ authorized: Bool) async throws {
        _ = try await call(authorized ? "authorize" : "revoke", admin: true)
    }

    public func operatorStatus() async throws -> OperatorLeaseStatus {
        let status = try await call("status")
        guard let authorized = status.authorized, let waiting = status.waiting,
              let active = status.operationUnresolved, let draining = status.draining,
              let recovery = status.recoveryRequired else { throw Unavailable() }
        return OperatorLeaseStatus(authorized: authorized,
            owner: status.owner?.display, leaseAge: status.leaseAge.map { .seconds($0) },
            waiters: waiting.map(\.display), idleRemaining: status.idleRemaining.map { .seconds($0) },
            operationActive: active, draining: draining, reconciliationRequired: recovery)
    }

    public func historyPage(after: Int64) async throws -> BrokerHistoryPage {
        let reply = try await call("history_page", after: after)
        guard let events = reply.events, let next = reply.nextCursor, let more = reply.hasMore,
              next >= after, events.count <= 50,
              events.isEmpty ? (next == after && !more) : next > after else { throw Unavailable() }
        return BrokerHistoryPage(events: events, nextCursor: next, hasMore: more)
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
