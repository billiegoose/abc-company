import Dispatch

/// Serializes synchronous camera configuration, startup and teardown away from the UI.
public final class CameraWorker: Sendable {
    private let queue = DispatchQueue(label: "com.ananabanana.APPLEPIE.camera")

    public init() {}

    public func run<Value: Sendable>(_ work: @Sendable @escaping () throws -> Value) async throws -> Value {
        try await withCheckedThrowingContinuation { continuation in
            queue.async { continuation.resume(with: Result(catching: work)) }
        }
    }
}
