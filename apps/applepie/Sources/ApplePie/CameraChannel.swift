import AppKit
import AVFoundation
import CoreImage
import Foundation
import SwiftUI
import ApplePieCore

struct CameraQuiescenceError: LocalizedError {
    var errorDescription: String? { "The camera stream did not stop after automated capture" }
}

struct CameraCaptureError: LocalizedError {
    let message: String
    var errorDescription: String? { message }
}

@MainActor
final class CameraChannel: NSObject, ObservableObject, AVCaptureVideoDataOutputSampleBufferDelegate {
    // Only operator streams are published to the local preview layer.
    @Published private(set) var session: AVCaptureSession?
    @Published private(set) var isCapturing = false
    @Published private(set) var isTransitioning = false
    @Published private(set) var status = "Preview is off"

    var isPreviewing: Bool { session != nil }
    var isBusy: Bool { isCapturing || isTransitioning }
    var needsRecovery: Bool { unresolved }

    private nonisolated let worker = SerialWorker(label: "com.ananabanana.APPLEPIE.camera")
    private nonisolated let frameQueue = DispatchQueue(label: "com.ananabanana.APPLEPIE.video-frames")
    private var preview: Stream?
    private var unresolved = false
    private var stopRequested = false
    private var captureCancelled = false
    nonisolated let frameLatch = FrameCaptureLatch()
    private var pending: CheckedContinuation<Data, Error>?
    private var deadline: Task<Void, Never>?
    private var warmupTimer: Task<Void, Never>?
    private var captureSequence: UInt64 = 0
    private var activeSequence: UInt64?

    // The worker mutates the AVFoundation graph. SwiftUI can attach the immutable
    // session reference to its preview layer after startup has completed.
    private final class Stream: @unchecked Sendable {
        let session: AVCaptureSession
        let output: AVCaptureVideoDataOutput
        let deviceID: String
        let resolution: PixelDimensions?
        let startedAt = ContinuousClock.now

        init(session: AVCaptureSession, output: AVCaptureVideoDataOutput,
             deviceID: String, resolution: PixelDimensions?) {
            self.session = session
            self.output = output
            self.deviceID = deviceID
            self.resolution = resolution
        }

        func matches(_ deviceID: String, _ resolution: PixelDimensions?) -> Bool {
            self.deviceID == deviceID && self.resolution == resolution
        }
    }

    nonisolated static func describe(_ error: Error) -> String {
        let ns = error as NSError
        let reason = ns.localizedFailureReason.map { "; \($0)" } ?? ""
        return "\(ns.localizedDescription) [\(ns.domain):\(ns.code)]\(reason)"
    }

    nonisolated static func connectedDevices() -> [AVCaptureDevice] {
        AVCaptureDevice.DiscoverySession(
            deviceTypes: [.builtInWideAngleCamera, .external, .continuityCamera],
            mediaType: .video,
            position: .unspecified
        ).devices.sorted { $0.localizedName.localizedStandardCompare($1.localizedName) == .orderedAscending }
    }

    nonisolated static func resolutions(for device: AVCaptureDevice) -> [PixelDimensions] {
        let dimensions = device.formats.map { format in
            let size = CMVideoFormatDescriptionGetDimensions(format.formatDescription)
            return PixelDimensions(width: Int(size.width), height: Int(size.height))
        }
        return Array(Set(dimensions.filter(\.isReasonable))).sorted {
            let a = Int64($0.width) * Int64($0.height)
            let b = Int64($1.width) * Int64($1.height)
            return a == b ? $0.width < $1.width : a < b
        }
    }

    func startPreview(deviceID: String, resolution: PixelDimensions?) async throws {
        try checkAvailable()
        isTransitioning = true
        defer {
            isTransitioning = false
            stopRequested = false
        }
        try await prepareOperatorPreview(deviceID: deviceID, resolution: resolution)
    }

    private func openStream(deviceID: String, resolution: PixelDimensions?, budget: CaptureDeadline? = nil) async throws -> Stream {
        status = "Starting camera…"
        do {
            return try await worker.run { [self] in
                try budget?.check()
                return try makeStream(deviceID: deviceID, resolution: resolution, budget: budget)
            }
        } catch {
            if error is CameraQuiescenceError { unresolved = true }
            status = error.localizedDescription
            throw error
        }
    }

    private nonisolated func makeStream(deviceID: String, resolution: PixelDimensions?, budget: CaptureDeadline?) throws -> Stream {
        guard AVCaptureDevice.authorizationStatus(for: .video) == .authorized else {
            throw CameraCaptureError(message: "macOS Camera access has not been granted to A.P.P.L.E.P.I.E.")
        }
        guard let device = Self.connectedDevices().first(where: { $0.uniqueID == deviceID }) else {
            throw CameraCaptureError(message: "Assigned camera is disconnected")
        }
        let chosenResolution = resolution ?? Self.resolutions(for: device).last
        guard let chosenResolution, chosenResolution.isReasonable else {
            throw CameraCaptureError(message: "No supported video-preview resolution")
        }
        guard let format = device.formats.first(where: { format in
            let size = CMVideoFormatDescriptionGetDimensions(format.formatDescription)
            return Int(size.width) == chosenResolution.width && Int(size.height) == chosenResolution.height
        }) else {
            throw CameraCaptureError(message: "Selected resolution is no longer supported by this camera")
        }

        do { try device.lockForConfiguration() }
        catch { throw CameraCaptureError(message: "Cannot configure camera: \(Self.describe(error))") }
        device.activeFormat = format
        device.unlockForConfiguration()

        let captureSession = AVCaptureSession()
        captureSession.beginConfiguration()
        let input: AVCaptureDeviceInput
        do { input = try AVCaptureDeviceInput(device: device) }
        catch {
            captureSession.commitConfiguration()
            throw CameraCaptureError(message: "Cannot open camera input: \(Self.describe(error))")
        }
        guard captureSession.canAddInput(input) else {
            captureSession.commitConfiguration()
            throw CameraCaptureError(message: "Cannot connect camera input")
        }
        captureSession.addInput(input)
        // The preview and JPEG use the same video samples; no separate photo pipeline.
        let frames = AVCaptureVideoDataOutput()
        frames.alwaysDiscardsLateVideoFrames = true
        guard captureSession.canAddOutput(frames) else {
            captureSession.commitConfiguration()
            throw CameraCaptureError(message: "Cannot create webcam frame output")
        }
        captureSession.addOutput(frames)
        captureSession.commitConfiguration()
        try budget?.check()
        frames.setSampleBufferDelegate(self, queue: frameQueue)

        // Start only after an explicit UI or admitted capture action.
        captureSession.startRunning()
        let stream = Stream(session: captureSession, output: frames, deviceID: deviceID, resolution: resolution)
        let actual = CMVideoFormatDescriptionGetDimensions(device.activeFormat.formatDescription)
        guard captureSession.isRunning,
              Int(actual.width) == chosenResolution.width, Int(actual.height) == chosenResolution.height else {
            let message = captureSession.isRunning
                ? "macOS changed the webcam format; selected preview resolution is unavailable"
                : "Camera did not start"
            try stopAndDrain(stream)
            throw CameraCaptureError(message: message)
        }
        return stream
    }

    private nonisolated func stopAndDrain(_ stream: Stream) throws {
        stream.output.setSampleBufferDelegate(nil, queue: nil)
        stream.session.stopRunning()
        frameQueue.sync {}
        guard !stream.session.isRunning else { throw CameraQuiescenceError() }
    }

    private func closeStream(_ stream: Stream) async throws {
        status = "Stopping camera…"
        do {
            try await worker.run { [self] in try stopAndDrain(stream) }
            status = "Preview is off"
        } catch {
            unresolved = true
            status = error.localizedDescription
            throw error
        }
    }

    private func closePreview() async throws {
        guard let preview else { return }
        self.preview = nil
        session = nil
        try await closeStream(preview)
    }

    private func prepareOperatorPreview(deviceID: String, resolution: PixelDimensions?) async throws {
        if preview?.matches(deviceID, resolution) == true { return }
        try await closePreview()
        guard !stopRequested else { throw CameraCaptureError(message: "Preview cancelled") }
        let stream = try await openStream(deviceID: deviceID, resolution: resolution)
        if stopRequested {
            try await closeStream(stream)
            throw CameraCaptureError(message: "Preview cancelled")
        }
        preview = stream
        session = stream.session
        status = "Live preview"
    }

    func cancelCapture() {
        guard isCapturing else { return }
        captureCancelled = true
        if pending != nil {
            finish(.failure(CameraCaptureError(message: "Capture cancelled")))
        }
    }

    func stop() {
        if isBusy {
            stopRequested = true
            cancelCapture()
            return
        }
        guard preview != nil else { return }
        isTransitioning = true
        Task {
            defer {
                isTransitioning = false
                stopRequested = false
            }
            // closeStream publishes any cleanup failure and quarantines the channel.
            try? await closePreview()
        }
    }

    private func checkAvailable() throws {
        guard !unresolved else { throw CameraQuiescenceError() }
        guard !isBusy else { throw CameraCaptureError(message: "The camera is busy") }
    }

    func capture(deviceID: String, resolution: PixelDimensions?, budget: CaptureDeadline? = nil) async throws -> Data {
        try checkAvailable()
        isCapturing = true
        defer {
            isCapturing = false
            stopRequested = false
            captureCancelled = false
        }

        var ownedStream: Stream?
        let result: Result<Data, Error>
        do {
            try budget?.check()
            if let budget {
                if let preview {
                    guard preview.matches(deviceID, resolution) else {
                        throw CameraCaptureError(message: "The operator preview uses a different camera configuration")
                    }
                } else {
                    ownedStream = try await openStream(deviceID: deviceID, resolution: resolution, budget: budget)
                }
            } else {
                try await prepareOperatorPreview(deviceID: deviceID, resolution: resolution)
            }
            guard !captureCancelled, let stream = ownedStream ?? preview else {
                throw CameraCaptureError(message: "Capture cancelled")
            }
            let frameBudget = budget ?? CaptureDeadline(timeout: .seconds(CaptureProtocol.captureTimeout))
            result = .success(try await captureFrame(startedAt: stream.startedAt, budget: frameBudget))
        } catch {
            result = .failure(error)
        }

        if let ownedStream {
            try await closeStream(ownedStream)
        } else {
            // A callback may already be encoding the frame when a request times out.
            try await worker.run { [self] in frameQueue.sync {} }
        }
        if stopRequested { try await closePreview() }
        let bytes = try result.get()
        guard !captureCancelled else { throw CameraCaptureError(message: "Capture cancelled") }
        try budget?.check()
        return bytes
    }

    private func captureFrame(startedAt: ContinuousClock.Instant, budget: CaptureDeadline) async throws -> Data {
        // A newly started webcam needs a moment for auto-exposure.
        let age = startedAt.duration(to: .now)
        let warmup = max(.zero, .milliseconds(1500) - age)
        let timeLeft = budget.remaining
        guard timeLeft > warmup else { throw CaptureDeadline.Expired() }
        let frameDeadline = ContinuousClock.now.advanced(by: timeLeft)
        status = "● CAPTURING PREVIEW FRAME"
        captureSequence &+= 1
        let sequence = captureSequence
        activeSequence = sequence
        return try await withCheckedThrowingContinuation { continuation in
            pending = continuation
            deadline = Task { @MainActor [weak self] in
                do { try await Task.sleep(until: frameDeadline, clock: .continuous) }
                catch { return }
                self?.finish(.failure(CaptureDeadline.Expired()))
            }
            if warmup > .zero {
                warmupTimer = Task { @MainActor [weak self] in
                    do { try await Task.sleep(until: startedAt.advanced(by: .milliseconds(1500)), clock: .continuous) }
                    catch { return }
                    guard let self, self.pending != nil, self.activeSequence == sequence else { return }
                    self.frameLatch.arm(request: sequence, deadline: budget)
                }
            } else {
                frameLatch.arm(request: sequence, deadline: budget)
            }
        }
    }

    nonisolated func captureOutput(_ output: AVCaptureOutput, didOutput sampleBuffer: CMSampleBuffer, from connection: AVCaptureConnection) {
        guard let sequence = frameLatch.consume() else { return }
        let jpeg: Data?
        if let pixelBuffer = CMSampleBufferGetImageBuffer(sampleBuffer) {
            let image = CIImage(cvPixelBuffer: pixelBuffer)
            jpeg = CIContext().jpegRepresentation(
                of: image, colorSpace: CGColorSpaceCreateDeviceRGB(),
                options: [:]
            )
        } else {
            jpeg = nil
        }
        Task { @MainActor [weak self] in
            guard self?.activeSequence == sequence else { return }
            if let jpeg { self?.finish(.success(jpeg)) }
            else { self?.finish(.failure(CameraCaptureError(message: "Live video frame could not be encoded as JPEG"))) }
        }
    }

    private func finish(_ result: Result<Data, Error>) {
        guard let pending else { return }
        self.pending = nil
        activeSequence = nil
        frameLatch.reset()
        warmupTimer?.cancel()
        warmupTimer = nil
        deadline?.cancel()
        deadline = nil
        switch result {
        case .success:
            status = "Preview frame saved as JPEG"
        case .failure(let error):
            status = "Capture failed: \(error.localizedDescription)"
        }
        pending.resume(with: result)
    }
}

final class PreviewNSView: NSView {
    let previewLayer = AVCaptureVideoPreviewLayer()

    override init(frame frameRect: NSRect) {
        super.init(frame: frameRect)
        wantsLayer = true
        layer?.backgroundColor = NSColor.black.cgColor
        previewLayer.videoGravity = .resizeAspect
        layer?.addSublayer(previewLayer)
    }

    required init?(coder: NSCoder) { fatalError("init(coder:) is not supported") }

    override func layout() {
        super.layout()
        previewLayer.frame = bounds
    }
}

struct CameraPreview: NSViewRepresentable {
    let session: AVCaptureSession?

    func makeNSView(context: Context) -> PreviewNSView { PreviewNSView(frame: .zero) }
    func updateNSView(_ view: PreviewNSView, context: Context) {
        view.previewLayer.session = session
    }
}
