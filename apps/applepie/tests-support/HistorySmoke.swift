import Foundation
import ApplePieCore

@main struct HistorySmoke {
    static func main() async throws {
        let root = URL(fileURLWithPath: CommandLine.arguments[1])
        let broker = HeadlessBrokerClient(directory: root.appendingPathComponent("state"))
        var cursor: Int64 = 0
        var rows: [BrokerHistoryEvent] = []
        func refresh() async throws {
            while true {
                let page = try await broker.historyPage(after: cursor)
                rows += page.events
                if cursor == 0 {
                    let upload = BrokerHistoryOperation.project(rows).filter { $0.latest.filename == "scene.bin" }
                    precondition(upload.count == 1 && upload[0].latest.outcome == "attempted")
                }
                cursor = page.nextCursor
                if !page.hasMore { break }
            }
        }
        try await refresh()
        let initial = rows
        precondition(rows.count > 100)
        precondition(Set(rows.map(\.id)).count == rows.count)
        precondition(rows.contains { $0.title == "SRAM configuration" && $0.outcomeLabel == "Write verified" && $0.actor?.canLinkToT3 == false })
        precondition(rows.contains { $0.title == "Flash configuration" && $0.outcomeLabel == "Write verified" })
        precondition(rows.contains { $0.title == "Raw flash write" && $0.outcomeLabel == "Write verified" })
        precondition(rows.contains { $0.title == "Flash file upload" && $0.outcomeLabel == "No change · already current" && $0.actor?.displayName == "raster-engine" })
        precondition(rows.contains { $0.title == "Flash file upload" && $0.outcomeLabel == "Write verified" })
        precondition(rows.contains { $0.outcome == "failed" })
        precondition(rows.contains { $0.actor?.canLinkToT3 == true && $0.actor?.threadID == "fixture-thread" })
        let leases = try LeaseHistoryStore(fileURL: root.appendingPathComponent("lease-history.json")).load()
        let photos = try CaptureHistoryStore(fileURL: root.appendingPathComponent("capture-history.jsonl")).load()
        let merged = HistoryTimelineEntry.merge(broker: rows, leases: leases, photos: photos)
        let projected = BrokerHistoryOperation.project(rows)
        precondition(merged.count == projected.count + 2)
        let activityCount = rows.contains { $0.filename == "interrupted.bin" } ? 7 : 6
        precondition(projected.filter { $0.first.event == "board_activity" }.count == activityCount)
        precondition(projected.filter { $0.eventIDs.count == 2 }.count == activityCount)
        precondition(projected.contains { $0.latest.filename == "scene.bin" && $0.latest.outcomeLabel == "Write verified" })
        precondition(projected.contains { $0.latest.filename == "scene.bin" && $0.latest.outcomeLabel == "Failed · contents not assured" })
        precondition(zip(merged, merged.dropFirst()).allSatisfy { $0.date >= $1.date })
        precondition(photos.count == 1 && photos[0].thread?.canLinkToT3 == true)
        precondition(photos[0].filename.hasSuffix("legacy.jpg"))
        precondition(merged.contains { if case .lease = $0 { return true }; return false })
        try await refresh()
        precondition(rows == initial)
        if CommandLine.arguments.contains("--live") {
            try Data().write(to: root.appendingPathComponent("reader-ready"))
            for _ in 0..<200 {
                try await Task.sleep(for: .milliseconds(50))
                do { try await refresh() } catch { continue }
                let activities = BrokerHistoryOperation.project(rows).filter { $0.latest.filename == "interrupted.bin" }
                precondition(activities.count <= 1)
                if rows.contains(where: { $0.filename == "interrupted.bin" && $0.outcome == "uncertain" }) { break }
            }
            precondition(rows.contains { $0.filename == "interrupted.bin" && $0.outcome == "uncertain" })
            precondition(rows.starts(with: initial))
            precondition(Set(rows.map(\.id)).count == rows.count)
        } else {
            precondition(rows.contains { $0.filename == "interrupted.bin" && $0.outcome == "uncertain" })
        }
        let interrupted = BrokerHistoryOperation.project(rows).filter { $0.latest.filename == "interrupted.bin" }
        precondition(interrupted.count == 1 && interrupted[0].eventIDs.count == 2)
        precondition(interrupted[0].id == interrupted[0].first.id)
        precondition(interrupted[0].latest.outcomeLabel == "Interrupted · contents not assured")
        let corrupt = CaptureHistoryStore(fileURL: root.appendingPathComponent("corrupt.jsonl"))
        let evidence = Data("broken\n".utf8)
        try evidence.write(to: corrupt.fileURL)
        do { try corrupt.append(photos[0]); fatalError("corruption accepted") } catch {}
        let preserved = try Data(contentsOf: corrupt.fileURL)
        precondition(preserved == evidence)
        print("HISTORY VERIFIED: \(rows.count) unique journal events, legacy lease and photo preserved")
    }
}
