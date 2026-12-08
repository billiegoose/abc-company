import AppKit
import AVFoundation
import SwiftUI
import ApplePieCore

@main
struct APPLEPIEApp: App {
    @StateObject private var lab = LabModel(preview: CommandLine.arguments.contains("--ui-preview"))

    var body: some Scene {
        WindowGroup(AppIdentity.fullName) {
            Workbench(lab: lab)
                .frame(minWidth: 760, minHeight: 640)
        }
        .defaultSize(width: 860, height: 740)
        .commands {
            CameraCommands(lab: lab, board: lab.boardChannel, monitor: lab.monitorChannel)
        }
    }
}

private struct CameraCommands: Commands {
    @ObservedObject var lab: LabModel
    @ObservedObject var board: CameraChannel
    @ObservedObject var monitor: CameraChannel

    var body: some Commands {
        CommandMenu("Camera") {
            capture(.board, channel: board)
            capture(.monitor, channel: monitor)
        }
    }

    private func capture(_ role: CameraRole, channel: CameraChannel) -> some View {
        Button(role == .board ? "Save Board JPEG" : "Save Monitor JPEG") {
            lab.takeManualPhoto(role)
        }
        .disabled(!lab.canTakeManualPhoto(role) || channel.isBusy || channel.needsRecovery)
    }
}

struct Workbench: View {
    @ObservedObject var lab: LabModel
    @Environment(\.scenePhase) private var scenePhase
    @Environment(\.colorScheme) private var colorScheme
    @State private var showConnection = false

    var body: some View {
        windowGlass
            .onChange(of: scenePhase) { _, phase in
                if phase == .active { lab.refreshDevices() }
            }
    }

    @ViewBuilder private var windowGlass: some View {
        if #available(macOS 15, *) {
            content.containerBackground(for: .window) { glass }
                .toolbarBackgroundVisibility(.hidden, for: .windowToolbar)
        } else {
            content.background { glass.ignoresSafeArea() }
                .toolbarBackground(.regularMaterial, for: .windowToolbar)
        }
    }

    private var glass: some View {
        Rectangle().fill(.regularMaterial)
            .overlay(Color(white: colorScheme == .dark ? 0.12 : 0.96).opacity(0.35))
            .accessibilityHidden(true)
    }

    private var content: some View {
        VStack(spacing: 0) {
            if lab.cameraAuthorization != .authorized { PermissionBanner(lab: lab) }
            LeaseBar(lab: lab)
            separator
            HSplitView {
                VStack(spacing: 12) {
                    InstrumentPanel(role: .board, lab: lab, channel: lab.boardChannel, otherChannel: lab.monitorChannel)
                    InstrumentPanel(role: .monitor, lab: lab, channel: lab.monitorChannel, otherChannel: lab.boardChannel)
                }
                .padding(12)
                .frame(minWidth: 340, maxWidth: .infinity, maxHeight: .infinity)
                .anchorPreference(key: CameraPaneBounds.self, value: .bounds) { $0 }
                CaptureHistoryPanel(lab: lab)
                    .frame(minWidth: 300, idealWidth: 330, maxWidth: 460, maxHeight: .infinity)
            }
            .overlayPreferenceValue(CameraPaneBounds.self) { cameraBounds in
                GeometryReader { geometry in
                    if let cameraBounds {
                        Rectangle().fill(separatorColor)
                            .frame(width: 1)
                            .offset(x: geometry[cameraBounds].maxX)
                    }
                }
                .allowsHitTesting(false)
                .accessibilityHidden(true)
            }
            separator
            HStack {
                Text(lab.notice).lineLimit(2).help(lab.notice).textSelection(.enabled)
                Spacer(minLength: 8)
                Button("Refresh devices", systemImage: "arrow.clockwise") { lab.refreshDevices() }
                    .labelStyle(.iconOnly).help("Refresh cameras and macOS permission")
                Button("Connection details", systemImage: "network") { showConnection.toggle() }
                    .labelStyle(.iconOnly).help("Local socket details")
                    .popover(isPresented: $showConnection) {
                        Text(lab.socketStatus).textSelection(.enabled).padding().frame(width: 360)
                    }
            }
            .font(.caption).foregroundStyle(.secondary).padding(.horizontal, 12).padding(.vertical, 8)
        }
        .controlSize(.large)
    }

    private var separatorColor: Color {
        Color(white: colorScheme == .dark ? 0.23 : 0.80)
    }

    private var separator: some View {
        Rectangle().fill(separatorColor).frame(height: 1)
            .accessibilityHidden(true)
    }
}

private struct CameraPaneBounds: PreferenceKey {
    static let defaultValue: Anchor<CGRect>? = nil

    static func reduce(value: inout Anchor<CGRect>?, nextValue: () -> Anchor<CGRect>?) {
        value = nextValue() ?? value
    }
}

private struct PermissionBanner: View {
    @ObservedObject var lab: LabModel
    var body: some View {
        HStack(spacing: 14) {
            Image(systemName: "camera.badge.ellipsis").font(.system(size: 30))
            VStack(alignment: .leading, spacing: 4) {
                Text("Camera access needed").font(.headline)
                Text(lab.cameraAuthorization == .restricted
                     ? "Camera access is restricted by macOS. FPGA checkout remains available."
                     : "Allow A.P.P.L.E.P.I.E. to use your cameras. FPGA checkout remains available.")
                    .font(.callout)
            }
            Spacer()
            if lab.cameraAuthorization == .notDetermined {
                Button("Allow Camera…") { lab.askForCameraPermission() }.buttonStyle(.borderedProminent)
            } else {
                Button("Privacy Settings…") {
                    NSWorkspace.shared.open(URL(string: "x-apple.systempreferences:com.apple.preference.security?Privacy_Camera")!)
                }
            }
        }
        .padding(18).frame(maxWidth: .infinity, alignment: .leading)
        .background(Color.primary.opacity(0.07))
        .accessibilityElement(children: .contain)
    }
}

private struct InstrumentPanel: View {
    let role: CameraRole
    @ObservedObject var lab: LabModel
    @ObservedObject var channel: CameraChannel
    @ObservedObject var otherChannel: CameraChannel

    var body: some View {
        VStack(spacing: 0) {
            HStack(spacing: 10) {
                Label(role == .board ? "Board" : "Monitor", systemImage: role == .board ? "cpu" : "display")
                    .font(.headline)
                Spacer()
                if channel.isCapturing {
                    Label("Capturing", systemImage: "record.circle.fill").foregroundStyle(.red)
                } else if channel.isBusy {
                    ProgressView().controlSize(.small).accessibilityLabel("Camera busy")
                }
                if !channel.isBusy, let capture = lab.lastCaptures[role] {
                    Button("Reveal latest JPEG", systemImage: "folder") { lab.reveal(role) }
                        .labelStyle(.iconOnly).help("Latest: \(capture.dimensions.label) · \(capture.byteCount) bytes")
                }
                cameraPicker
            }
            .padding(.horizontal, 10).padding(.vertical, 8)
            ZStack(alignment: .topTrailing) {
                CameraPreview(session: channel.session).allowsHitTesting(false)
                if channel.isPreviewing {
                    Button("Stop local preview", systemImage: "pause.fill") { lab.stopPreview(role) }
                        .labelStyle(.iconOnly).buttonStyle(.plain)
                        .frame(width: 36, height: 36).background(.black.opacity(0.7), in: Circle())
                        .foregroundStyle(.white)
                        .padding(10).help("Stop local preview")
                        .disabled(channel.isBusy)
                } else if channel.needsRecovery {
                    previewOverlay(channel.status, icon: "exclamationmark.triangle")
                } else if lab.cameraAuthorization == .authorized && lab.isConnected(role) {
                    Button { lab.startPreview(role) } label: {
                        previewOverlay(channel.isBusy ? channel.status : "Preview is off", icon: "play.fill")
                            .contentShape(Rectangle())
                    }
                    .buttonStyle(.plain)
                    .accessibilityLabel("Start local preview")
                    .help("Start local preview")
                    .disabled(channel.isBusy)
                } else {
                    previewOverlay(unavailableMessage, icon: "video.slash")
                }
            }
            .frame(maxWidth: .infinity, maxHeight: .infinity)
            .background(.black)
        }
        .background(Color.primary.opacity(0.06), in: RoundedRectangle(cornerRadius: 10))
        .clipShape(RoundedRectangle(cornerRadius: 10))
        .overlay(RoundedRectangle(cornerRadius: 10).stroke(.quaternary))
    }

    private func previewOverlay(_ title: String, icon: String) -> some View {
        VStack(spacing: 8) {
            Image(systemName: icon)
                .font(.title2)
                .frame(width: 44, height: 44)
                .background(.white.opacity(0.12), in: Circle())
                .accessibilityHidden(true)
            Text(title).font(.callout).multilineTextAlignment(.center).padding(.horizontal, 10)
        }
        .foregroundStyle(.white.opacity(0.85))
        .frame(maxWidth: .infinity, maxHeight: .infinity)
    }

    private var unavailableMessage: String {
        if lab.cameraAuthorization != .authorized { return "Camera access needed" }
        return lab.configuration.mapping(for: role).deviceID == nil ? "No camera selected" : "Camera disconnected"
    }

    private var cameraPicker: some View {
        let choices = lab.selectableDevices(for: role)
        let assignedID = lab.configuration.mapping(for: role).deviceID
        let selection = choices.first { $0.uniqueID == assignedID }
        let title = selection?.localizedName ?? "Disabled"
        return Menu {
            Button { lab.assignDevice(nil, to: role) } label: {
                cameraOption("Disabled", selected: selection == nil)
            }
            ForEach(choices, id: \.uniqueID) { device in
                let duplicate = choices.contains { $0.uniqueID != device.uniqueID && $0.localizedName == device.localizedName }
                let name = duplicate ? "\(device.localizedName) [\(device.uniqueID.suffix(8))]" : device.localizedName
                Button { lab.assignDevice(device.uniqueID, to: role) } label: {
                    cameraOption(name, selected: device.uniqueID == assignedID)
                }
                .disabled(channel.isBusy || otherChannel.isBusy)
            }
        } label: {
            Text(title).lineLimit(1)
        }
        .menuStyle(.borderedButton)
        .frame(maxWidth: 185, alignment: .trailing)
        .accessibilityLabel("Camera for \(role.title)")
        .accessibilityValue(title)
        .help("Select a camera for local use and lease photos, or choose Disabled.")
    }

    @ViewBuilder private func cameraOption(_ name: String, selected: Bool) -> some View {
        if selected {
            Label(name, systemImage: "checkmark")
        } else {
            Text(name)
        }
    }

}

private struct LeaseBar: View {
    @ObservedObject var lab: LabModel
    @State private var showDetails = false
    @State private var recoveryNotes = ""

    var body: some View {
        HStack(spacing: 12) {
            Image(systemName: "lock.shield").font(.title2).foregroundStyle(.secondary)
            VStack(alignment: .leading, spacing: 3) {
                Text(stateLabel).font(.headline)
                    .foregroundStyle(lab.leaseStatus?.reconciliationRequired == true || lab.leaseStatus?.draining == true ? Color.orange : Color.primary)
                if let owner = lab.leaseStatus?.owner {
                    Text(owner.displayName).lineLimit(1).help(owner.threadID)
                } else {
                    Text("FPGA + cameras").font(.caption).foregroundStyle(.secondary)
                }
            }
            Spacer()
            if let status = lab.leaseStatus {
                if !status.waiters.isEmpty {
                    Text("\(status.waiters.count) waiting").font(.caption).foregroundStyle(.secondary)
                }
                if status.operationActive { Label("Busy", systemImage: "bolt.fill").font(.caption) }
                Button("Lease details", systemImage: "info.circle") { showDetails.toggle() }
                    .labelStyle(.iconOnly).help("Owner, FIFO queue and authorization expiry")
                    .popover(isPresented: $showDetails) { details(status).padding(18).frame(width: 380) }
                if status.authorized {
                    Button("Revoke") { lab.setCheckoutAuthorization(false) }
                        .disabled(lab.changingAuthorization)
                } else {
                    Button("Authorize Checkout") { lab.setCheckoutAuthorization(true) }
                        .buttonStyle(.borderedProminent)
                        .disabled(lab.changingAuthorization || status.reconciliationRequired)
                }
            }
        }
        .padding(12)
    }

    private var stateLabel: String {
        guard let status = lab.leaseStatus else { return "Broker unavailable" }
        if status.reconciliationRequired { return "Hardware quarantined" }
        if status.draining { return "Draining current operation" }
        if !status.authorized { return "Checkout locked" }
        return status.owner == nil ? "Ready for checkout" : "Checked out"
    }

    @ViewBuilder private func recoveryDetails(_ status: OperatorLeaseStatus) -> some View {
        VStack(alignment: .leading, spacing: 8) {
            Text("Hardware quarantine").font(.headline).foregroundStyle(.orange)
            if let incident = status.recovery {
                Text("\(incident.kind) · \(incident.phase)")
                if let failure = incident.failure { Text(failure).font(.caption).textSelection(.enabled) }
                if let reservation = incident.reservation { Text("Reservation: " + reservation).font(.caption.monospaced()).textSelection(.enabled) }
                Text(incident.incidentID.uuidString).font(.caption.monospaced()).textSelection(.enabled)
                if let owner = incident.owner { Text("Original owner: \(owner.displayName) · \(owner.threadID)").font(.caption).textSelection(.enabled) }
                if let session = incident.session { Text("Original session: \(session)").font(.caption).textSelection(.enabled) }
                if let budget = incident.budget { Text("Budget: \(budget)s · sequence: \(incident.sequence.map(String.init) ?? "—")").font(.caption) }
                if let damaged = incident.damagedRecord { Text("Damaged marker SHA-256: \(damaged.sha256)\nPreservation path: \(damaged.preservedPath)").font(.caption.monospaced()).textSelection(.enabled) }
                if !incident.attempts.isEmpty {
                    ScrollView {
                        VStack(alignment: .leading, spacing: 4) {
                            ForEach(incident.attempts, id: \.id) { prior in
                                Text("\(prior.requested.formatted()) · \(prior.session) · \(prior.plan)\nResult: \(prior.result ?? "not reported")\nDrain: \(prior.drain ?? "not approved")\nEvidence: \(prior.evidence ?? "none")\nReview: \(prior.review ?? "none")").font(.caption).textSelection(.enabled)
                            }
                        }
                    }.frame(maxHeight: 130)
                }
                if let scope = incident.scope {
                    ScrollView { Text(scope).font(.caption.monospaced()).textSelection(.enabled) }.frame(maxHeight: 90)
                } else {
                    Text("Prior scope is unknown; no write authority is inferred.").font(.caption)
                }
                if let attempt = incident.attempt {
                    Text("Session: \(attempt.session) · plan: \(attempt.plan)").font(.caption).textSelection(.enabled)
                    if let evidence = attempt.evidence { Text(evidence).font(.caption).textSelection(.enabled) }
                    Text(incident.phase == "review" ? "Review independent final state, evidence and controller drain before completing." : "Verify the old controller, all descendants and device activity stopped. Review the exact recovery plan; this does not authorize unrelated operations.").font(.caption)
                    TextField("Record verification and evidence references", text: $recoveryNotes)
                    HStack {
                        if incident.phase == "requested" {
                            Button("Approve restricted recovery") { lab.reviewRecovery(attempt.id, action: "approve", notes: recoveryNotes); recoveryNotes = "" }
                        }
                        if incident.phase == "review" {
                            Button("Verify and resolve") { lab.reviewRecovery(attempt.id, action: "complete", notes: recoveryNotes); recoveryNotes = "" }
                        }
                        Button("Reject / retry") { lab.reviewRecovery(attempt.id, action: "reject", notes: recoveryNotes); recoveryNotes = "" }
                    }.disabled(recoveryNotes.trimmingCharacters(in: .whitespacesAndNewlines).isEmpty || lab.changingAuthorization)
                }
            }
            Text("CLI: ./fpga lease inspect; ./fpga lease recover --help").font(.caption.monospaced()).textSelection(.enabled)
        }
    }

    private func details(_ status: OperatorLeaseStatus) -> some View {
        VStack(alignment: .leading, spacing: 12) {
            Text(stateLabel).font(.headline)
            if let owner = status.owner {
                Text(owner.displayName).bold()
                Text(owner.threadID).font(.caption.monospaced()).textSelection(.enabled)
            }
            if let age = status.leaseAge {
                Text("Checked out for \(age.formatted(.time(pattern: .hourMinuteSecond)))")
            }
            if let remaining = status.idleRemaining {
                Text("Idle expiry in \(remaining.formatted(.time(pattern: .hourMinuteSecond)))")
            }
            if status.reconciliationRequired {
                recoveryDetails(status)
            }
            Text("Waiting · \(status.waiters.count)").font(.headline)
            ScrollView {
                VStack(alignment: .leading, spacing: 10) {
                    ForEach(Array(status.waiters.enumerated()), id: \.offset) { index, waiter in
                        VStack(alignment: .leading) {
                            Text("\(index + 1). \(waiter.displayName)")
                            Text(waiter.threadID).font(.caption).foregroundStyle(.secondary).textSelection(.enabled)
                        }
                    }
                }
            }.frame(maxHeight: 160)
            Text("Checkout covers FPGA and enabled cameras. Persistent changes require separate approval.")
                .font(.caption).foregroundStyle(.secondary)
        }
    }
}
