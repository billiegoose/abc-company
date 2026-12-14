import Foundation

// Only public display metadata is decoded. No lease, operation or queue tokens.
struct BrokerHistoryClient: Decodable, Sendable {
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
                     provider: t3?.provider, environmentID: t3?.environmentId, isT3: t3 == nil ? false : true)
    }
}

public struct BrokerHistoryEvent: Decodable, Identifiable, Equatable, Sendable {
    public let id: UUID
    public let date: Date
    public let event: String
    public let actor: LeaseDisplay?
    public let kind: String?
    public let destination: String?
    public let filename: String?
    public let sourceBasename: String?
    public let outcome: String?
    public let evidence: String?
    public let reason: String?
    public let operationID: UUID?
    public let activityID: UUID?

    private enum CodingKeys: String, CodingKey {
        case eventId, timestamp, event, client, kind, destination, filename, sourceBasename, outcome, evidence, reason
        case operationId, activityId
    }

    public init(from decoder: Decoder) throws {
        let c = try decoder.container(keyedBy: CodingKeys.self)
        id = try c.decode(UUID.self, forKey: .eventId)
        let stamp = try c.decode(String.self, forKey: .timestamp)
        if let parsed = try? Date.ISO8601FormatStyle(includingFractionalSeconds: true).parse(stamp) {
            date = parsed
        } else {
            date = try Date.ISO8601FormatStyle().parse(stamp)
        }
        event = try c.decode(String.self, forKey: .event)
        actor = try c.decodeIfPresent(BrokerHistoryClient.self, forKey: .client)?.display
        kind = try c.decodeIfPresent(String.self, forKey: .kind)
        destination = try c.decodeIfPresent(String.self, forKey: .destination)
        filename = try c.decodeIfPresent(String.self, forKey: .filename)
        sourceBasename = try c.decodeIfPresent(String.self, forKey: .sourceBasename)
        outcome = try c.decodeIfPresent(String.self, forKey: .outcome)
        evidence = try c.decodeIfPresent(String.self, forKey: .evidence)
        reason = try c.decodeIfPresent(String.self, forKey: .reason)
        operationID = try c.decodeIfPresent(UUID.self, forKey: .operationId)
        activityID = try c.decodeIfPresent(UUID.self, forKey: .activityId)
        if event == "board_activity", (actor == nil || kind == nil || destination == nil || filename == nil || outcome == nil || evidence == nil) {
            throw DecodingError.dataCorruptedError(forKey: .event, in: c, debugDescription: "Incomplete board activity")
        }
        if ["checked_out", "released"].contains(event), actor == nil {
            throw DecodingError.dataCorruptedError(forKey: .client, in: c, debugDescription: "Missing lease actor")
        }
    }

    public var isVisible: Bool { ["checked_out", "released", "board_activity"].contains(event) }

    public var title: String {
        switch event {
        case "checked_out": return "Checked out"
        case "released": return "Released"
        default:
            switch kind {
            case "configuration_sram": return "SRAM configuration"
            case "configuration_flash": return "Flash configuration"
            case "raw_flash": return "Raw flash write"
            case "file_upload": return "Flash file upload"
            case "filesystem_format": return "Flash index format"
            case "runtime_activation": return "Runtime activation"
            default: return "Board activity"
            }
        }
    }

    public var outcomeLabel: String? {
        switch outcome {
        case "attempted": return "Attempt started · not verified"
        case "successful":
            switch (kind, destination, evidence) {
            case ("configuration_sram", "SRAM", "fpga_done"),
                 ("configuration_flash", "Flash", "programmer_readback"),
                 ("raw_flash", "Flash", "programmer_readback"),
                 ("raw_flash", "Flash", "independent_readback"),
                 ("file_upload", "Flash", "content_commit"),
                 ("filesystem_format", "Flash", "index_readback"):
                return "Write verified"
            case ("file_upload", "Flash", "index_commit"): return "Verified · index only"
            case ("runtime_activation", "SRAM", "generation_ack"),
                 ("runtime_activation", "SRAM", "boot_ready"): return "Activation verified"
            default: return "Unrecognized evidence · not verified"
            }
        case "no_op": return kind == "file_upload" && evidence == "already_current" ? "No change · already current" : "Unrecognized outcome · not verified"
        case "failed": return "Failed · contents not assured"
        case "uncertain":
            return ["interrupted", "broker_restart", "operation_expired"].contains(evidence)
                ? "Interrupted · contents not assured" : "Unresolved · contents not assured"
        case .some: return "Unrecognized outcome · not verified"
        case nil: return nil
        }
    }
}

/// Read-only projection over journal order (oldest first), never wall-clock proximity.
/// A bounded broker operation may contain several independently reported activities.
public struct BrokerHistoryOperation: Identifiable, Equatable, Sendable {
    public let first: BrokerHistoryEvent
    public private(set) var latest: BrokerHistoryEvent
    public private(set) var eventIDs: [UUID]
    public var id: UUID { first.id }
    public var date: Date { first.date }
    public var endDate: Date? {
        first.outcome == "attempted" && latest.outcome != "attempted" ? latest.date : nil
    }

    /// Two seconds is inclusive. Negative durations after clock changes show only the start.
    public static let durationThreshold: TimeInterval = 2
    public func timeLabel(now: Date = Date(), calendar: Calendar = .current,
                          locale: Locale = .current) -> String {
        let formatter = DateFormatter()
        formatter.calendar = calendar
        formatter.timeZone = calendar.timeZone
        formatter.locale = locale
        func label(_ date: Date) -> String {
            formatter.dateStyle = calendar.isDate(date, inSameDayAs: now) ? .none : .medium
            formatter.timeStyle = .medium
            return formatter.string(from: date)
        }
        let start = label(date)
        guard let endDate, endDate.timeIntervalSince(date) >= Self.durationThreshold else { return start }
        return "\(start) – \(label(endDate))"
    }

    public static func project(_ events: [BrokerHistoryEvent]) -> [Self] {
        struct Key: Hashable { let operation: UUID; let activity: UUID }
        var positions: [Key: Int] = [:]
        var seen = Set<UUID>()
        var rows: [Self] = []
        for event in events where event.isVisible && seen.insert(event.id).inserted {
            let key: Key? = if event.event == "board_activity",
                              let operation = event.operationID, let activity = event.activityID {
                Key(operation: operation, activity: activity)
            } else { nil }
            if let key, let index = positions[key] {
                rows[index].latest = event
                rows[index].eventIDs.append(event.id)
            } else {
                if let key { positions[key] = rows.count }
                rows.append(Self(first: event, latest: event, eventIDs: [event.id]))
            }
        }
        return rows
    }
}

public struct BrokerHistoryPage: Sendable {
    public let events: [BrokerHistoryEvent]
    public let nextCursor: Int64
    public let hasMore: Bool
}

/// One merged read-only timeline. Broker IDs replace cached copies of the same
/// lease event; old GUI-only events and photo IDs retain their original identity.
public enum HistoryTimelineEntry: Identifiable, Equatable, Sendable {
    case broker(BrokerHistoryEvent)
    case operation(BrokerHistoryOperation)
    case lease(LeaseHistoryEntry)
    case photo(CaptureHistoryEntry)

    public var id: UUID {
        switch self { case .broker(let e): e.id; case .operation(let e): e.id; case .lease(let e): e.id; case .photo(let e): e.id }
    }
    public var date: Date {
        switch self { case .broker(let e): e.date; case .operation(let e): e.date; case .lease(let e): e.date; case .photo(let e): e.capturedAt }
    }

    public static func merge(broker: [BrokerHistoryEvent], leases: [LeaseHistoryEntry], photos: [CaptureHistoryEntry]) -> [Self] {
        // Input broker rows are oldest first; reversing preserves journal order
        // for identical timestamps. Stable sort also handles wall-clock changes.
        var seen = Set<UUID>()
        let projected = BrokerHistoryOperation.project(broker).reversed().map {
            $0.first.event == "board_activity" ? Self.operation($0) : Self.broker($0.latest)
        }
        let all = projected + leases.map(Self.lease) + photos.map(Self.photo)
        return all.filter { seen.insert($0.id).inserted }.sorted { $0.date > $1.date }
    }
}
