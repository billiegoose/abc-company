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

    public func assigning(_ deviceID: String?, to role: CameraRole, in config: AppConfiguration) throws -> AppConfiguration {
        var updated = config
        updated.update(role) {
            // Selection is the explicit opt-in for the current lease holder.
            $0 = CameraMapping(deviceID: deviceID, automationAllowed: deviceID != nil)
        }
        try updated.validate()
        return updated
    }
}
