import Foundation

/// Display metadata only: never persist lease, operation or queue credentials.
public struct LeaseHistoryEntry: Codable, Identifiable, Equatable, Sendable {
    public enum Event: String, Codable, Sendable { case checkedOut, released }
    public let id: UUID
    public let date: Date
    public let event: Event
    public let thread: LeaseDisplay

    init(id: UUID = UUID(), date: Date = Date(), event: Event, thread: LeaseDisplay) {
        self.id = id
        self.date = date
        self.event = event
        self.thread = thread
    }
}

/// The latest 500 transitions survive restart; captures retain their separate history.
public struct LeaseHistoryStore: Sendable {
    public let fileURL: URL
    public init(fileURL: URL) { self.fileURL = fileURL }

    public static func defaultStore() throws -> Self {
        let parent = try ConfigurationStore.defaultStore().fileURL.deletingLastPathComponent()
        return Self(fileURL: parent.appendingPathComponent("lease-history.json"))
    }

    public func load() throws -> [LeaseHistoryEntry] {
        guard FileManager.default.fileExists(atPath: fileURL.path) else { return [] }
        return try JSONDecoder().decode([LeaseHistoryEntry].self, from: Data(contentsOf: fileURL))
    }

    public func save(_ entries: [LeaseHistoryEntry]) throws {
        let parent = fileURL.deletingLastPathComponent()
        try FileManager.default.createDirectory(at: parent, withIntermediateDirectories: true,
                                               attributes: [.posixPermissions: 0o700])
        try JSONEncoder().encode(Array(entries.prefix(500))).write(to: fileURL, options: [.atomic, .completeFileProtection])
        try FileManager.default.setAttributes([.posixPermissions: 0o600], ofItemAtPath: fileURL.path)
    }
}
