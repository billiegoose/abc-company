import SwiftUI
import ApplePieCore

/// Native operator surface only. No application administration is exposed by IPC.
struct ApplicationsPanel: View {
    let preview: Bool
    @Environment(\.dismiss) private var dismiss
    @State private var broker = HeadlessBrokerClient()
    @State private var applications: [ApplicationRegistration] = []
    @State private var name = ""
    @State private var busy = false
    @State private var loaded = false
    @State private var problem: String?
    @State private var notice: String?
    @State private var pending: Action?
    @State private var confirming = false

    private struct Action {
        let name: String
        let register: Bool
        var title: String { register ? "Register \(name)?" : "Revoke \(name)?" }
    }

    var body: some View {
        VStack(alignment: .leading, spacing: 16) {
            HStack {
                Label("Applications", systemImage: "app.badge.checkmark").font(.title2.bold())
                Spacer()
                Button("Refresh", systemImage: "arrow.clockwise") { Task { await refresh() } }
                    .labelStyle(.iconOnly).help("Refresh application registrations").disabled(busy)
            }
            Text("Register local application identities for the shared lab. Registration does not authorize checkout or grant access to hardware.")
                .foregroundStyle(.secondary)
            HStack {
                TextField("Application ID", text: $name, prompt: Text("e.g. raster-engine"))
                    .textFieldStyle(.roundedBorder).accessibilityLabel("Application ID")
                Button("Register…") { confirm(name, register: true) }
                    .buttonStyle(.borderedProminent)
                    .disabled(busy || !loaded || !ApplicationID.isValid(name))
            }
            Text("1–48 lowercase letters, digits or hyphens, starting with a letter.")
                .font(.caption).foregroundStyle(name.isEmpty || ApplicationID.isValid(name) ? Color.secondary : Color.red)
            if let problem {
                Label(problem, systemImage: "exclamationmark.triangle").foregroundStyle(.orange)
                    .fixedSize(horizontal: false, vertical: true)
            }
            if let notice { Text(notice).font(.callout).foregroundStyle(.secondary) }
            Group {
                if applications.isEmpty {
                    ContentUnavailableView(loaded ? "No registered applications" : "Registrations unavailable",
                        systemImage: "app.dashed", description: Text(loaded ? "Enter an application ID above to register it." : "Refresh to check the broker."))
                } else {
                    List(applications) { app in
                        HStack(spacing: 12) {
                            Image(systemName: app.revoked ? "xmark.circle" : "checkmark.circle")
                                .foregroundStyle(app.revoked ? Color.secondary : Color.green)
                            VStack(alignment: .leading, spacing: 4) {
                                Text(app.name).font(.headline)
                                Text(app.revoked ? "Revoked" : "Registered").font(.caption)
                                if !app.revoked || app.credential != .missing {
                                    Text(app.credential.rawValue).font(.caption)
                                        .foregroundStyle(app.credential == .present && !app.revoked ? Color.secondary : Color.orange)
                                }
                            }
                            Spacer()
                            if app.revoked {
                                Button("Register again…") { confirm(app.name, register: true) }
                                if app.credential != .missing {
                                    Button("Retry cleanup…") { confirm(app.name, register: false) }
                                }
                            } else {
                                Button("Revoke…") { confirm(app.name, register: false) }
                            }
                        }
                        .padding(.vertical, 6)
                        .disabled(busy || !loaded)
                    }.listStyle(.bordered)
                }
            }
            .frame(minHeight: 215, maxHeight: .infinity)
            if !loaded && !applications.isEmpty {
                Text("Showing last loaded registrations. Actions are disabled until refresh succeeds.")
                    .font(.caption).foregroundStyle(.secondary)
            }
            HStack {
                if busy { ProgressView().controlSize(.small); Text("Contacting broker…").font(.caption) }
                Spacer()
                Button("Done") { dismiss() }.keyboardShortcut(.cancelAction).disabled(busy)
            }
        }
        .padding(22).frame(width: 620, height: 480)
        .interactiveDismissDisabled(busy)
        .task { await refresh() }
        .alert(pending?.title ?? "Confirm application administration", isPresented: $confirming, presenting: pending) { action in
            Button("Cancel", role: .cancel) {}
            Button(action.register ? "Register" : "Revoke", role: action.register ? nil : .destructive) {
                Task { await perform(action) }
            }
        } message: { action in
            Text(action.register ? "Create or reuse a private local credential for this application. Checkout authorization remains separate." : "Prevent new admissions and cancel queued requests for this application. Already admitted work will drain before release.")
        }
    }

    private func confirm(_ name: String, register: Bool) {
        guard loaded, !busy, ApplicationID.isValid(name) else { return }
        pending = Action(name: name, register: register)
        confirming = true
    }

    private func refresh() async {
        guard !busy else { return }
        busy = true
        defer { busy = false }
        notice = nil
        await load()
    }

    private func load() async {
        if preview {
            if !loaded {
                applications = [
                    .init(name: "flash-atlas", revoked: true, credential: .missing),
                    .init(name: "raster-engine", revoked: false, credential: .present),
                    .init(name: "scene-inspector", revoked: false, credential: .missing)
                ]
            }
            loaded = true; problem = nil
            return
        }
        do { applications = try await broker.applications(); loaded = true; problem = nil }
        catch { loaded = false; problem = error.localizedDescription }
    }

    private func perform(_ action: Action) async {
        guard !busy, loaded else { return }
        busy = true
        defer { busy = false }
        notice = nil
        if preview {
            applications.removeAll { $0.name == action.name }
            applications.append(.init(name: action.name, revoked: !action.register, credential: action.register ? .present : .missing))
            applications.sort { $0.name < $1.name }
            return
        }
        var failure: String?
        do {
            try await broker.administerApplication(action.name, register: action.register)
            if action.register { name = "" }
            notice = action.register ? "\(action.name): registered. Checkout authorization unchanged." : "\(action.name): revoked; admitted work will drain."
        } catch { failure = error.localizedDescription }
        await load()
        if let failure { problem = [failure, problem].compactMap { $0 }.joined(separator: "\n") }
    }
}
