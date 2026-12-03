import Foundation
import SwiftUI
import ApplePieCore

struct CaptureHistoryPanel: View {
    @ObservedObject var lab: LabModel

    private enum Event: Identifiable {
        case lease(LeaseHistoryEntry)
        case photo(CaptureHistoryEntry)

        var id: UUID {
            switch self {
            case .lease(let lease): lease.id
            case .photo(let photo): photo.id
            }
        }

        var date: Date {
            switch self {
            case .lease(let lease): lease.date
            case .photo(let photo): photo.capturedAt
            }
        }
    }

    private var timeline: [Event] {
        (lab.leaseHistory.map(Event.lease) + lab.captureHistory.map(Event.photo))
            .sorted { $0.date > $1.date }
    }

    var body: some View {
        VStack(alignment: .leading, spacing: 0) {
            Text("History").font(.headline).padding(14)
            Divider()
            ScrollView {
                LazyVStack(alignment: .leading, spacing: 0) {
                    if let warning = lab.leaseHistoryWarning { historyWarning(warning) }
                    if let warning = lab.historyWarning { historyWarning(warning) }
                    if lab.leaseHistory.isEmpty && lab.captureHistory.isEmpty {
                        VStack(spacing: 10) {
                            Image(systemName: "clock").font(.largeTitle)
                            Text("No activity yet")
                        }
                        .foregroundStyle(.secondary)
                        .frame(maxWidth: .infinity)
                        .padding(.vertical, 50)
                    }
                    ForEach(timeline) { event in
                        switch event {
                        case .lease(let record): checkout(record)
                        case .photo(let record): photo(record)
                        }
                        Divider().padding(.leading, 14)
                    }
                }
            }
        }
        .background(.background)
    }

    private func historyWarning(_ message: String) -> some View {
        Label(message, systemImage: "exclamationmark.triangle")
            .font(.caption).foregroundStyle(.red).padding(12)
    }

    private func checkout(_ record: LeaseHistoryEntry) -> some View {
        let isCheckout = record.event == .checkedOut
        return HStack(alignment: .top, spacing: 10) {
            Image(systemName: isCheckout ? "arrow.down.left.circle" : "arrow.up.right.circle")
                .foregroundStyle(isCheckout ? Color.accentColor : Color.secondary)
                .frame(width: 16)
                .accessibilityHidden(true)
            VStack(alignment: .leading, spacing: 5) {
                entryHeading(isCheckout ? "Checked out" : "Released", date: record.date)
                threadLink(record.thread)
            }
        }
        .padding(14)
    }

    private func photo(_ record: CaptureHistoryEntry) -> some View {
        HStack(alignment: .top, spacing: 10) {
            Image(systemName: record.role == .board ? "cpu" : "display")
                .foregroundStyle(.secondary)
                .frame(width: 16)
                .accessibilityHidden(true)
            VStack(alignment: .leading, spacing: 5) {
                entryHeading(record.role == .board ? "Board photo" : "Monitor photo", date: record.capturedAt)
                if let thread = record.thread {
                    threadLink(thread)
                } else if let session = record.session {
                    Text(session).font(.caption).foregroundStyle(.secondary)
                        .lineLimit(1).truncationMode(.middle).help(session).textSelection(.enabled)
                } else if record.origin == .manual {
                    Text("Manual").font(.caption).foregroundStyle(.secondary)
                }
                HStack {
                    Text("\(record.dimensions.label) · \(ByteCountFormatter.string(fromByteCount: Int64(record.byteCount), countStyle: .file))")
                        .font(.caption).foregroundStyle(.secondary)
                    Spacer()
                    HistoryReveal(lab: lab, path: record.filename, latestCapture: lab.captureHistory.first?.id)
                }
            }
        }
        .padding(14)
    }

    private func entryHeading(_ title: String, date: Date) -> some View {
        HStack {
            Text(title).font(.caption).bold()
            Spacer()
            Text(date.formatted(date: Calendar.current.isDateInToday(date) ? .omitted : .abbreviated, time: .standard))
                .font(.caption).foregroundStyle(.secondary).monospacedDigit()
        }
    }

    private func threadLink(_ thread: LeaseDisplay) -> some View {
        Group {
            if let destination = T3ThreadLink.destination(for: thread.threadID) {
                Link(destination: destination) {
                    Label(thread.displayName, systemImage: "arrow.up.right")
                }
                .help("Open in T3 Code · \(thread.threadID)")
                .accessibilityLabel("Open \(thread.displayName) in T3 Code")
            } else {
                Text(thread.displayName)
                    .help(thread.threadID)
                    .textSelection(.enabled)
            }
        }
        .font(.callout)
        .lineLimit(2)
    }
}

private struct HistoryReveal: View {
    let lab: LabModel
    let path: String
    let latestCapture: UUID?
    @State private var available: Bool?
    @State private var revealing = false

    var body: some View {
        Group {
            switch available {
            case .some(true):
                Button("Reveal JPEG", systemImage: "folder") {
                    revealing = true
                    Task {
                        available = await lab.revealJPEG(at: path)
                        revealing = false
                    }
                }
                .labelStyle(.iconOnly).help("Reveal JPEG in Finder").disabled(revealing)
            case .some(false):
                Text("JPEG expired").foregroundStyle(.tertiary).font(.caption)
            case .none:
                ProgressView().controlSize(.mini).accessibilityLabel("Checking JPEG")
            }
        }
        .task(id: latestCapture) {
            let result = await lab.isJPEGAvailable(at: path)
            if !Task.isCancelled { available = result }
        }
    }
}
