import Darwin
import Foundation
import Security

public enum ApplicationID {
    public static func isValid(_ name: String) -> Bool {
        let bytes = Array(name.utf8)
        return (1...48).contains(bytes.count) && (97...122).contains(bytes[0]) &&
            bytes.allSatisfy { (97...122).contains($0) || (48...57).contains($0) || $0 == 45 }
    }
}

struct RegisteredApplication: Decodable, Sendable {
    let name: String
    let revoked: Bool
}

public enum ApplicationCredentialStatus: String, Sendable {
    case present = "Local credential present"
    case missing = "Local credential missing or incomplete"
    case unsafe = "Local credential inaccessible or unsafe"
}

public struct ApplicationRegistration: Identifiable, Sendable, Equatable {
    public let name: String
    public let revoked: Bool
    public let credential: ApplicationCredentialStatus
    public var id: String { name }
    public init(name: String, revoked: Bool, credential: ApplicationCredentialStatus) {
        self.name = name; self.revoked = revoked; self.credential = credential
    }
}

public enum ApplicationAdminError: LocalizedError, Equatable {
    case invalidName, missingCredential, unsafeStorage, busy, publishFailed, cleanupFailed
    case activeCredentialMissing, duplicate, unknown, adminRejected, requestRejected, brokerUnavailable, outcomeUncertain

    public var errorDescription: String? {
        switch self {
        case .invalidName: "Use 1–48 lowercase ASCII letters, digits or hyphens, starting with a letter."
        case .missingCredential: "Local credential is missing or incomplete."
        case .unsafeStorage: "Private application credential storage is inaccessible or unsafe."
        case .busy: "Another operator is managing application credentials. Try again."
        case .publishFailed: "Could not publish the private credential. Refresh and retry registration."
        case .cleanupFailed: "Broker revoked the application, but local credential cleanup failed. Correct storage access and retry revocation."
        case .activeCredentialMissing: "Active registration has a missing or incomplete credential. Revoke it before registering again."
        case .duplicate: "Already registered with a different credential. Revoke it before registering again."
        case .unknown: "The broker has no registration for this application."
        case .adminRejected: "The broker rejected administrative access. Check the private broker configuration."
        case .requestRejected: "The broker rejected application administration. Refresh before retrying."
        case .brokerUnavailable: "Cannot read application registrations. Check the broker service and private administrative credential."
        case .outcomeUncertain: "Broker unavailable or reply uncertain. Refresh registrations and repeat the confirmed action if necessary."
        }
    }
}

/// Same paths, lock, raw hex format and publication ordering as application_client.py.
/// No key leaves this module except in an authenticated broker registration request.
public struct ApplicationCredentialStore: Sendable {
    public let supportDirectory: URL
    public static var defaultStore: Self {
        Self(supportDirectory: FileManager.default.homeDirectoryForCurrentUser
            .appendingPathComponent("Library/Application Support/APPLEPIE"))
    }
    public init(supportDirectory: URL) { self.supportDirectory = supportDirectory }
    private var directory: URL { supportDirectory.appendingPathComponent("fpga-applications") }
    private func path(_ name: String) -> String { directory.appendingPathComponent(name + ".key").path }

    private func check(_ info: stat, kind: mode_t, mode: mode_t) throws {
        guard info.st_uid == getuid(), info.st_mode & mode_t(S_IFMT) == kind,
              info.st_mode & 0o7777 == mode, kind != mode_t(S_IFREG) || info.st_nlink == 1 else {
            throw ApplicationAdminError.unsafeStorage
        }
    }

    private func checkDirectory(_ url: URL, create: Bool) throws {
        if create, mkdir(url.path, 0o700) != 0, errno != EEXIST { throw ApplicationAdminError.unsafeStorage }
        var info = stat()
        guard lstat(url.path, &info) == 0 else {
            throw errno == ENOENT ? ApplicationAdminError.missingCredential : .unsafeStorage
        }
        try check(info, kind: mode_t(S_IFDIR), mode: 0o700)
    }

    private func checkFile(_ fd: Int32) throws {
        var info = stat()
        guard fstat(fd, &info) == 0 else { throw ApplicationAdminError.unsafeStorage }
        try check(info, kind: mode_t(S_IFREG), mode: 0o600)
    }

    func withLock<T>(_ action: () throws -> T) throws -> T {
        do {
            try checkDirectory(supportDirectory, create: true)
            try checkDirectory(directory, create: true)
        } catch { throw ApplicationAdminError.unsafeStorage }
        let fd = open(directory.appendingPathComponent("application-admin.lock").path,
                      O_RDWR | O_CREAT | O_NOFOLLOW | O_NONBLOCK | O_CLOEXEC, 0o600)
        guard fd >= 0 else { throw ApplicationAdminError.unsafeStorage }
        defer { close(fd) }
        try checkFile(fd)
        guard flock(fd, LOCK_EX | LOCK_NB) == 0 else { throw ApplicationAdminError.busy }
        return try action()
    }

    func read(_ name: String) throws -> String {
        guard ApplicationID.isValid(name) else { throw ApplicationAdminError.invalidName }
        try checkDirectory(supportDirectory, create: false)
        try checkDirectory(directory, create: false)
        let fd = open(path(name), O_RDONLY | O_NOFOLLOW | O_NONBLOCK | O_CLOEXEC)
        guard fd >= 0 else { throw errno == ENOENT ? ApplicationAdminError.missingCredential : .unsafeStorage }
        defer { close(fd) }
        try checkFile(fd)
        var bytes = [UInt8](repeating: 0, count: 65)
        let count = Darwin.read(fd, &bytes, bytes.count)
        guard count >= 0 else { throw ApplicationAdminError.unsafeStorage }
        guard count == 64, bytes.prefix(64).allSatisfy({ (48...57).contains($0) || (97...102).contains($0) }) else {
            throw ApplicationAdminError.missingCredential
        }
        return String(decoding: bytes.prefix(64), as: UTF8.self)
    }

    public func status(_ name: String) -> ApplicationCredentialStatus {
        do { _ = try read(name); return .present }
        catch ApplicationAdminError.missingCredential { return .missing }
        catch { return .unsafe }
    }

    private func syncDirectory() throws {
        let fd = open(directory.path, O_RDONLY | O_DIRECTORY | O_NOFOLLOW | O_CLOEXEC)
        guard fd >= 0 else { throw ApplicationAdminError.unsafeStorage }
        defer { close(fd) }
        guard fsync(fd) == 0 else { throw ApplicationAdminError.unsafeStorage }
    }

    func create(_ name: String) throws -> String {
        guard ApplicationID.isValid(name) else { throw ApplicationAdminError.invalidName }
        var random = [UInt8](repeating: 0, count: 32)
        guard SecRandomCopyBytes(kSecRandomDefault, random.count, &random) == errSecSuccess else {
            throw ApplicationAdminError.publishFailed
        }
        let key = random.map { String(format: "%02x", $0) }.joined()
        let temporary = directory.appendingPathComponent(".app-key-" + UUID().uuidString).path
        let fd = open(temporary, O_WRONLY | O_CREAT | O_EXCL | O_NOFOLLOW | O_CLOEXEC, 0o600)
        guard fd >= 0 else { throw ApplicationAdminError.publishFailed }
        defer { close(fd); unlink(temporary) }
        let data = Array(key.utf8)
        let count = data.withUnsafeBytes { Darwin.write(fd, $0.baseAddress, $0.count) }
        guard count == data.count, fsync(fd) == 0, rename(temporary, path(name)) == 0 else {
            throw ApplicationAdminError.publishFailed
        }
        do { try syncDirectory() } catch { throw ApplicationAdminError.publishFailed }
        return key
    }

    func remove(_ name: String) throws {
        guard ApplicationID.isValid(name) else { throw ApplicationAdminError.invalidName }
        guard unlink(path(name)) == 0 || errno == ENOENT else { throw ApplicationAdminError.cleanupFailed }
        do { try syncDirectory() } catch { throw ApplicationAdminError.cleanupFailed }
    }
}
