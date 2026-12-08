import Foundation

public struct LeaseDisplay: Codable, Equatable, Sendable {
    public let threadID: String
    public let displayName: String

    private enum CodingKeys: String, CodingKey {
        case threadID = "threadId"
        case displayName
    }
}

public struct LeaseStatus: Codable, Equatable, Sendable {
    public let authorized: Bool
    public let checkoutEpoch: UUID
    public let owner: LeaseDisplay?
    public let waitingCount: Int
    public let operationUnresolved: Bool
    public let operationOverdue: Bool?
    public var recovery: RecoveryStatus? = nil
}

struct LeaseRequest: Sendable {
    static let version = 3

    enum Command: String, Sendable {
        case checkout, status, refresh, cancel, capture
        case checkIn = "check_in"
        case beginOperation = "begin_operation"
        case finishOperation = "finish_operation"
        case failOperation = "fail_operation"
        case recoveryRequest = "recovery_request"
        case recoveryBegin = "recovery_begin"
        case recoveryReport = "recovery_report"
    }

    let command: Command
    let session: String
    var display: LeaseDisplay?
    var checkoutID: UUID?
    var checkoutEpoch: UUID?
    var ticket: UUID?
    var lease: UUID?
    var operation: UUID?
    var sequence: Int?
    var budget: Int?
    var camera: CameraRole?
    var scope: String?
    var plan: String?
    var recoveryToken: UUID?
    var result: String?
    var evidence: String?

    static func decode(_ bytes: Data) throws -> Self {
        guard let object = try? JSONSerialization.jsonObject(with: bytes) as? [String: Any] else {
            throw ProtocolError.invalidJSON
        }
        // JSONDecoder keeps booleans distinct from integers.
        struct Numbers: Decodable {
            let version: Int
        }
        guard let version = try? JSONDecoder().decode(Numbers.self, from: bytes).version else {
            throw ProtocolError.invalidFields
        }
        if version == 1 || version == CaptureProtocol.version {
            if object["command"] as? String == "capture" || object["command"] == nil {
                throw ProtocolError.leaseRequired
            }
            throw ProtocolError.unsupportedCommand
        }
        guard version == Self.version else { throw ProtocolError.unsupportedVersion }
        guard let name = object["command"] as? String else { throw ProtocolError.invalidFields }
        guard let command = Command(rawValue: name) else { throw ProtocolError.unsupportedCommand }
        guard let session = object["session"] as? String, PGCSessionID.isValid(session) else {
            throw ProtocolError.invalidFields
        }
        var request = Self(command: command, session: session)
        var fields: Set<String> = ["version", "command", "session"]
        func credential(_ key: String) throws -> UUID {
            fields.insert(key)
            guard let value = object[key] as? String, let token = UUID(uuidString: value) else {
                throw ProtocolError.invalidFields
            }
            return token
        }
        switch command {
        case .checkout:
            fields.formUnion(["thread_id", "display_name"])
            guard let thread = object["thread_id"] as? String, PGCSessionID.isValid(thread),
                  let name = object["display_name"] as? String, name.utf8.count <= 128,
                  !name.trimmingCharacters(in: .whitespaces).isEmpty,
                  !name.unicodeScalars.contains(where: CharacterSet.controlCharacters.contains) else {
                throw ProtocolError.invalidMetadata
            }
            request.display = LeaseDisplay(threadID: thread, displayName: name)
            request.checkoutID = try credential("checkout_id")
            request.checkoutEpoch = try credential("checkout_epoch")
            if object["ticket"] != nil { request.ticket = try credential("ticket") }
        case .refresh, .cancel:
            request.ticket = try credential("ticket")
        case .checkIn, .beginOperation, .finishOperation, .failOperation, .capture:
            request.lease = try credential("lease_token")
        case .status, .recoveryRequest:
            break
        case .recoveryBegin, .recoveryReport:
            request.recoveryToken = try credential("recovery_token")
        }
        func boundedString(_ key: String, limit: Int) throws -> String {
            fields.insert(key)
            guard let value = object[key] as? String, !value.isEmpty, value.utf8.count <= limit,
                  !value.unicodeScalars.contains(where: CharacterSet.controlCharacters.contains) else {
                throw ProtocolError.invalidFields
            }
            return value
        }
        switch command {
        case .recoveryRequest:
            request.plan = try boundedString("plan", limit: 128)
        case .recoveryReport:
            request.result = try boundedString("result", limit: 16)
            request.evidence = try boundedString("evidence", limit: 512)
            guard ["verified", "failed"].contains(request.result) else { throw ProtocolError.invalidFields }
        case .beginOperation:
            struct Admission: Decodable {
                let sequence: Int
                let budgetSeconds: Int
            }
            fields.formUnion(["sequence", "budget_seconds"])
            let decoder = JSONDecoder()
            decoder.keyDecodingStrategy = .convertFromSnakeCase
            guard let admission = try? decoder.decode(Admission.self, from: bytes),
                  admission.sequence > 0, (1...3600).contains(admission.budgetSeconds) else {
                throw ProtocolError.invalidFields
            }
            request.sequence = admission.sequence
            request.budget = admission.budgetSeconds
            if object["scope"] != nil { request.scope = try boundedString("scope", limit: 2600) }
        case .finishOperation, .failOperation:
            request.operation = try credential("operation_token")
            if command == .failOperation { request.evidence = try boundedString("evidence", limit: 512) }
        case .capture:
            fields.insert("camera")
            guard let role = object["camera"] as? String, let camera = CameraRole(rawValue: role) else {
                throw ProtocolError.invalidFields
            }
            request.camera = camera
        default:
            break
        }
        guard Set(object.keys).isSubset(of: fields) else { throw ProtocolError.invalidFields }
        return request
    }
}
