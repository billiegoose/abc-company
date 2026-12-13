import Foundation

public struct LeaseDisplay: Codable, Equatable, Sendable {
    public let threadID: String
    public let displayName: String
    public var provider: String? = nil
    public var environmentID: String? = nil

    // nil identifies records predating the generic broker client model.
    public var isT3: Bool? = nil

    public var canLinkToT3: Bool {
        isT3 ?? !["app:", "shell:", "shell-command:", "t3-codex:"].contains(where: { threadID.hasPrefix($0) })
    }

    private enum CodingKeys: String, CodingKey {
        case isT3
        case threadID = "threadId"
        case displayName, provider
        case environmentID = "environmentId"
    }
}

public struct LeaseStatus: Codable, Equatable, Sendable {
    public let authorized: Bool
    public let checkoutEpoch: UUID
    public let owner: LeaseDisplay?
    public let waitingCount: Int
    public let operationUnresolved: Bool
    public let operationOverdue: Bool?
}

struct LeaseRequest: Sendable {
    static let version = 3

    enum Command: String, Sendable {
        case checkout, status, refresh, cancel, capture
        case checkIn = "check_in"
        case beginOperation = "begin_operation"
        case finishOperation = "finish_operation"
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
    var pid: Int32?
    var camera: CameraRole?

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
        case .checkIn, .beginOperation, .finishOperation, .capture:
            request.lease = try credential("lease_token")
        case .status:
            break
        }
        switch command {
        case .beginOperation:
            struct Admission: Decodable {
                let sequence: Int
                let budgetSeconds: Int
                let pid: Int32?
            }
            fields.formUnion(["sequence", "budget_seconds", "pid"])
            let decoder = JSONDecoder()
            decoder.keyDecodingStrategy = .convertFromSnakeCase
            guard let admission = try? decoder.decode(Admission.self, from: bytes),
                  admission.sequence > 0, (1...3600).contains(admission.budgetSeconds),
                  admission.pid.map({ $0 > 1 }) ?? true else {
                throw ProtocolError.invalidFields
            }
            request.sequence = admission.sequence
            request.budget = admission.budgetSeconds
            request.pid = admission.pid
        case .finishOperation:
            request.operation = try credential("operation_token")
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
