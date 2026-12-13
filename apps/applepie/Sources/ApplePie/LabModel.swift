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
    @Published private(set) var brokerHistory: [BrokerHistoryEvent] = []
    @Published private(set) var brokerHistoryWarning: String? = "Loading broker activity…"
    private var historyCursor: Int64 = 0
    private var historyIDs = Set<UUID>()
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
    private let broker = HeadlessBrokerClient()
    private var socket: LocalCaptureSocket?
    private var leaseUpdates: Task<Void, Never>?
    private var deviceObservers: [NSObjectProtocol] = []

    private let preview: Bool
    var isPreview: Bool { preview }

    init(preview: Bool = false) {
        self.preview = preview
        if preview {
            settingsStore = nil
            fileStore = nil
            historyStore = nil
            configuration = AppConfiguration()
            cameraAuthorization = .notDetermined
            notice = "UI preview · no camera or broker connection"
            brokerHistoryWarning = nil
            brokerHistory = HistoryPreview.events
            leaseHistory = HistoryPreview.leases
            captureHistory = HistoryPreview.photos
            if CommandLine.arguments.contains("--history-warning") {
                brokerHistoryWarning = "Mock: history unavailable; showing last loaded activity."
            }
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
            let legacy = CaptureHistoryStore(fileURL: historyStore.fileURL.deletingLastPathComponent()
                .deletingLastPathComponent().appendingPathComponent(AppIdentity.legacySupportDirectoryName)
                .appendingPathComponent("capture-history.jsonl"))
            var seen = Set<UUID>()
            var loaded: [CaptureHistoryEntry] = []
            for source in [historyStore, legacy] {
                do { loaded += try source.load().filter { seen.insert($0.id).inserted } }
                catch { historyWarning = "Some existing capture history could not be read; original files preserved." }
            }
            captureHistory = loaded.sorted { $0.capturedAt > $1.capturedAt }
        } else {
            historyWarning = "Capture history storage is unavailable"
        }
        do {
            let store = try LeaseHistoryStore.defaultStore()
            let legacy = LeaseHistoryStore(fileURL: store.fileURL.deletingLastPathComponent()
                .deletingLastPathComponent().appendingPathComponent(AppIdentity.legacySupportDirectoryName)
                .appendingPathComponent("lease-history.json"))
            var seen = Set<UUID>()
            var loaded: [LeaseHistoryEntry] = []
            for source in [store, legacy] {
                do {
                    loaded += try source.load().filter { seen.insert($0.id).inserted }
                } catch {
                    leaseHistoryWarning = "Some legacy checkout history could not be read; original files preserved."
                }
            }
            leaseHistory = loaded
        } catch {
            leaseHistoryWarning = "Checkout history storage is unavailable."
        }
        cameraAuthorization = AVCaptureDevice.authorizationStatus(for: .video)
        refreshDevices()
        startSocket()
        startBrokerUpdates()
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
        guard !changingAuthorization else { return }
        changingAuthorization = true
        Task {
            do {
                try await broker.setAuthorization(authorized)
                leaseStatus = try await broker.operatorStatus()
            } catch {
                leaseStatus = nil
                notice = "Headless broker unavailable or authorization rejected"
            }
            changingAuthorization = false
        }
    }

    private func performAutomatedRequest(_ request: CaptureRequest, budget: CaptureDeadline) async throws -> CaptureResponse {
        notice = "Lab client \(request.session) requested \(request.camera.rawValue); checking authorization"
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
                request.camera, origin: request.thread?.provider == "codex" ? .codex :
                    (request.thread?.provider == "pgc" ? .pgc : .agent), session: request.session, thread: request.thread, budget: budget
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
        if let warning { historyWarning = warning }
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

    private func refreshHistory() async {
        do {
            // Keep the poll bounded; subsequent polls continue catch-up.
            for _ in 0..<4 {
                let page = try await broker.historyPage(after: historyCursor)
                guard !Task.isCancelled else { return }
                let new = page.events.filter { historyIDs.insert($0.id).inserted }
                let visible = new.filter(\.isVisible)
                if !visible.isEmpty { brokerHistory.append(contentsOf: visible) }
                historyCursor = page.nextCursor
                brokerHistoryWarning = page.hasMore ? "Loading broker activity…" : nil
                if !page.hasMore { break }
            }
        } catch {
            brokerHistoryWarning = "Broker history unavailable; showing previously loaded activity. Check service and journal."
        }
    }

    private func startSocket() {
        do {
            let url = try LocalCaptureSocket.defaultSocketURL()
            let server = LocalCaptureSocket(socketURL: url, broker: broker) { [weak self] request, budget in
                guard let self else { return .failure("app_unavailable", "A.P.P.L.E.P.I.E. is shutting down") }
                return try await self.performAutomatedRequest(request, budget: budget)
            }
            try server.start()
            socket = server
            socketStatus = "LOCAL SOCKET LISTENING · \(url.path) · user-only"
        } catch {
            socketStatus = "LOCAL SOCKET UNAVAILABLE: \(error.localizedDescription)"
        }
    }
    private func startBrokerUpdates() {
        leaseUpdates = Task { [weak self, broker] in
            while !Task.isCancelled {
                let status = try? await broker.operatorStatus()
                guard let self else { return }
                if !self.changingAuthorization { self.leaseStatus = status }
                await self.refreshHistory()
                do { try await Task.sleep(for: .seconds(1)) }
                catch { return }
            }
        }
    }

}
