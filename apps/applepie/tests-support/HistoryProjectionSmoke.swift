import Foundation
import ApplePieCore

private func check(_ condition: Bool, file: StaticString = #file, line: UInt = #line) {
    precondition(condition, file: file, line: line)
}

private func event(_ outcome: String = "attempted", at time: String = "13:36:28",
                   operation: UUID? = UUID(), activity: UUID? = UUID(),
                   kind: String = "file_upload", filename: String = "rounded-scene.bin",
                   evidence: String = "client_intent", event: String = "board_activity") throws -> BrokerHistoryEvent {
    var fields: [String: Any] = [
        "event_id": UUID().uuidString, "timestamp": "2026-12-13T\(time)Z", "event": event,
        "client": ["client_id": "raster", "display_name": "Raster Engine",
                   "t3": ["thread_id": "fixture-thread", "display_name": "Raster Engine", "provider": "codex"]],
        "kind": kind, "filename": filename, "destination": kind == "file_upload" ? "Flash" : "SRAM",
        "outcome": outcome, "evidence": evidence,
        // Credentials must never become correlation keys.
        "operation_token": UUID().uuidString
    ]
    fields["operation_id"] = operation?.uuidString
    fields["activity_id"] = activity?.uuidString
    let decoder = JSONDecoder()
    decoder.keyDecodingStrategy = .convertFromSnakeCase
    return try decoder.decode(BrokerHistoryEvent.self, from: JSONSerialization.data(withJSONObject: fields))
}

private func rasterSequenceProjectsUploadAndActivationOnce() throws {
    let operation = UUID(), upload = UUID(), reload = UUID()
    let events = try [
        event(operation: operation, activity: upload),
        event("successful", at: "13:36:30", operation: operation, activity: upload, evidence: "content_commit"),
        event(at: "13:36:31", operation: operation, activity: reload, kind: "runtime_activation", filename: "Raster-reload"),
        event("successful", at: "13:36:31", operation: operation, activity: reload,
              kind: "runtime_activation", filename: "Raster-reload", evidence: "generation_ack")
    ]
    let rows = BrokerHistoryOperation.project(events)
    check(rows.count == 2)
    check(rows[0].id == events[0].id)
    check(rows[0].eventIDs == Array(events.prefix(2)).map(\.id))
    check(rows[0].latest.filename == "rounded-scene.bin")
    check(rows[0].latest.outcomeLabel == "Write verified")
    check(rows[0].latest.actor?.threadID == "fixture-thread")
    check(rows[1].latest.title == "Runtime activation")
    check(rows[1].latest.filename == "Raster-reload")
    check(rows[1].latest.outcomeLabel == "Activation verified")
    check(rows[0].endDate?.timeIntervalSince(rows[0].date) == 2)
    check(rows[1].endDate == rows[1].date)
}

private func repeatedArtifactsNeedBothPublicIdentities() throws {
    let first = UUID(), second = UUID(), reusedActivity = UUID(), otherActivity = UUID()
    let events = try [
        event(operation: first, activity: reusedActivity),
        event("successful", operation: first, activity: reusedActivity, evidence: "content_commit"),
        event(operation: second, activity: reusedActivity),
        event("no_op", operation: second, activity: reusedActivity, evidence: "already_current"),
        event(operation: second, activity: otherActivity),
        event("failed", operation: second, activity: otherActivity, evidence: "rejected_or_failed")
    ]
    let rows = BrokerHistoryOperation.project(events + events)
    check(rows.count == 3)
    check(rows.map(\.eventIDs).allSatisfy { $0.count == 2 })
    check(rows.map { $0.latest.outcomeLabel } == ["Write verified", "No change · already current", "Failed · contents not assured"])
}

private func pendingFailuresInterruptionsAndUnresolvedRemainDistinct() throws {
    let operation = UUID(), activity = UUID()
    let start = try event(operation: operation, activity: activity, kind: "configuration_sram", filename: "raster.bit")
    let pending = BrokerHistoryOperation.project([start])[0]
    check(pending.latest.outcomeLabel == "Attempt started · not verified")
    check(pending.endDate == nil)
    for (outcome, evidence, label) in [
        ("successful", "fpga_done", "Write verified"),
        ("failed", "rejected_or_failed", "Failed · contents not assured"),
        ("uncertain", "broker_restart", "Interrupted · contents not assured"),
        ("uncertain", "interrupted", "Interrupted · contents not assured"),
        ("uncertain", "operation_expired", "Interrupted · contents not assured"),
        ("uncertain", "unverified", "Unresolved · contents not assured")
    ] {
        let end = try event(outcome, at: "13:36:30", operation: operation, activity: activity,
                            kind: "configuration_sram", filename: "raster.bit", evidence: evidence)
        let updated = BrokerHistoryOperation.project([start, end])
        check(updated.count == 1)
        check(updated[0].id == pending.id)
        check(updated[0].latest.outcomeLabel == label)
    }
}

private func incompleteLegacyAndIndependentLeaseEventsArePreserved() throws {
    let operation = UUID(), activity = UUID()
    let events = try [
        event(operation: nil, activity: nil), event("successful", operation: nil, activity: nil),
        event(operation: operation, activity: nil), event("successful", operation: operation, activity: nil),
        event(operation: nil, activity: activity), event("successful", operation: nil, activity: activity),
        event("successful", operation: operation, activity: activity, evidence: "content_commit"),
        event(operation: operation, activity: activity, event: "checked_out"),
        event(operation: operation, activity: activity, event: "released")
    ]
    let rows = BrokerHistoryOperation.project(events)
    check(rows.count == events.count)
    check(rows.map(\.id) == events.map(\.id))
    check(rows.allSatisfy { $0.endDate == nil })
}

private func timeRangesIncludeTwoSecondsAndDateBoundaries() throws {
    let operation = UUID(), activity = UUID()
    let start = try event(operation: operation, activity: activity)
    var calendar = Calendar(identifier: .gregorian)
    calendar.timeZone = TimeZone(secondsFromGMT: 0)!
    let locale = Locale(identifier: "en_US")
    func label(_ end: String) throws -> String {
        let completion = try event("successful", at: end, operation: operation, activity: activity, evidence: "content_commit")
        return BrokerHistoryOperation.project([start, completion])[0].timeLabel(now: start.date, calendar: calendar, locale: locale)
    }
    let single = BrokerHistoryOperation.project([start])[0].timeLabel(now: start.date, calendar: calendar, locale: locale)
    check(try label("13:36:28") == single)
    check(try label("13:36:29.999") == single)
    check(try label("13:36:30") == "\(single) – 1:36:30 PM")
    // Journal order remains authoritative after a wall-clock rollback.
    check(try label("13:36:20") == single)
    let past = BrokerHistoryOperation.project([start])[0].timeLabel(now: start.date.addingTimeInterval(86400), calendar: calendar, locale: locale)
    check(past.contains("Dec 13, 2026"))
    let midnightStart = try event(at: "23:59:58", operation: operation, activity: activity)
    let midnightEnd = try event("successful", at: "00:00:00", operation: operation, activity: activity)
    // Decode the next day's completion without inventing proximity-based pairing.
    let nextDayData = try JSONSerialization.data(withJSONObject: [
        "event_id": midnightEnd.id.uuidString, "timestamp": "2026-12-14T00:00:00Z", "event": "board_activity",
        "client": ["client_id": "raster", "display_name": "Raster"], "kind": "file_upload", "destination": "Flash",
        "filename": "rounded-scene.bin", "outcome": "successful", "evidence": "content_commit",
        "operation_id": operation.uuidString, "activity_id": activity.uuidString
    ])
    let decoder = JSONDecoder(); decoder.keyDecodingStrategy = .convertFromSnakeCase
    let range = BrokerHistoryOperation.project([midnightStart, try decoder.decode(BrokerHistoryEvent.self, from: nextDayData)])[0]
        .timeLabel(now: midnightStart.date, calendar: calendar, locale: locale)
    check(range.contains("Dec 14, 2026"))
    check(range.contains(" – "))
}

private func paginationRefreshAndReaderRestartKeepIdentityAndStartOrdering() throws {
    let operation = UUID(), activity = UUID()
    let start = try event(operation: operation, activity: activity)
    let checkout = try event(at: "13:36:29", event: "checked_out")
    let end = try event("successful", at: "13:36:30", operation: operation, activity: activity, evidence: "content_commit")
    let initial = HistoryTimelineEntry.merge(broker: [start, checkout], leases: [], photos: [])
    let after = HistoryTimelineEntry.merge(broker: [start, checkout, end], leases: [], photos: [])
    check(initial.map(\.id) == after.map(\.id))
    check(after.map(\.id) == [checkout.id, start.id])
    check(after == HistoryTimelineEntry.merge(broker: [start, checkout, end, end], leases: [], photos: []))
    let reloaded = [start, checkout, end]
    check(after == HistoryTimelineEntry.merge(broker: reloaded, leases: [], photos: []))
    // Latest means journal order even if the terminal timestamp moves backwards.
    let rollback = try event("failed", at: "13:36:20", operation: operation, activity: activity, evidence: "rejected_or_failed")
    check(BrokerHistoryOperation.project([start, end, rollback])[0].latest == rollback)
}

@main struct HistoryProjectionSmoke {
    static func main() throws {
        try rasterSequenceProjectsUploadAndActivationOnce()
        try repeatedArtifactsNeedBothPublicIdentities()
        try pendingFailuresInterruptionsAndUnresolvedRemainDistinct()
        try incompleteLegacyAndIndependentLeaseEventsArePreserved()
        try timeRangesIncludeTwoSecondsAndDateBoundaries()
        try paginationRefreshAndReaderRestartKeepIdentityAndStartOrdering()
        print("HISTORY PROJECTION VERIFIED: Raster sequence, repeated operations, outcomes, legacy events, duration formatting and pagination")
    }
}
