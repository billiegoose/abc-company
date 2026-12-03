import Foundation

/// Consumes one explicitly requested preview frame; never encodes idle video frames.
public final class FrameCaptureLatch: @unchecked Sendable {
    private let lock = NSLock()
    private var armedRequest: (sequence: UInt64, deadline: CaptureDeadline?)?

    public init() {}

    public func arm(request: UInt64, deadline: CaptureDeadline? = nil) {
        lock.lock()
        defer { lock.unlock() }
        guard deadline.map({ $0.remaining > .zero }) ?? true else { return }
        armedRequest = (request, deadline)
    }

    public func consume() -> UInt64? {
        lock.lock()
        defer { lock.unlock() }
        defer { armedRequest = nil }
        guard let request = armedRequest, request.deadline.map({ $0.remaining > .zero }) ?? true else { return nil }
        return request.sequence
    }

    public func reset() {
        lock.lock()
        armedRequest = nil
        lock.unlock()
    }
}
