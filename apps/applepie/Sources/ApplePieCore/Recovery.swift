import Darwin
import Foundation
import CryptoKit

/// Durable incident metadata is not a credential. Recovery approval and tokens
/// deliberately expire on broker restart; the incident and evidence do not.
public struct RecoveryIncident: Codable, Equatable, Sendable {
    public let id: UUID
    public let created: Date
    public let owner: LeaseDisplay?
    public let kind: String
    public let scope: String?
    public let reservation: String?
    public let session: String?
    public let budget: Int?
    public let sequence: Int?
    public var attempts: [RecoveryAttempt] = []
    public var failure: String?
    public var damagedRecord: DamagedRecord?

    init(owner: LeaseDisplay?, kind: String, scope: String?, reservation: String?, session: String? = nil, budget: Int? = nil, sequence: Int? = nil) {
        id = UUID(); created = Date(); self.owner = owner; self.kind = kind
        self.scope = scope; self.reservation = reservation
        self.session = session; self.budget = budget; self.sequence = sequence
    }
}

public struct DamagedRecord: Codable, Equatable, Sendable {
    public let identity: String
    public let originalMode: UInt16
    public let sha256: String
    public let preservedPath: String
}

public struct RecoveryAttempt: Codable, Equatable, Sendable {
    public let id: UUID
    public let session: String
    public let plan: String
    public let requested: Date
    public var drain: String?
    public var result: String?
    public var evidence: String?
    public var review: String?
}

public struct RecoveryStatus: Codable, Equatable, Sendable {
    private enum CodingKeys: String, CodingKey {
        case incidentID = "incidentId"
        case kind, scope, reservation, phase, attempt, failure, owner, session, budget, sequence, created, attempts, damagedRecord
    }
    public let incidentID: UUID
    public let kind: String
    public let scope: String?
    public let reservation: String?
    public let phase: String
    public let attempt: RecoveryAttempt?
    public let failure: String?
    public let owner: LeaseDisplay?
    public let session: String?
    public let budget: Int?
    public let sequence: Int?
    public let created: Date
    public let attempts: [RecoveryAttempt]
    public let damagedRecord: DamagedRecord?
}

/// All mutations are serialized by the coordinator. The existing marker is
/// the fail-closed authority, including empty legacy and unreadable markers.
struct RecoveryStore: Sendable {
    // Exact retained legacy incident identity, independently inspected read-only.
    static let task14OwnerDigest = "fb4abc8cc2704e495a2a68fbdac0ceae155ad82506a160da6fb76936af5545a7"
    static let task14AuthorizationDigest = "022bd94175664ef9157a38d0e7a56ab4717d41aa702d0243f9c6c97576b441ee"
    let marker: URL
    let boardLock: URL
    var gate: URL { boardLock.deletingLastPathComponent().appendingPathComponent("basys3-controller.lock") }

    func snapshot() throws -> String? { try snapshot(at: boardLock) }

    private func snapshot(at boardLock: URL) throws -> String? {
        var st = stat()
        guard lstat(boardLock.path, &st) == 0 else {
            if errno == ENOENT { return nil }
            throw LocalSocketError.systemCall("inspect board reservation", errno)
        }
        guard st.st_mode & S_IFMT == S_IFDIR, st.st_uid == getuid() else { throw LocalSocketError.occupiedByOtherFile }
        let names = try FileManager.default.contentsOfDirectory(atPath: boardLock.path)
        guard names.isEmpty || names == ["owner.txt"] else { throw LocalSocketError.occupiedByOtherFile }
        let file = boardLock.appendingPathComponent("owner.txt")
        var data = Data()
        if !names.isEmpty {
            var info = stat()
            guard lstat(file.path, &info) == 0, info.st_mode & S_IFMT == S_IFREG,
                  info.st_uid == getuid(), info.st_size <= 32768 else { throw LocalSocketError.occupiedByOtherFile }
            data = try Data(contentsOf: file)
        }
        // Bind exact directory identity and owner bytes; no age/PID inference.
        return "\(st.st_dev):\(st.st_ino):\(Self.digest(data))"
    }

    static func digest(_ data: Data) -> String { SHA256.hash(data: data).map { String(format: "%02x", $0) }.joined() }

    func isEmptyLegacyMarker() throws -> Bool {
        var info = stat()
        return lstat(marker.path, &info) == 0 && info.st_mode & S_IFMT == S_IFREG && info.st_uid == getuid() && info.st_mode & 0o777 == 0o600 && info.st_size == 0
    }

    func inspect() throws -> RecoveryIncident? {
        guard LocalLeaseCoordinator.markerExists(marker) else { return nil }
        var info = stat()
        guard lstat(marker.path, &info) == 0, info.st_mode & S_IFMT == S_IFREG, info.st_uid == getuid(), info.st_mode & 0o777 == 0o600 else { throw LocalSocketError.occupiedByOtherFile }
        let bytes = try Data(contentsOf: marker)
        if !bytes.isEmpty { return try JSONDecoder().decode(RecoveryIncident.self, from: bytes) }
        // Preserve the legacy marker until a recovery request is explicitly made.
        return nil
    }

    // Publish only a fully written, synced, private file. No chmod-after-rename window.
    static func publish(_ data: Data, to destination: URL) throws {
        let temporary = destination.deletingLastPathComponent().appendingPathComponent(".incident-" + UUID().uuidString)
        let fd = Darwin.open(temporary.path, O_WRONLY | O_CREAT | O_EXCL | O_NOFOLLOW | O_CLOEXEC, 0o600)
        guard fd >= 0 else { throw LocalSocketError.systemCall("create private incident", errno) }
        defer { Darwin.close(fd); _ = unlink(temporary.path) }
        guard fchmod(fd, 0o600) == 0 else { throw LocalSocketError.systemCall("chmod incident", errno) }
        try data.withUnsafeBytes { bytes in
            var offset = 0
            while offset < bytes.count {
                let count = Darwin.write(fd, bytes.baseAddress!.advanced(by: offset), bytes.count - offset)
                if count < 0 && errno == EINTR { continue }
                guard count > 0 else { throw LocalSocketError.systemCall("write incident", errno) }
                offset += count
            }
        }
        guard fsync(fd) == 0 else { throw LocalSocketError.systemCall("sync incident", errno) }
        guard rename(temporary.path, destination.path) == 0 else { throw LocalSocketError.systemCall("publish incident", errno) }
        try syncDirectory(destination.deletingLastPathComponent())
    }

    static func syncDirectory(_ directory: URL) throws {
        let fd = Darwin.open(directory.path, O_RDONLY | O_DIRECTORY | O_NOFOLLOW | O_CLOEXEC)
        guard fd >= 0 else { throw LocalSocketError.systemCall("open incident directory", errno) }
        defer { Darwin.close(fd) }
        guard fsync(fd) == 0 else { throw LocalSocketError.systemCall("sync incident directory", errno) }
    }

    func save(_ incident: RecoveryIncident) throws {
        try Self.publish(JSONEncoder().encode(incident), to: marker)
    }

    // Only same-user regular files may be reconciled. Do not follow links or
    // read arbitrary device files. Preserve exact bytes before replacement.
    func damagedIncident(_ error: Error) throws -> RecoveryIncident {
        let fd = Darwin.open(marker.path, O_RDONLY | O_NOFOLLOW | O_CLOEXEC | O_NONBLOCK)
        guard fd >= 0 else { throw LocalSocketError.systemCall("inspect damaged marker", errno) }
        defer { Darwin.close(fd) }
        var info = stat()
        guard fstat(fd, &info) == 0, info.st_mode & S_IFMT == S_IFREG, info.st_uid == getuid(), info.st_size <= 16 * 1024 * 1024 else { throw LocalSocketError.occupiedByOtherFile }
        let bytes = try FileHandle(fileDescriptor: fd, closeOnDealloc: false).readToEnd() ?? Data()
        let digest = Self.digest(bytes)
        let path = marker.deletingLastPathComponent().appendingPathComponent("damaged-record-" + digest + ".bin")
        var incident = RecoveryIncident(owner: nil, kind: "damaged-record", scope: nil, reservation: try snapshot())
        incident.failure = "Damaged incident: \(error). Original bytes must be preserved; evidence-only recovery, no destructive authority."
        incident.damagedRecord = DamagedRecord(identity: "\(info.st_dev):\(info.st_ino):\(digest)", originalMode: UInt16(info.st_mode & 0o777), sha256: digest, preservedPath: path.path)
        return incident
    }

    func preserveDamagedRecord(_ incident: RecoveryIncident) throws {
        guard let damaged = incident.damagedRecord else { return }
        // If already migrated, retain the original archive and verify its digest.
        let archive = URL(fileURLWithPath: damaged.preservedPath)
        if let current = try? inspect(), current.id == incident.id {
            var info = stat()
            guard lstat(archive.path, &info) == 0, info.st_mode & S_IFMT == S_IFREG, info.st_uid == getuid(), info.st_mode & 0o777 == 0o600, Self.digest(try Data(contentsOf: archive)) == damaged.sha256 else { throw LocalSocketError.occupiedByOtherFile }
            return
        }
        let current = try damagedIncident(ProtocolError.invalidFields)
        guard current.damagedRecord == damaged, current.reservation == incident.reservation else { throw LocalSocketError.occupiedByOtherFile }
        let fd = Darwin.open(marker.path, O_RDONLY | O_NOFOLLOW | O_CLOEXEC | O_NONBLOCK)
        guard fd >= 0 else { throw LocalSocketError.systemCall("preserve damaged marker", errno) }
        defer { Darwin.close(fd) }
        var info = stat()
        guard fstat(fd, &info) == 0, info.st_mode & S_IFMT == S_IFREG, info.st_uid == getuid() else { throw LocalSocketError.occupiedByOtherFile }
        let bytes = try FileHandle(fileDescriptor: fd, closeOnDealloc: false).readToEnd() ?? Data()
        guard "\(info.st_dev):\(info.st_ino):\(Self.digest(bytes))" == damaged.identity else { throw LocalSocketError.occupiedByOtherFile }
        try Self.publish(bytes, to: archive)
    }

    func withDrainedController<T>(_ body: () throws -> T) throws -> T {
        try FileManager.default.createDirectory(at: gate.deletingLastPathComponent(), withIntermediateDirectories: true)
        let fd = Darwin.open(gate.path, O_CREAT | O_RDWR | O_NOFOLLOW | O_CLOEXEC, 0o600)
        guard fd >= 0 else { throw LocalSocketError.systemCall("open controller fence", errno) }
        defer { Darwin.close(fd) }
        var info = stat()
        guard fstat(fd, &info) == 0, info.st_mode & S_IFMT == S_IFREG, info.st_uid == getuid(), info.st_mode & 0o777 == 0o600 else { throw LocalSocketError.occupiedByOtherFile }
        guard flock(fd, LOCK_EX | LOCK_NB) == 0 else { throw LocalSocketError.systemCall("controller still owns fence", errno) }
        return try body()
    }

    private func retiredLock(_ incident: RecoveryIncident) -> URL {
        boardLock.deletingLastPathComponent().appendingPathComponent("basys3-retired-" + incident.id.uuidString)
    }

    func matches(_ incident: RecoveryIncident) throws -> Bool {
        let current = try snapshot()
        if current == incident.reservation { return true }
        guard current == nil, incident.reservation != nil else { return false }
        return try snapshot(at: retiredLock(incident)) == incident.reservation
    }

    /// Verify the actual retained evidence, not a successful report flag.
    /// Generic incidents still require independent operator interpretation.
    func verifyEvidence(_ attempt: RecoveryAttempt) throws {
        let directory = marker.deletingLastPathComponent().appendingPathComponent("recovery-evidence", isDirectory: true).appendingPathComponent(attempt.id.uuidString.lowercased(), isDirectory: true)
        guard let evidence = attempt.evidence, URL(fileURLWithPath: evidence).standardizedFileURL.path == directory.path else {
            throw LocalSocketError.occupiedByOtherFile
        }
        func read(_ name: String, limit: Int = 8 * 1024 * 1024) throws -> Data {
            guard !name.contains("/"), name != ".", name != ".." else { throw LocalSocketError.occupiedByOtherFile }
            let file = directory.appendingPathComponent(name)
            var st = stat()
            guard lstat(file.path, &st) == 0, st.st_mode & S_IFMT == S_IFREG, st.st_uid == getuid(), st.st_size <= limit else {
                throw LocalSocketError.occupiedByOtherFile
            }
            return try Data(contentsOf: file)
        }
        var st = stat()
        guard lstat(directory.path, &st) == 0, st.st_mode & S_IFMT == S_IFDIR, st.st_uid == getuid(), st.st_mode & 0o777 == 0o700 else {
            throw LocalSocketError.occupiedByOtherFile
        }
        let manifest = try JSONDecoder().decode([String:String].self, from: read("manifest.json", limit: 65536))
        let names = Set(try FileManager.default.contentsOfDirectory(atPath: directory.path))
        guard names == Set(manifest.keys).union(["manifest.json"]), !names.contains("failure.txt") else {
            throw LocalSocketError.occupiedByOtherFile
        }
        for (name, hash) in manifest {
            guard Self.digest(try read(name)) == hash else { throw LocalSocketError.occupiedByOtherFile }
        }
        if attempt.plan.hasPrefix("operator-evidence:") {
            guard names == ["manifest.json", "operator-evidence.txt"],
                  let digest = manifest["operator-evidence.txt"], attempt.plan == "operator-evidence:" + digest,
                  !(try read("operator-evidence.txt")).isEmpty else { throw LocalSocketError.occupiedByOtherFile }
        } else {
            let baseline = "2d82e496c9e857fc361f353d5cf50e9790902965ffd2eef53e7854dd605bac46"
            let required = Set(["authorization.json", "detect.log", "current.bin", "current-repeat.bin", "current.log", "current-repeat.log", "registers-before.log", "final.bin", "final-repeat.bin", "final.log", "final-repeat.log", "registers-after.log"])
            guard required.isSubset(of: names), manifest["authorization.json"] == Self.task14AuthorizationDigest,
                  manifest["final.bin"] == baseline, manifest["final-repeat.bin"] == baseline,
                  manifest["current.bin"] == manifest["current-repeat.bin"] else { throw LocalSocketError.occupiedByOtherFile }
            let current = try read("current.bin"), final = try read("final.bin")
            guard current.count == 0x400000, final.count == 0x400000,
                  current.prefix(0x3f0000) == final.prefix(0x3f0000) else { throw LocalSocketError.occupiedByOtherFile }
            for name in ["registers-before.log", "registers-after.log"] {
                let log = String(decoding: try read(name), as: UTF8.self)
                guard log.contains("opcode=9f tx=000000 rx=010215"), log.contains("opcode=05 tx=00 rx=00"), log.contains("opcode=35 tx=00 rx=02") else { throw LocalSocketError.occupiedByOtherFile }
            }
            if current != final {
                guard attempt.plan.hasPrefix("restore:"), names.contains("restore.log") else { throw LocalSocketError.occupiedByOtherFile }
                let log = String(decoding: try read("restore.log"), as: UTF8.self)
                let mutations = log.split(separator: "\n").compactMap { row -> String? in
                    guard let range = row.range(of: "opcode=") else { return "invalid" }
                    let command = String(row[range.lowerBound...]).components(separatedBy: " rx=")[0]
                    if ["opcode=9f", "opcode=05", "opcode=35", "opcode=03"].contains(where: { command.hasPrefix($0 + " ") }) { return nil }
                    return command
                }
                guard mutations == ["opcode=06 tx=", "opcode=d8 tx=3f0000", "opcode=06 tx=", "opcode=02 tx=3f0000a5006798"] else { throw LocalSocketError.occupiedByOtherFile }
            } else if names.contains("restore.log") { throw LocalSocketError.occupiedByOtherFile }
        }
    }

    func resolve(_ incident: RecoveryIncident) throws {
        guard try matches(incident) else { throw LocalSocketError.occupiedByOtherFile }
        guard let attempt = incident.attempts.last else { throw LocalSocketError.occupiedByOtherFile }
        try verifyEvidence(attempt)
        try preserveDamagedRecord(incident)
        try save(incident)
        let archive = marker.deletingLastPathComponent().appendingPathComponent("recovery-history", isDirectory: true)
        try FileManager.default.createDirectory(at: archive, withIntermediateDirectories: true, attributes: [.posixPermissions: 0o700])
        let destination = archive.appendingPathComponent(incident.id.uuidString + ".json")
        try Self.publish(JSONEncoder().encode(incident), to: destination)
        if incident.reservation != nil, try snapshot() != nil {
            let retired = retiredLock(incident)
            guard !LocalLeaseCoordinator.markerExists(retired), rename(boardLock.path, retired.path) == 0 else {
                throw LocalSocketError.systemCall("archive reservation", errno)
            }
        }
        guard unlink(marker.path) == 0 else { throw LocalSocketError.systemCall("retire incident", errno) }
        try Self.syncDirectory(marker.deletingLastPathComponent())
    }
}
