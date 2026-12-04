import Foundation

public enum DeviceStatus: Equatable, Sendable {
    case unassigned
    case disconnected
    case available
}

public struct DeviceInventory: Sendable {
    public var deviceIDs: Set<String>

    public init(deviceIDs: Set<String>) { self.deviceIDs = deviceIDs }

    public func status(for role: CameraRole, configuration: AppConfiguration) -> DeviceStatus {
        guard let id = configuration.mapping(for: role).deviceID else { return .unassigned }
        return deviceIDs.contains(id) ? .available : .disconnected
    }

    public func selectableDeviceIDs(for role: CameraRole, configuration: AppConfiguration) -> Set<String> {
        let otherRole: CameraRole = role == .board ? .monitor : .board
        guard let occupied = configuration.mapping(for: otherRole).deviceID else { return deviceIDs }
        return deviceIDs.subtracting([occupied])
    }

    public func assigning(_ deviceID: String?, to role: CameraRole, in config: AppConfiguration) throws -> AppConfiguration {
        var updated = config
        updated.update(role) { mapping in
            if mapping.deviceID != deviceID || deviceID == nil { mapping.resolution = nil }
            mapping.deviceID = deviceID
            mapping.automationAllowed = deviceID != nil
        }
        try updated.validate()
        return updated
    }
}
