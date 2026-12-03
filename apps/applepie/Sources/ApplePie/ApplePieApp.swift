import AppKit
import AVFoundation
import SwiftUI
import ApplePieCore

@main
struct APPLEPIEApp: App {
    @StateObject private var lab = LabModel()

    var body: some Scene {
        WindowGroup(AppIdentity.name) {
            ScrollView {
                VStack(alignment: .leading, spacing: 16) {
                    HStack(alignment: .firstTextBaseline) {
                        VStack(alignment: .leading, spacing: 4) {
                            Text(AppIdentity.name).font(.largeTitle.monospaced()).bold()
                            Text(AppIdentity.fullName).font(.headline)
                            Text("Anana Banana Computing Company · Experimental Systems Division")
                                .foregroundStyle(.secondary)
                        }
                        Spacer()
                        Label(lab.activeCapture == nil ? "OBSERVATION READY" : "● CAPTURE IN PROGRESS",
                              systemImage: lab.activeCapture == nil ? "eye" : "record.circle.fill")
                            .font(.headline.monospaced())
                            .foregroundStyle(lab.activeCapture == nil ? Color.secondary : Color.red)
                    }
                    AutomationPanel(lab: lab)
                    PermissionBar(lab: lab)
                    HStack(alignment: .top, spacing: 16) {
                        InstrumentPanel(role: .board, lab: lab, channel: lab.boardChannel)
                        InstrumentPanel(role: .monitor, lab: lab, channel: lab.monitorChannel)
                    }
                    CaptureHistoryPanel(lab: lab)
                    Text(lab.notice)
                        .font(.callout.monospaced())
                        .frame(maxWidth: .infinity, alignment: .leading)
                        .padding(10)
                        .background(.quaternary.opacity(0.5), in: RoundedRectangle(cornerRadius: 8))
                }
                .padding(22)
            }
            .frame(minWidth: 1050, minHeight: 720)
        }
    }
}

private struct PermissionBar: View {
    @ObservedObject var lab: LabModel

    var body: some View {
        HStack(spacing: 12) {
            Image(systemName: lab.cameraAuthorization == .authorized ? "checkmark.shield" : "lock.shield")
            Text(permissionDescription)
            Spacer()
            Button("Refresh devices") { lab.refreshDevices() }
            if lab.cameraAuthorization == .notDetermined {
                Button("Grant macOS Camera Access") { lab.askForCameraPermission() }
                    .buttonStyle(.borderedProminent)
            }
            if lab.cameraAuthorization == .denied || lab.cameraAuthorization == .restricted {
                Button("Open Camera Privacy Settings") {
                    NSWorkspace.shared.open(URL(string: "x-apple.systempreferences:com.apple.preference.security?Privacy_Camera")!)
                }
            }
        }
        .padding(12)
        .background(.quaternary.opacity(0.35), in: RoundedRectangle(cornerRadius: 8))
    }

    private var permissionDescription: String {
        switch lab.cameraAuthorization {
        case .authorized: "macOS Camera permission: authorized for A.P.P.L.E.P.I.E."
        case .notDetermined: "macOS Camera permission: not requested (no camera opened)"
        case .denied: "macOS Camera permission: denied"
        case .restricted: "macOS Camera permission: restricted"
        @unknown default: "macOS Camera permission: unknown"
        }
    }
}

private struct InstrumentPanel: View {
    let role: CameraRole
    @ObservedObject var lab: LabModel
    @ObservedObject var channel: CameraChannel

    var body: some View {
        VStack(alignment: .leading, spacing: 10) {
            Text(role == .board ? "01 / BOARD" : "02 / MONITOR").font(.headline.monospaced())
            Text(role.title).foregroundStyle(.secondary)
            Picker("Physical webcam", selection: Binding<String?>(
                get: { lab.configuration.mapping(for: role).deviceID },
                set: { lab.assignDevice($0, to: role) }
            )) {
                Text("Not assigned").tag(Optional<String>.none)
                ForEach(lab.devices, id: \.uniqueID) { device in
                    Text(device.localizedName + " [" + String(device.uniqueID.suffix(8)) + "]")
                        .tag(Optional(device.uniqueID))
                }
                if let id = lab.configuration.mapping(for: role).deviceID,
                   !lab.devices.contains(where: { $0.uniqueID == id }) {
                    Text("Disconnected [" + String(id.suffix(8)) + "]")
                        .tag(Optional(id))
                }
            }
            .pickerStyle(.menu)
            .disabled(channel.isBusy)
            Picker("Preview / JPEG resolution", selection: Binding<PixelDimensions?>(
                get: { lab.configuration.mapping(for: role).resolution },
                set: { lab.chooseResolution($0, for: role) }
            )) {
                Text("Highest supported").tag(Optional<PixelDimensions>.none)
                ForEach(lab.resolutions(for: role)) { dimensions in
                    Text(dimensions.label).tag(Optional(dimensions))
                }
            }
            .pickerStyle(.menu)
            .disabled(!lab.isConnected(role) || channel.isBusy)
            ZStack {
                CameraPreview(session: channel.session)
                    .frame(height: 260)
                    .background(.black)
                    .clipShape(RoundedRectangle(cornerRadius: 8))
                if !channel.isPreviewing {
                    Text(lab.isConnected(role) ? "PREVIEW OFF" : "CAMERA UNAVAILABLE")
                        .foregroundStyle(.white)
                        .font(.title3.monospaced())
                        .padding(10)
                }
                if channel.isCapturing {
                    VStack {
                        HStack {
                            Label("● CAPTURING", systemImage: "record.circle.fill")
                                .font(.headline.monospaced())
                                .padding(8)
                                .background(.red, in: RoundedRectangle(cornerRadius: 6))
                            Spacer()
                        }
                        Spacer()
                    }
                    .padding(8)
                }
            }
            HStack {
                Button(channel.isPreviewing ? "Stop local preview" : "Start local preview") {
                    if channel.isPreviewing { lab.stopPreview(role) } else { lab.startPreview(role) }
                }
                Button("Capture local JPEG") { lab.takeManualPhoto(role) }
                    .buttonStyle(.borderedProminent)
                    .disabled(lab.activeCapture != nil)
            }
            .disabled(!lab.isConnected(role) || lab.cameraAuthorization != .authorized || channel.isBusy)
            Text(channel.status).font(.caption).foregroundStyle(.secondary)
            if let capture = lab.lastCaptures[role] {
                HStack {
                    Text("Latest: \(capture.dimensions.label) · \(capture.byteCount) bytes")
                        .font(.caption.monospaced())
                    Spacer()
                    Button("Reveal JPEG") { lab.reveal(role) }
                }
            }
        }
        .padding(14)
        .frame(maxWidth: .infinity, alignment: .leading)
        .background(.quaternary.opacity(0.25), in: RoundedRectangle(cornerRadius: 10))
    }
}

private struct AutomationPanel: View {
    @ObservedObject var lab: LabModel

    var body: some View {
        VStack(alignment: .leading, spacing: 10) {
            HStack {
                Label("SHARED LAB LEASE", systemImage: "lock.shield")
                    .font(.headline.monospaced())
                Spacer()
                Button("AUTHORIZE") { lab.setCheckoutAuthorization(true) }
                    .buttonStyle(.borderedProminent)
                    .disabled(lab.leaseStatus?.authorized != false || lab.changingAuthorization
                              || lab.leaseStatus?.reconciliationRequired == true)
                Button("Revoke") { lab.setCheckoutAuthorization(false) }
                    .disabled(lab.leaseStatus?.authorized != true || lab.changingAuthorization)
            }
            if let status = lab.leaseStatus {
                leaseDetails(status)
            } else {
                Text("UNAUTHORIZED · Broker status unavailable").font(.headline.monospaced())
            }
            HStack(spacing: 24) {
                ForEach(CameraRole.allCases) { role in
                    Toggle("Allow lease holder to capture \(role.rawValue)", isOn: Binding(
                        get: { lab.configuration.mapping(for: role).automationAllowed },
                        set: { lab.allowAutomation($0, for: role) }
                    ))
                    .disabled(lab.configuration.mapping(for: role).deviceID == nil)
                }
            }
            Text(lab.socketStatus).font(.caption.monospaced()).foregroundStyle(.secondary)
        }
        .padding(14)
        .background(.quaternary.opacity(0.25), in: RoundedRectangle(cornerRadius: 10))
    }

    private func stateLabel(_ status: OperatorLeaseStatus) -> String {
        if status.reconciliationRequired { return "RECONCILIATION REQUIRED" }
        if status.draining { return "DRAINING · Waiting for the current operation to finish" }
        if !status.authorized { return "UNAUTHORIZED · Press AUTHORIZE to enable checkout" }
        return status.owner == nil ? "AUTHORIZED · UNLEASED" : "AUTHORIZED · LEASED"
    }

    private func leaseDetails(_ status: OperatorLeaseStatus) -> some View {
        VStack(alignment: .leading, spacing: 5) {
            Text(stateLabel(status))
                .font(.headline.monospaced())
                .foregroundStyle(status.reconciliationRequired || status.draining ? Color.orange : Color.primary)
            if let owner = status.owner, let age = status.leaseAge {
                identity(owner)
                Text("Lease age \(age.formatted(.time(pattern: .hourMinuteSecond)))"
                     + (status.operationActive ? " · Operation active" : ""))
                    .font(.callout.monospacedDigit())
            }
            if let remaining = status.idleRemaining {
                let pattern = Duration.TimeFormatStyle.Pattern.hourMinuteSecond(padHourToLength: 1, roundFractionalSeconds: .up)
                Text("Idle authorization expires in \(remaining.formatted(.time(pattern: pattern)))")
                    .font(.callout.monospacedDigit())
            }
            if status.waiters.isEmpty {
                Text("FIFO queue is empty").foregroundStyle(.secondary)
            } else {
                DisclosureGroup("FIFO queue · \(status.waiters.count) waiting", isExpanded: $showQueue) {
                    ForEach(Array(status.waiters.enumerated()), id: \.offset) { index, waiter in
                        HStack(alignment: .firstTextBaseline) {
                            Text("\(index + 1).").monospacedDigit()
                            identity(waiter)
                        }
                    }
                }
            }
        }
    }

    @State private var showQueue = true

    private func identity(_ display: LeaseDisplay) -> some View {
        HStack(alignment: .firstTextBaseline) {
            Text(display.displayName).bold()
            Text(display.threadID).font(.callout.monospaced()).foregroundStyle(.secondary)
        }
        .textSelection(.enabled)
    }
}
