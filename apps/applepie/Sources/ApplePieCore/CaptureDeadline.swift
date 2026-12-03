import Foundation

/// The admitted deadline and clock travel together, including under an injected broker clock.
public struct CaptureDeadline: Sendable {
    private let end: Duration
    private let now: @Sendable () -> Duration

    init(end: Duration, now: @escaping @Sendable () -> Duration) {
        self.end = end
        self.now = now
    }

    public init(timeout: Duration) {
        let start = ContinuousClock.now
        self.init(end: timeout, now: { start.duration(to: .now) })
    }

    public var remaining: Duration { end - now() }

    public func check() throws {
        guard remaining > .zero else { throw Expired() }
    }

    public struct Expired: LocalizedError {
        public init() {}

        public var errorDescription: String? { "Capture deadline elapsed" }
    }
}
