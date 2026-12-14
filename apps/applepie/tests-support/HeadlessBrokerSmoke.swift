import Foundation
import CoreGraphics
import ImageIO
import UniformTypeIdentifiers
import ApplePieCore

@main struct Smoke {
    static func main() async throws {
        let root = URL(fileURLWithPath: CommandLine.arguments[1])
        let native = CommandLine.arguments.contains("--native")
        let broker = HeadlessBrokerClient(directory: root.appendingPathComponent("state"))
        let server = LocalCaptureSocket(socketURL: root.appendingPathComponent("capture.sock"), broker: broker) { request, deadline in
            precondition(deadline.remaining > .zero)
            if native {
                precondition(request.thread?.provider == "codex")
                precondition(request.thread?.environmentID != nil)
                let width = 64, height = 48
                let context = CGContext(data: nil, width: width, height: height, bitsPerComponent: 8,
                    bytesPerRow: width * 4, space: CGColorSpaceCreateDeviceRGB(),
                    bitmapInfo: CGImageAlphaInfo.noneSkipLast.rawValue)!
                context.setFillColor(request.camera == .board ? CGColor(red: 1, green: 0, blue: 0, alpha: 1) : CGColor(red: 0, green: 0, blue: 1, alpha: 1))
                context.fill(CGRect(x: 0, y: 0, width: width, height: height))
                let data = NSMutableData()
                let destination = CGImageDestinationCreateWithData(data, UTType.jpeg.identifier as CFString, 1, nil)!
                CGImageDestinationAddImage(destination, context.makeImage()!, nil)
                precondition(CGImageDestinationFinalize(destination))
                let store = CaptureFileStore(directory: root.appendingPathComponent("captures"))
                let artifact = try store.saveJPEG(data as Data, role: request.camera)
                try CaptureHistoryStore(fileURL: root.appendingPathComponent("capture-history.jsonl")).append(
                    CaptureHistoryEntry(artifact: artifact, origin: .codex, session: request.session, thread: request.thread))
                return artifact.response
            }
            precondition(request.thread?.threadID == "test-thread")
            return .failure("camera_not_allowed", "mock allowlist denial", camera: request.camera)
        }
        try server.start()
        defer { server.stop() }
        try await broker.setAuthorization(true)
        let status = try await broker.operatorStatus()
        precondition(status.authorized)
        print("READY")
        fflush(nil)
        for _ in 0..<1200 {
            if FileManager.default.fileExists(atPath: root.appendingPathComponent("done").path) { break }
            try await Task.sleep(for: .milliseconds(50))
        }
        let final = try await broker.operatorStatus()
        let history = try await broker.historyPage(after: 0).events.filter(\.isVisible)
        if native {
            precondition(final.owner == nil && !final.operationActive)
            let photos = try CaptureHistoryStore(fileURL: root.appendingPathComponent("capture-history.jsonl")).load()
            precondition(photos.count == 2 && photos.allSatisfy { $0.thread?.provider == "codex" })
            precondition(history.last?.event == "released")
        } else {
            precondition(final.owner?.threadID == "test-thread" && !final.operationActive)
            precondition(history.last?.event == "checked_out")
        }
        print("SWIFT VERIFIED")
    }
}
