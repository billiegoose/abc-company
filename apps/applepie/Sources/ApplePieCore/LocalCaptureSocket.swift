import Darwin
import Foundation

public enum LocalSocketError: Error, LocalizedError {
    case pathTooLong
    case socketAlreadyRunning
    case occupiedByOtherFile
    case occupiedByOtherUser
    case systemCall(String, Int32)

    public var errorDescription: String? {
        switch self {
        case .pathTooLong: "Unix socket path exceeds macOS limits"
        case .socketAlreadyRunning: "A.P.P.L.E.P.I.E. socket server is already running"
        case .occupiedByOtherFile: "Socket path is occupied by a non-socket file"
        case .occupiedByOtherUser: "Socket path belongs to another user"
        case .systemCall(let name, let code): "\(name) failed (errno \(code))"
        }
    }
}

/// A local, one-request-per-connection JSON-line socket. Never opens cameras itself.
public final class LocalCaptureSocket: @unchecked Sendable {
    /// Return after capture work has drained. Throw if quiescence cannot be confirmed.
    public typealias Handler = @Sendable (CaptureRequest, CaptureDeadline) async throws -> CaptureResponse

    public let socketURL: URL
    public let leases: HeadlessBrokerClient
    private let handler: Handler
    private let lock = NSLock()
    private var listeningFD: Int32 = -1
    private var lockFD: Int32 = -1
    private var legacyFD: Int32 = -1
    private let acceptQueue = DispatchQueue(label: "com.ananabanana.APPLEPIE.socket.accept")
    private let clientQueue = DispatchQueue(label: "com.ananabanana.APPLEPIE.socket.client", attributes: .concurrent)

    public init(socketURL: URL, broker: HeadlessBrokerClient = HeadlessBrokerClient(), handler: @escaping Handler) {
        self.socketURL = socketURL
        self.leases = broker
        self.handler = handler
    }

    public static func defaultSocketURL() throws -> URL {
        try ConfigurationStore.defaultStore().fileURL
            .deletingLastPathComponent().appendingPathComponent("capture.sock")
    }

    public func start() throws {
        lock.lock()
        defer { lock.unlock() }
        guard listeningFD == -1 else { throw LocalSocketError.socketAlreadyRunning }
        let path = socketURL.path
        let pathBytes = Array(path.utf8CString)
        var address = sockaddr_un()
        guard pathBytes.count <= MemoryLayout.size(ofValue: address.sun_path) else {
            throw LocalSocketError.pathTooLong
        }
        let parent = socketURL.deletingLastPathComponent()
        try FileManager.default.createDirectory(at: parent, withIntermediateDirectories: true)
        var parentInfo = stat()
        guard lstat(parent.path, &parentInfo) == 0, parentInfo.st_uid == getuid(),
              parentInfo.st_mode & mode_t(S_IFMT) == mode_t(S_IFDIR) else { throw LocalSocketError.occupiedByOtherFile }
        try FileManager.default.setAttributes([.posixPermissions: 0o700], ofItemAtPath: parent.path)
        // A shared lock excludes every old Swift authority, including on rollback.
        // The separate exclusive endpoint lock serializes new GUI instances.
        func acquire(_ name: String, _ mode: Int32) throws -> Int32 {
            let fd = Darwin.open(parent.appendingPathComponent(name).path, O_CREAT | O_RDWR | O_NOFOLLOW | O_CLOEXEC | O_NONBLOCK, 0o600)
            guard fd >= 0 else { throw LocalSocketError.systemCall("open lock", errno) }
            var info = stat()
            guard fstat(fd, &info) == 0, info.st_uid == getuid(), info.st_nlink == 1,
                  info.st_mode & mode_t(S_IFMT) == mode_t(S_IFREG), info.st_mode & 0o7777 == 0o600,
                  flock(fd, mode | LOCK_NB) == 0 else {
                Darwin.close(fd)
                throw LocalSocketError.socketAlreadyRunning
            }
            return fd
        }
        let oldAuthority = try acquire("capture.lock", LOCK_SH)
        defer { if listeningFD == -1 { Darwin.close(oldAuthority) } }
        let guardFD = try acquire("capture-endpoint.lock", LOCK_EX)
        defer { if listeningFD == -1 { Darwin.close(guardFD) } }
        var marker = stat()
        let fence = parent.appendingPathComponent("operation-unresolved")
        guard lstat(fence.path, &marker) == 0, marker.st_uid == getuid(),
              marker.st_mode & mode_t(S_IFMT) == mode_t(S_IFDIR), marker.st_mode & 0o7777 == 0o700,
              try FileManager.default.contentsOfDirectory(atPath: fence.path).isEmpty else {
            throw LocalSocketError.socketAlreadyRunning
        }
        var current = stat()
        if lstat(path, &current) == 0 {
            guard (current.st_mode & mode_t(S_IFMT)) == mode_t(S_IFSOCK) else {
                throw LocalSocketError.occupiedByOtherFile
            }
            guard current.st_uid == getuid() else { throw LocalSocketError.occupiedByOtherUser }
            guard unlink(path) == 0 else { throw LocalSocketError.systemCall("unlink", errno) }
        } else if errno != ENOENT {
            throw LocalSocketError.systemCall("lstat", errno)
        }

        let fd = Darwin.socket(AF_UNIX, SOCK_STREAM, 0)
        guard fd >= 0 else { throw LocalSocketError.systemCall("socket", errno) }
        do {
            address.sun_len = UInt8(MemoryLayout<sockaddr_un>.size)
            address.sun_family = sa_family_t(AF_UNIX)
            withUnsafeMutableBytes(of: &address.sun_path) { bytes in
                bytes.copyBytes(from: pathBytes.map(UInt8.init))
            }
            let bound = withUnsafePointer(to: &address) { pointer in
                pointer.withMemoryRebound(to: sockaddr.self, capacity: 1) {
                    Darwin.bind(fd, $0, socklen_t(MemoryLayout<sockaddr_un>.size))
                }
            }
            guard bound == 0 else { throw LocalSocketError.systemCall("bind", errno) }
            guard chmod(path, 0o600) == 0 else { throw LocalSocketError.systemCall("chmod", errno) }
            guard Darwin.listen(fd, 8) == 0 else { throw LocalSocketError.systemCall("listen", errno) }
            let acceptFD = fcntl(fd, F_DUPFD_CLOEXEC, 0)
            guard acceptFD >= 0 else { throw LocalSocketError.systemCall("duplicate listener", errno) }
            listeningFD = acceptFD
            lockFD = guardFD
            legacyFD = oldAuthority
            Darwin.close(fd)
            acceptQueue.async { [weak self] in
                defer { Darwin.close(acceptFD) }
                self?.acceptLoop(fd: acceptFD)
            }
        } catch {
            Darwin.close(fd)
            unlink(path)
            throw error
        }
    }

    public func stop() {
        lock.lock()
        defer { lock.unlock() }
        stopLocked(fd: listeningFD)
    }

    private func stopLocked(fd: Int32) {
        guard fd >= 0, listeningFD == fd else { return }
        let oldLockFD = lockFD
        let oldLegacyFD = legacyFD
        listeningFD = -1
        lockFD = -1
        legacyFD = -1
        Darwin.shutdown(fd, SHUT_RDWR)
        unlink(socketURL.path)
        if oldLockFD >= 0 { Darwin.close(oldLockFD) }
        if oldLegacyFD >= 0 { Darwin.close(oldLegacyFD) }
    }

    deinit { stop() }

    private func acceptLoop(fd: Int32) {
        defer { lock.withLock { stopLocked(fd: fd) } }
        while true {
            let client = Darwin.accept(fd, nil, nil)
            if client < 0 {
                if errno == EINTR { continue }
                break
            }
            lock.lock()
            guard listeningFD == fd else {
                lock.unlock()
                Darwin.close(client)
                return
            }
            let guardFD = fcntl(lockFD, F_DUPFD_CLOEXEC, 0)
            let oldFD = fcntl(legacyFD, F_DUPFD_CLOEXEC, 0)
            lock.unlock()
            guard guardFD >= 0, oldFD >= 0 else {
                if guardFD >= 0 { Darwin.close(guardFD) }
                if oldFD >= 0 { Darwin.close(oldFD) }
                Darwin.close(client)
                continue
            }
            clientQueue.async { [self] in handleClient(client, guardFD: guardFD, oldFD: oldFD) }
        }
    }

    private func handleClient(_ client: Int32, guardFD: Int32, oldFD: Int32) {
        var handedOff = false
        defer { if !handedOff { Darwin.close(guardFD); Darwin.close(oldFD) } }
        var noSIGPIPE: Int32 = 1
        withUnsafePointer(to: &noSIGPIPE) {
            _ = setsockopt(client, SOL_SOCKET, SO_NOSIGPIPE, $0, socklen_t(MemoryLayout<Int32>.size))
        }
        var timeout = timeval(tv_sec: 5, tv_usec: 0)
        withUnsafePointer(to: &timeout) {
            _ = setsockopt(client, SOL_SOCKET, SO_RCVTIMEO, $0, socklen_t(MemoryLayout<timeval>.size))
            _ = setsockopt(client, SOL_SOCKET, SO_SNDTIMEO, $0, socklen_t(MemoryLayout<timeval>.size))
        }
        var peerUID: uid_t = 0
        var peerGID: gid_t = 0
        guard getpeereid(client, &peerUID, &peerGID) == 0, peerUID == getuid() else {
            sendResponse(.failure("peer_not_authorized", "Only a process belonging to the app user may connect"), to: client)
            return
        }
        let payload: Data
        do {
            payload = try readLine(from: client)
        } catch {
            let code = (error as? ProtocolError) == .oversized ? "request_too_large" : "invalid_request"
            sendResponse(.failure(code, "Missing newline, oversized request, or read timeout").withVersion(LeaseRequest.version), to: client)
            return
        }
        let request: LeaseRequest
        do {
            request = try LeaseRequest.decode(payload)
        } catch ProtocolError.leaseRequired {
            sendResponse(.failure("lease_required", "Upgrade to protocol v3, check out a lease, and send capture with its lease_token"), to: client)
            return
        } catch {
            let code: String
            switch error {
            case ProtocolError.unsupportedVersion: code = "unsupported_version"
            case ProtocolError.unsupportedCommand: code = "unsupported_command"
            case ProtocolError.invalidMetadata: code = "invalid_metadata"
            default: code = "invalid_request"
            }
            sendResponse(.failure(code, "Invalid or unsupported lease request").withVersion(LeaseRequest.version), to: client)
            return
        }
        handedOff = true
        Task.detached { [self] in
            let response = await leases.handle(request, capture: handler)
            Darwin.close(guardFD)
            Darwin.close(oldFD)
            sendResponse(response, to: client)
        }
    }

    private func readLine(from client: Int32) throws -> Data {
        var buffer = Data()
        while buffer.count <= CaptureProtocol.maximumRequestBytes {
            var byte: UInt8 = 0
            let count = Darwin.recv(client, &byte, 1, 0)
            guard count == 1 else { throw ProtocolError.invalidJSON }
            if byte == 0x0A { return buffer }
            buffer.append(byte)
        }
        throw ProtocolError.oversized
    }

    private func sendResponse(_ response: CaptureResponse, to client: Int32) {
        defer { Darwin.close(client) }
        guard let bytes = try? CaptureProtocol.encodeResponse(response) else { return }
        bytes.withUnsafeBytes { buffer in
            guard let base = buffer.baseAddress else { return }
            var offset = 0
            while offset < buffer.count {
                let count = Darwin.send(client, base.advanced(by: offset), buffer.count - offset, 0)
                if count <= 0 { return }
                offset += count
            }
        }
    }
}

/// Small testable client; a future PGC bridge can use the same newline protocol.
public enum LocalCaptureClient {
    public static func request(_ request: CaptureRequest, socketURL: URL) throws -> CaptureResponse {
        try sendRaw(CaptureProtocol.encodeRequest(request), socketURL: socketURL)
    }

    public static func sendRaw(_ request: Data, socketURL: URL) throws -> CaptureResponse {
        let bytes = try exchange(request, socketURL: socketURL, timeout: 25, maximumBytes: 4096)
        let decoder = JSONDecoder()
        decoder.keyDecodingStrategy = .convertFromSnakeCase
        decoder.dateDecodingStrategy = .iso8601
        return try decoder.decode(CaptureResponse.self, from: bytes)
    }

    static func exchange(_ request: Data, socketURL: URL, timeout: Int, maximumBytes: Int) throws -> Data {
        let pathBytes = Array(socketURL.path.utf8CString)
        var address = sockaddr_un()
        guard pathBytes.count <= MemoryLayout.size(ofValue: address.sun_path) else {
            throw LocalSocketError.pathTooLong
        }
        let fd = Darwin.socket(AF_UNIX, SOCK_STREAM, 0)
        guard fd >= 0 else { throw LocalSocketError.systemCall("socket", errno) }
        defer { Darwin.close(fd) }
        address.sun_len = UInt8(MemoryLayout<sockaddr_un>.size)
        address.sun_family = sa_family_t(AF_UNIX)
        withUnsafeMutableBytes(of: &address.sun_path) { $0.copyBytes(from: pathBytes.map(UInt8.init)) }
        let connected = withUnsafePointer(to: &address) { pointer in
            pointer.withMemoryRebound(to: sockaddr.self, capacity: 1) {
                Darwin.connect(fd, $0, socklen_t(MemoryLayout<sockaddr_un>.size))
            }
        }
        guard connected == 0 else { throw LocalSocketError.systemCall("connect", errno) }
        var noSIGPIPE: Int32 = 1
        _ = setsockopt(fd, SOL_SOCKET, SO_NOSIGPIPE, &noSIGPIPE, socklen_t(MemoryLayout<Int32>.size))
        let deadline = ContinuousClock.now.advanced(by: .seconds(timeout))
        let flags = fcntl(fd, F_GETFL)
        guard flags >= 0, fcntl(fd, F_SETFL, flags | O_NONBLOCK) == 0 else {
            throw LocalSocketError.systemCall("socket nonblocking", errno)
        }
        // Keep one absolute deadline for the entire exchange. poll avoids
        // repeatedly converting Swift Duration into Darwin socket timevals.
        func waitReady(_ events: Int16) throws {
            while true {
                let remaining = ContinuousClock.now.duration(to: deadline)
                guard remaining > .zero else { throw LocalSocketError.systemCall("socket deadline", ETIMEDOUT) }
                let parts = remaining.components
                let millis = parts.seconds * 1_000 + parts.attoseconds / 1_000_000_000_000_000
                guard millis > 0 else { throw LocalSocketError.systemCall("socket deadline", ETIMEDOUT) }
                var descriptor = pollfd(fd: fd, events: events, revents: 0)
                let result = Darwin.poll(&descriptor, 1, Int32(clamping: millis))
                if result < 0 && errno == EINTR { continue }
                guard result >= 0 else { throw LocalSocketError.systemCall("socket poll", errno) }
                if result == 0 { continue }
                guard ContinuousClock.now < deadline else { throw LocalSocketError.systemCall("socket deadline", ETIMEDOUT) }
                // A hung-up socket may still have buffered response bytes;
                // let send/recv report EOF or the actual socket error.
                return
            }
        }
        try request.withUnsafeBytes { buffer in
            guard let base = buffer.baseAddress else { throw ProtocolError.invalidJSON }
            var offset = 0
            while offset < buffer.count {
                try waitReady(Int16(POLLOUT))
                let written = Darwin.send(fd, base.advanced(by: offset), buffer.count - offset, 0)
                if written < 0 && (errno == EINTR || errno == EAGAIN || errno == EWOULDBLOCK) { continue }
                guard written > 0 else { throw LocalSocketError.systemCall("send", errno) }
                offset += written
            }
        }
        var bytes = Data()
        var chunk = [UInt8](repeating: 0, count: 4096)
        while bytes.count < maximumBytes {
            try waitReady(Int16(POLLIN))
            let received = Darwin.recv(fd, &chunk, min(chunk.count, maximumBytes - bytes.count), 0)
            if received < 0 && (errno == EINTR || errno == EAGAIN || errno == EWOULDBLOCK) { continue }
            guard received > 0 else { throw ProtocolError.invalidJSON }
            let part = chunk.prefix(received)
            if let newline = part.firstIndex(of: 10) {
                guard newline == received - 1 else { throw ProtocolError.invalidJSON }
                bytes.append(contentsOf: part.prefix(upTo: newline))
                return bytes
            }
            bytes.append(contentsOf: part)
        }
        throw ProtocolError.oversized
    }

}
