import Foundation
import SwiftUI
import ApplePieCore

struct CaptureHistoryPanel: View {
    @ObservedObject var lab: LabModel
    @State private var photos = false

    var body: some View {
        VStack(alignment: .leading, spacing: 0) {
            HStack {
                Text("History").font(.headline)
                Spacer()
                Picker("History type", selection: $photos) {
                    Text("Checkouts").tag(false)
                    Text("Photos").tag(true)
                }.pickerStyle(.segmented).labelsHidden().frame(width: 180)
            }.padding(14)
            Divider()
            if let warning = photos ? lab.historyWarning : lab.leaseHistoryWarning {
                Label(warning, systemImage: "exclamationmark.triangle")
                    .font(.caption).foregroundStyle(.red).padding(12)
            }
            ScrollView {
                LazyVStack(alignment: .leading, spacing: 0) {
                    if photos {
                        if lab.captureHistory.isEmpty { empty("No photos yet", icon: "photo") }
                        ForEach(lab.captureHistory) { record in
                            photo(record)
                            Divider().padding(.leading, 14)
                        }
                    } else {
                        if lab.leaseHistory.isEmpty { empty("No checkouts yet", icon: "clock") }
                        ForEach(lab.leaseHistory) { record in
                            checkout(record)
                            Divider().padding(.leading, 14)
                        }
                    }
                }
            }
            if !photos {
                Text("FPGA + cameras · Latest 500 events")
                    .font(.caption2).foregroundStyle(.secondary).padding(12)
            }
        }
        .background(.background)
    }

    private func empty(_ title: String, icon: String) -> some View {
        VStack(spacing: 10) {
            Image(systemName: icon).font(.largeTitle)
            Text(title)
        }.foregroundStyle(.secondary).frame(maxWidth: .infinity).padding(.vertical, 50)
    }

    private func checkout(_ record: LeaseHistoryEntry) -> some View {
        HStack(alignment: .top, spacing: 10) {
            Image(systemName: record.event == .checkedOut ? "arrow.down.left.circle" : "arrow.up.right.circle")
                .foregroundStyle(record.event == .checkedOut ? Color.accentColor : Color.secondary)
            VStack(alignment: .leading, spacing: 5) {
                HStack {
                    Text(record.event == .checkedOut ? "Checked out" : "Released").font(.caption).bold()
                    Spacer()
                    Text(record.date, format: .dateTime.hour().minute().second()).font(.caption).foregroundStyle(.secondary)
                }
                Text(record.thread.displayName).font(.callout).textSelection(.enabled)
                Text(record.thread.threadID).font(.caption2.monospaced())
                    .foregroundStyle(.secondary).lineLimit(1).truncationMode(.middle)
                    .help(record.thread.threadID).textSelection(.enabled)
            }
        }
        .padding(14).help(record.date.formatted(date: .abbreviated, time: .standard))
    }

    private func photo(_ record: CaptureHistoryEntry) -> some View {
        VStack(alignment: .leading, spacing: 6) {
            HStack {
                Label(record.role == .board ? "Board" : "Monitor", systemImage: record.role == .board ? "cpu" : "display")
                    .font(.callout).bold()
                Spacer()
                HistoryReveal(lab: lab, path: record.filename, latestCapture: lab.captureHistory.first?.id)
            }
            Text(record.capturedAt.formatted(date: .abbreviated, time: .standard))
                .font(.caption).foregroundStyle(.secondary)
            Text("\(record.dimensions.label) · \(ByteCountFormatter.string(fromByteCount: Int64(record.byteCount), countStyle: .file))")
                .font(.caption).foregroundStyle(.secondary)
            if let session = record.session {
                Text(session).font(.caption2.monospaced()).lineLimit(1).truncationMode(.middle)
                    .help(session).textSelection(.enabled)
            } else { Text("Manual").font(.caption2).foregroundStyle(.secondary) }
        }.padding(14)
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
