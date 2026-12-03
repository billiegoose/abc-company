import Foundation

public enum AutomationDenial: String, Equatable, Error, Sendable {
    case cameraNotMapped = "camera_not_mapped"
    case cameraNotAllowed = "camera_not_allowed"

    public static func forMapping(_ mapping: CameraMapping) -> Self? {
        guard mapping.deviceID != nil else { return .cameraNotMapped }
        return mapping.automationAllowed ? nil : .cameraNotAllowed
    }
}

public enum PGCSessionID {
    public static func isValid(_ session: String) -> Bool {
        let bytes = Array(session.utf8)
        guard !bytes.isEmpty && bytes.count <= 128 else { return false }
        let alphanumeric: (UInt8) -> Bool = { byte in
            (48...57).contains(byte) || (65...90).contains(byte) || (97...122).contains(byte)
        }
        guard alphanumeric(bytes[0]) else { return false }
        return bytes.allSatisfy { alphanumeric($0) || $0 == 45 || $0 == 46 || $0 == 58 || $0 == 95 }
    }
}
