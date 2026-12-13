import Foundation
import ApplePieCore

@main struct Smoke {
    static func main() async throws {
        let root = URL(fileURLWithPath: CommandLine.arguments[1])
        let broker = HeadlessBrokerClient(directory: root.appendingPathComponent("state"))
        let server = LocalCaptureSocket(socketURL: root.appendingPathComponent("capture.sock"), broker: broker) { request, deadline in
            precondition(request.thread?.threadID == "test-thread")
            precondition(deadline.remaining > .zero)
            return .failure("camera_not_allowed", "mock allowlist denial", camera: request.camera)
        }
        try server.start()
        defer { server.stop() }
        try await broker.setAuthorization(true)
        let status = try await broker.operatorStatus()
        precondition(status.authorized)
        print("READY")
        fflush(nil)
        for _ in 0..<300 {
            if FileManager.default.fileExists(atPath: root.appendingPathComponent("done").path) { break }
            try await Task.sleep(for: .milliseconds(50))
        }
        let final = try await broker.operatorStatus()
        precondition(final.owner?.threadID == "test-thread" && !final.operationActive)
        precondition(final.history.first?.event == .checkedOut)
        print("SWIFT VERIFIED")
    }
}
