import AppKit
import AVFoundation
import Foundation
import ApplePieCore

@MainActor
final class LabModel: ObservableObject {
    @Published private(set) var configuration: AppConfiguration
    @Published private(set) var devices: [AVCaptureDevice] = []
    @Published private(set) var cameraAuthorization: AVAuthorizationStatus
    @Published private(set) var notice = "Camera access is idle"
    @Published private(set) var lastCaptures: [CameraRole: CaptureArtifact] = [:]
    @Published private(set) var captureHistory: [CaptureHistoryEntry] = []
    @Published private(set) var leaseHistory: [LeaseHistoryEntry] = []
    @Published private(set) var leaseHistoryWarning: String?
    private var savedLeaseIDs: [UUID] = []
    private var savingLeaseHistory = false
    private let leaseHistoryWorker = SerialWorker(label: "com.ananabanana.APPLEPIE.lease-history")
    private var leaseHistoryStore: LeaseHistoryStore?
    @Published private(set) var historyWarning: String?
    @Published private(set) var activeCapture: CameraRole?
    @Published private(set) var leaseStatus: OperatorLeaseStatus?
    @Published private(set) var changingAuthorization = false
    @Published private(set) var socketStatus = "Socket server not started"

    let boardChannel = CameraChannel()
    let monitorChannel = CameraChannel()

    private let settingsStore: ConfigurationStore?
    private let fileStore: CaptureFileStore?
    private let historyStore: CaptureHistoryStore?
    private let storageWorker = SerialWorker(label: "com.ananabanana.APPLEPIE.capture-storage")
    // A stalled history lookup must also leave the capture writer free.
    private let metadataWorker = SerialWorker(label: "com.ananabanana.APPLEPIE.capture-metadata")
    private var socket: LocalCaptureSocket?
    private var leaseUpdates: Task<Void, Never>?
    private var deviceObservers: [NSObjectProtocol] = []

    private let preview: Bool

    init(preview: Bool = false) {
        self.preview = preview
        if preview {
            settingsStore = nil
            fileStore = nil
            historyStore = nil
            configuration = AppConfiguration()
            cameraAuthorization = .notDetermined
            notice = "UI preview · no camera or broker connection"
            return
        }
        var migrationFailure: String?
        do { try AppDataMigration.migrateIfNeeded() }
        catch { migrationFailure = error.localizedDescription }
        settingsStore = try? ConfigurationStore.defaultStore()
        fileStore = try? CaptureFileStore.defaultStore()
        historyStore = try? CaptureHistoryStore.defaultStore()
        do {
            let saved = try settingsStore?.load() ?? AppConfiguration()
            let selected = saved.usingSharedCameraSelections()
            configuration = selected
            if selected != saved {
                notice = "Reselect any cameras previously set to Local only"
            }
        } catch {
            configuration = AppConfiguration() // Corrupt settings must never grant automation.
            notice = "Could not load settings: \(error.localizedDescription). Automation is disabled."
        }
        if let historyStore {
            do { captureHistory = try historyStore.load() }
            catch { historyWarning = "Could not read existing capture history: \(error.localizedDescription)" }
        } else {
            historyWarning = "Capture history storage is unavailable"
        }
        do {
            let store = try LeaseHistoryStore.defaultStore()
            let loaded = try store.load()
            leaseHistory = loaded
            savedLeaseIDs = loaded.map(\.id)
            leaseHistoryStore = store
        } catch {
            leaseHistoryWarning = "Checkout history could not be loaded: \(error.localizedDescription)"
        }
        cameraAuthorization = AVCaptureDevice.authorizationStatus(for: .video)
        refreshDevices()
        startSocket()
        if let migrationFailure {
            notice = "Previous camera settings or history could not be migrated: \(migrationFailure)"
        }
        for notification in [AVCaptureDevice.wasConnectedNotification, AVCaptureDevice.wasDisconnectedNotification] {
            deviceObservers.append(NotificationCenter.default.addObserver(
                forName: notification, object: nil, queue: .main
            ) { [weak self] _ in
                Task { @MainActor [weak self] in self?.refreshDevices() }
            })
        }
    }

    deinit { leaseUpdates?.cancel() }

    func channel(for role: CameraRole) -> CameraChannel {
        role == .board ? boardChannel : monitorChannel
    }

    func refreshDevices() {
        guard !preview else { return }
        cameraAuthorization = AVCaptureDevice.authorizationStatus(for: .video)
        devices = CameraChannel.connectedDevices()
        let inventory = DeviceInventory(deviceIDs: Set(devices.map(\.uniqueID)))
        for role in CameraRole.allCases {
            if inventory.status(for: role, configuration: configuration) == .disconnected {
                channel(for: role).stop()
            }
        }
    }

    func isConnected(_ role: CameraRole) -> Bool {
        DeviceInventory(deviceIDs: Set(devices.map(\.uniqueID)))
            .status(for: role, configuration: configuration) == .available
    }

    func selectableDevices(for role: CameraRole) -> [AVCaptureDevice] {
        let inventory = DeviceInventory(deviceIDs: Set(devices.map(\.uniqueID)))
        let eligible = inventory.selectableDeviceIDs(for: role, configuration: configuration)
        return devices.filter { eligible.contains($0.uniqueID) }
    }

    func askForCameraPermission() {
        guard !preview else { return }
        Task {
            let granted = await AVCaptureDevice.requestAccess(for: .video)
            cameraAuthorization = AVCaptureDevice.authorizationStatus(for: .video)
            notice = granted ? "macOS Camera access granted to A.P.P.L.E.P.I.E." : "Camera access denied. See System Settings → Privacy & Security → Camera."
            refreshDevices()
        }
    }

    func assignDevice(_ deviceID: String?, to role: CameraRole) {
        guard configuration.mapping(for: role).deviceID != deviceID else { return }
        if let deviceID {
            guard !boardChannel.isBusy, !monitorChannel.isBusy,
                  selectableDevices(for: role).contains(where: { $0.uniqueID == deviceID && $0.isConnected }) else { return }
        }
        do {
            let inventory = DeviceInventory(deviceIDs: Set(devices.map(\.uniqueID)))
            let updated = try inventory.assigning(deviceID, to: role, in: configuration)
            guard let settingsStore else { throw CameraCaptureError(message: "Settings storage is unavailable") }
            try settingsStore.save(updated)
            configuration = updated
            channel(for: role).stop()
            notice = deviceID == nil ? "\(role.title) camera disabled" : "\(role.title) camera selected"
        } catch {
            notice = "Cannot assign camera: \(error.localizedDescription)"
        }
    }

    func startPreview(_ role: CameraRole) {
        Task {
            guard let id = configuration.mapping(for: role).deviceID else {
                notice = "Assign a camera first"
                return
            }
            do {
                try await channel(for: role).startPreview(deviceID: id)
                notice = "Live preview started for \(role.title) (local display only)"
            } catch {
                notice = error.localizedDescription
            }
        }
    }

    func stopPreview(_ role: CameraRole) {
        let channel = channel(for: role)
        guard channel.isPreviewing, !channel.isBusy else { return }
        channel.stop()
    }

    func canTakeManualPhoto(_ role: CameraRole) -> Bool {
        cameraAuthorization == .authorized && isConnected(role) && activeCapture == nil
    }

    func takeManualPhoto(_ role: CameraRole) {
        Task {
            let channel = channel(for: role)
            guard canTakeManualPhoto(role), !channel.isBusy, !channel.needsRecovery else { return }
            do {
                let artifact = try await performCapture(role)
                lastCaptures[role] = artifact
                notice = "Manual \(role.rawValue) photo saved: \(artifact.dimensions.label), \(artifact.byteCount) bytes"
            } catch {
                notice = "Manual capture failed: \(error.localizedDescription)"
            }
        }
    }

    func setCheckoutAuthorization(_ authorized: Bool) {
        guard let socket, !changingAuthorization else { return }
        changingAuthorization = true
        Task {
            if authorized {
                await socket.leases.authorize()
            } else {
                await socket.leases.revoke()
            }
            leaseStatus = await socket.leases.operatorStatus()
            changingAuthorization = false
        }
    }

    func reviewRecovery(_ attempt: UUID, action: String, notes: String) {
        guard let socket, !changingAuthorization else { return }
        changingAuthorization = true
        Task {
            do {
                switch action {
                case "approve": try await socket.leases.approveRecovery(attemptID: attempt, drain: notes)
                case "complete": try await socket.leases.completeRecovery(attemptID: attempt, review: notes)
                default: try await socket.leases.rejectRecovery(attemptID: attempt, reason: notes)
                }
                notice = "Recovery decision recorded"
            } catch {
                notice = "Recovery unchanged: \(error.localizedDescription)"
            }
            leaseStatus = await socket.leases.operatorStatus()
            changingAuthorization = false
        }
    }

    private func performAutomatedRequest(_ request: CaptureRequest, budget: CaptureDeadline) async throws -> CaptureResponse {
        notice = "PGC session \(request.session) requested \(request.camera.rawValue); checking authorization"
        if let denied = AutomationDenial.forMapping(configuration.mapping(for: request.camera)) {
            notice = "Automation DENIED for \(request.camera.rawValue) / \(request.session): \(denied.rawValue)"
            return .failure(denied.rawValue, "A.P.P.L.E.P.I.E. has not enabled automated capture of \(request.camera.rawValue)", camera: request.camera)
        }
        guard cameraAuthorization == .authorized,
              AVCaptureDevice.authorizationStatus(for: .video) == .authorized else {
            return .failure("camera_permission_denied", "macOS Camera permission is not authorized", camera: request.camera)
        }
        guard isConnected(request.camera) else {
            return .failure("camera_disconnected", "Assigned camera is not connected", camera: request.camera)
        }
        guard activeCapture == nil else {
            return .failure("capture_busy", "Another still capture is already underway", camera: request.camera)
        }
        notice = "● AUTOMATED CAPTURE REQUESTED: \(request.camera.rawValue)"
        do {
            let artifact = try await performCapture(
                request.camera, origin: .pgc, session: request.session, thread: request.thread, budget: budget
            )
            lastCaptures[request.camera] = artifact
            notice = "● Automated \(request.camera.rawValue) photo saved; available to authorized local client"
            return artifact.response
        } catch let error as CameraQuiescenceError {
            notice = error.localizedDescription
            throw error
        } catch {
            notice = "Automated capture failed: \(error.localizedDescription)"
            return .failure("capture_failed", error.localizedDescription, camera: request.camera)
        }
    }

    private func performCapture(
        _ role: CameraRole, origin: CaptureOrigin = .manual, session: String? = nil,
        thread: LeaseDisplay? = nil, budget: CaptureDeadline? = nil
    ) async throws -> CaptureArtifact {
        guard activeCapture == nil else { throw CameraCaptureError(message: "Another capture is already in progress") }
        guard cameraAuthorization == .authorized,
              AVCaptureDevice.authorizationStatus(for: .video) == .authorized else {
            throw CameraCaptureError(message: "macOS Camera access is not authorized")
        }
        guard let mappingID = configuration.mapping(for: role).deviceID,
              isConnected(role) else {
            throw CameraCaptureError(message: "Assigned camera is missing or disconnected")
        }
        guard let fileStore else { throw CameraCaptureError(message: "Capture storage is unavailable") }
        activeCapture = role
        notice = "● CAPTURING \(role.rawValue.uppercased())"
        defer { activeCapture = nil }
        let channel = channel(for: role)
        let bytes = try await channel.capture(deviceID: mappingID, budget: budget)
        notice = "Saving \(role.rawValue) photo…"
        let (artifact, record, warning) = try await storageWorker.run { [historyStore] in
            try budget?.check()
            let artifact = try fileStore.saveJPEG(bytes, role: role)
            let record = CaptureHistoryEntry(artifact: artifact, origin: origin, session: session, thread: thread)
            let warning: String?
            do {
                guard let historyStore else { throw CameraCaptureError(message: "Capture history storage is unavailable") }
                try historyStore.append(record)
                warning = nil
            } catch {
                warning = "Photo saved but history could not be persisted: \(error.localizedDescription)"
            }
            // Retire old JPEGs after recording the newly saved capture.
            try? fileStore.purgeOlderThan(Date().addingTimeInterval(-10 * 60))
            return (artifact, record, warning)
        }
        captureHistory.insert(record, at: 0)
        historyWarning = warning
        return artifact
    }

    func reveal(_ role: CameraRole) {
        guard let artifact = lastCaptures[role] else { return }
        Task { await revealJPEG(at: artifact.filename) }
    }

    func isJPEGAvailable(at path: String) async -> Bool {
        (try? await metadataWorker.run { FileManager.default.fileExists(atPath: path) }) ?? false
    }

    func historyJPEG(at path: String) async -> HistoryJPEG {
        (try? await metadataWorker.run { HistoryJPEG.load(at: URL(fileURLWithPath: path)) }) ?? .expired
    }

    @discardableResult
    func revealJPEG(at path: String) async -> Bool {
        guard await isJPEGAvailable(at: path) else {
            notice = "This capture JPEG is no longer available"
            return false
        }
        NSWorkspace.shared.activateFileViewerSelecting([URL(fileURLWithPath: path)])
        return true
    }

    private func updateLeaseHistory(_ live: [LeaseHistoryEntry]) {
        let ids = Set(live.map(\.id))
        let combined = Array((live + leaseHistory.filter { !ids.contains($0.id) }).prefix(500))
        if combined != leaseHistory { leaseHistory = combined }
        guard let leaseHistoryStore, !savingLeaseHistory, combined.map(\.id) != savedLeaseIDs else { return }
        savingLeaseHistory = true
        Task {
            defer { savingLeaseHistory = false }
            do {
                try await leaseHistoryWorker.run { try leaseHistoryStore.save(combined) }
                savedLeaseIDs = combined.map(\.id)
                leaseHistoryWarning = nil
            } catch {
                leaseHistoryWarning = "Checkout history could not be saved: \(error.localizedDescription)"
            }
        }
    }

    private func startSocket() {
        do {
            let url = try LocalCaptureSocket.defaultSocketURL()
            let server = LocalCaptureSocket(socketURL: url) { [weak self] request, budget in
                guard let self else { return .failure("app_unavailable", "A.P.P.L.E.P.I.E. is shutting down") }
                return try await self.performAutomatedRequest(request, budget: budget)
            }
            try server.start()
            socket = server
            leaseUpdates = Task { [weak self, leases = server.leases] in
                while !Task.isCancelled {
                    let status = await leases.operatorStatus()
                    guard self != nil else { return }
                    if self?.changingAuthorization == false { self?.leaseStatus = status }
                    self?.updateLeaseHistory(status.history)
                    do { try await Task.sleep(for: .seconds(1)) }
                    catch { return }
                }
            }
            socketStatus = "LOCAL SOCKET LISTENING · \(url.path) · user-only"
        } catch {
            socketStatus = "LOCAL SOCKET UNAVAILABLE: \(error.localizedDescription)"
        }
    }
}
