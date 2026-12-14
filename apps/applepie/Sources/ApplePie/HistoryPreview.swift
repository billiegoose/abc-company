import Foundation
import ApplePieCore

// Deterministic offline data; never opens a camera, socket, or operator store.
enum HistoryPreview {
    static let events: [BrokerHistoryEvent] = {
        let agent = ["client_id": "mock-agent", "display_name": "Raster qualification", "t3": ["thread_id": "preview-thread", "display_name": "Raster qualification", "provider": "pgc", "environment_id": "preview-environment"]] as [String: Any]
        let shell = ["client_id": "shell:preview", "display_name": "Terminal · zsh"]
        let app = ["client_id": "app:raster-engine:preview", "display_name": "raster-engine"]
        let rows: [(String, [String: Any], String?, String?, String?, String?)] = [
            ("checked_out", agent, nil, nil, nil, nil),
            ("board_activity", agent, "configuration_sram", "raster-engine.bit", "successful", "fpga_done"),
            ("released", agent, nil, nil, nil, nil),
            ("checked_out", shell, nil, nil, nil, nil),
            ("board_activity", shell, "configuration_flash", "anana-core.bit", "successful", "programmer_readback"),
            ("board_activity", shell, "raw_flash", "scratch.bin", "uncertain", "broker_restart"),
            ("released", shell, nil, nil, nil, nil),
            ("checked_out", app, nil, nil, nil, nil),
            ("board_activity", app, "file_upload", "Anana-Regular-v2.bin", "no_op", "already_current"),
            ("board_activity", app, "file_upload", "rounded-scene.bin", "successful", "content_commit"),
            ("board_activity", app, "runtime_activation", "Raster-reload", "successful", "generation_ack"),
            ("released", app, nil, nil, nil, nil)
        ]
        let decoder = JSONDecoder(); decoder.keyDecodingStrategy = .convertFromSnakeCase
        let rasterStart = Calendar.current.date(bySettingHour: 13, minute: 36, second: 28, of: Date())!
        return rows.enumerated().flatMap { index, row -> [BrokerHistoryEvent] in
            let timestamp: Date
            switch index {
            case 9: timestamp = rasterStart.addingTimeInterval(2)
            case 10: timestamp = rasterStart.addingTimeInterval(3)
            case 11: timestamp = rasterStart.addingTimeInterval(4)
            default: timestamp = rasterStart.addingTimeInterval(Double(index - rows.count) * 60)
            }
            var value: [String: Any] = ["event_id": UUID().uuidString, "event": row.0, "client": row.1,
                "timestamp": Date.ISO8601FormatStyle().format(timestamp)]
            func decode(_ value: [String: Any]) -> BrokerHistoryEvent {
                try! decoder.decode(BrokerHistoryEvent.self, from: JSONSerialization.data(withJSONObject: value))
            }
            if let kind = row.2 {
                value["kind"] = kind; value["filename"] = row.3; value["outcome"] = row.4; value["evidence"] = row.5
                value["destination"] = ["configuration_sram", "runtime_activation"].contains(kind) ? "SRAM" : "Flash"
                value["operation_id"] = UUID().uuidString
                value["activity_id"] = UUID().uuidString
                var start = value
                start["event_id"] = UUID().uuidString
                start["outcome"] = "attempted"; start["evidence"] = "client_intent"
                start["timestamp"] = Date.ISO8601FormatStyle().format(timestamp.addingTimeInterval(kind == "runtime_activation" ? 0 : -2))
                return [decode(start), decode(value)]
            }
            return [decode(value)]
        }
    }()
    static let leases: [LeaseHistoryEntry] = []
    static let photos: [CaptureHistoryEntry] = {
        let data: [String: Any] = ["id": UUID().uuidString, "role": "board", "origin": "manual",
            "capturedAt": Date.ISO8601FormatStyle().format(Date().addingTimeInterval(-210)),
            "filename": "/nonexistent-applepie-preview/board.jpg", "dimensions": ["width": 1920, "height": 1080],
            "byteCount": 128000, "sha256": String(repeating: "0", count: 64)]
        let decoder = JSONDecoder(); decoder.dateDecodingStrategy = .iso8601
        return [try! decoder.decode(CaptureHistoryEntry.self, from: JSONSerialization.data(withJSONObject: data))]
    }()
}
