import Foundation
import SwiftUI
import ApplePieCore

struct CaptureHistoryPanel: View {
    @ObservedObject var lab: LabModel

    private var timeline: [HistoryTimelineEntry] {
        HistoryTimelineEntry.merge(broker: lab.brokerHistory, leases: lab.leaseHistory, photos: lab.captureHistory)
    }

    var body: some View {
        VStack(alignment: .leading, spacing: 0) {
            Text("History").font(.headline).padding(14)
            Divider()
            ScrollView {
                LazyVStack(alignment: .leading, spacing: 0) {
                    if let warning = lab.brokerHistoryWarning { historyWarning(warning) }
                    if let warning = lab.leaseHistoryWarning { historyWarning(warning) }
                    if let warning = lab.historyWarning { historyWarning(warning) }
                    if timeline.isEmpty {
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
                        case .broker(let record): brokerEvent(record)
                        case .operation(let operation): brokerEvent(operation.latest, operation: operation)
                        case .lease(let record): checkout(record)
                        case .photo(let record): photo(record)
                        }
                        Divider().padding(.leading, 14)
                    }
                }
            }
        }
    }

    private func historyWarning(_ message: String) -> some View {
        Label(message, systemImage: "exclamationmark.triangle")
            .font(.caption).foregroundStyle(.red).padding(12)
    }

    private func brokerEvent(_ record: BrokerHistoryEvent, operation: BrokerHistoryOperation? = nil) -> some View {
        let isActivity = record.event == "board_activity"
        let isCheckout = record.event == "checked_out"
        let warning = record.outcome == "failed" || record.outcome == "uncertain"
        let symbol = isActivity ? (warning ? "exclamationmark.triangle" : (record.outcome == "no_op" ? "equal.circle" : "cpu"))
            : (isCheckout ? "arrow.down.left.circle" : "arrow.up.right.circle")
        return HStack(alignment: .top, spacing: 10) {
            Image(systemName: symbol)
                .foregroundStyle(warning ? Color.orange : (isCheckout ? Color.accentColor : Color.secondary))
                .frame(width: 16).accessibilityHidden(true)
            VStack(alignment: .leading, spacing: 5) {
                entryHeading(record.title, date: operation?.date ?? record.date, timeLabel: operation?.timeLabel())
                if let filename = record.filename {
                    Text(filename.isEmpty ? "(Unnamed file)" : filename).font(.callout)
                        .textSelection(.enabled).help(filename)
                        .fixedSize(horizontal: false, vertical: true)
                }
                if let source = record.sourceBasename, source != record.filename {
                    Text("Source: \(source)").font(.caption).foregroundStyle(.secondary).textSelection(.enabled)
                }
                if let outcome = record.outcomeLabel {
                    Text(outcome).font(.caption).foregroundStyle(warning ? Color.orange : Color.secondary)
                }
                if let actor = record.actor { threadLink(actor) }
                if warning, let reason = record.evidence {
                    Text(reason.replacingOccurrences(of: "_", with: " ")).font(.caption).foregroundStyle(.secondary)
                }
            }
        }
        .padding(14)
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
            HistoryThumbnail(lab: lab, path: record.filename, latestCapture: lab.captureHistory.first?.id)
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
                Text("\(record.dimensions.label) · \(ByteCountFormatter.string(fromByteCount: Int64(record.byteCount), countStyle: .file))")
                    .font(.caption).foregroundStyle(.secondary)
            }
        }
        .padding(14)
    }

    private func entryHeading(_ title: String, date: Date, timeLabel: String? = nil) -> some View {
        HStack {
            Text(title).font(.caption).bold().fixedSize(horizontal: false, vertical: true)
            Spacer(minLength: 4)
            Text(timeLabel ?? dateLabel(date)).lineLimit(1).minimumScaleFactor(0.75)
                .font(.caption).foregroundStyle(.secondary).monospacedDigit()
                .help(date.formatted(date: .abbreviated, time: .standard))
        }
    }

    private func dateLabel(_ date: Date) -> String {
        if Calendar.current.isDateInToday(date) {
            return date.formatted(date: .omitted, time: .standard)
        }
        return date.formatted(.dateTime.year().month(.abbreviated).day().hour().minute())
    }

    @ViewBuilder
    private func threadLink(_ thread: LeaseDisplay) -> some View {
        Group {
            if thread.canLinkToT3, let destination = T3ThreadLink.destination(for: thread.threadID, environmentID: thread.environmentID ?? T3ThreadLink.localEnvironmentID) {
                Link(destination: destination) {
                    Label(thread.displayName, systemImage: "arrow.up.right")
                }
                .help("Open in T3 Code · \(thread.threadID)")
                .accessibilityLabel("Open \(thread.displayName) in T3 Code")
            } else {
                Text(thread.displayName)
                    .textSelection(.enabled)
            }
        }
        .font(.callout)
        .lineLimit(2)
        if let provider = thread.provider {
            Text(provider == "codex" ? "Native Codex" : "PGC").font(.caption).foregroundStyle(.secondary)
        }
    }
}

private struct HistoryThumbnail: View {
    let lab: LabModel
    let path: String
    let latestCapture: UUID?
    @State private var jpeg: HistoryJPEG?
    @State private var revealing = false

    var body: some View {
        Group {
            switch jpeg {
            case .available(let thumbnail):
                Button {
                    revealing = true
                    Task {
                        if !(await lab.revealJPEG(at: path)) { jpeg = .expired }
                        revealing = false
                    }
                } label: {
                    if let thumbnail {
                        Image(decorative: thumbnail, scale: 1)
                            .resizable()
                            .scaledToFit()
                            .frame(width: 74, height: 54)
                    } else {
                        placeholder("folder")
                    }
                }
                .buttonStyle(.plain).help("Reveal JPEG in Finder")
                .accessibilityLabel("Reveal JPEG in Finder").disabled(revealing)
            case .expired:
                VStack(spacing: 3) {
                    Image(systemName: "clock")
                    Text("Expired").font(.caption2)
                }
                    .foregroundStyle(.secondary)
                    .accessibilityLabel("JPEG expired").help("JPEG expired")
            case nil:
                ProgressView().controlSize(.small).accessibilityLabel("Loading thumbnail")
            }
        }
        .frame(width: 74, height: 54)
        .background(Color.primary.opacity(0.07))
        .clipShape(RoundedRectangle(cornerRadius: 6))
        .task(id: latestCapture) {
            let result = await lab.historyJPEG(at: path)
            if !Task.isCancelled { jpeg = result }
        }
    }

    private func placeholder(_ symbol: String) -> some View {
        Image(systemName: symbol).foregroundStyle(.secondary)
            .frame(maxWidth: .infinity, maxHeight: .infinity)
    }
}
