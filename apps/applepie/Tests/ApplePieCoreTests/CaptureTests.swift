import AppKit
import CryptoKit
import Foundation
import Testing
@testable import ApplePieCore

@Test func availableChoicesExcludeDisconnectedAndOtherRolesCamera() throws {
    let inventory = DeviceInventory(deviceIDs: ["board-webcam", "virtual-webcam"])
    var config = AppConfiguration()
    config = try inventory.assigning("board-webcam", to: .board, in: config)
    config = try inventory.assigning("monitor-webcam", to: .monitor, in: config)
    #expect(inventory.status(for: .board, configuration: config) == .available)
    #expect(inventory.status(for: .monitor, configuration: config) == .disconnected)
    #expect(inventory.selectableDeviceIDs(for: .monitor, configuration: config) == ["virtual-webcam"])
    #expect(inventory.selectableDeviceIDs(for: .board, configuration: config) == ["board-webcam", "virtual-webcam"])
    #expect(config.mapping(for: .monitor).deviceID == "monitor-webcam")
    let reconnected = DeviceInventory(deviceIDs: ["board-webcam", "monitor-webcam", "virtual-webcam"])
    #expect(reconnected.status(for: .monitor, configuration: config) == .available)
    #expect(reconnected.selectableDeviceIDs(for: .monitor, configuration: config) == ["monitor-webcam", "virtual-webcam"])
    #expect(reconnected.selectableDeviceIDs(for: .board, configuration: config) == ["board-webcam", "virtual-webcam"])
}

@Test func cameraSelectionEnablesLeasePhotosUntilDisabled() throws {
    let inventory = DeviceInventory(deviceIDs: ["cam1"])
    var config = try inventory.assigning("cam1", to: .board, in: AppConfiguration())
    #expect(AutomationDenial.forMapping(config.mapping(for: .board)) == nil)
    #expect(throws: ConfigurationError.duplicateDevice) {
        try inventory.assigning("cam1", to: .monitor, in: config)
    }
    config = try inventory.assigning(nil, to: .board, in: config)
    #expect(config.mapping(for: .board) == CameraMapping())
    #expect(AutomationDenial.forMapping(config.mapping(for: .board)) == .cameraNotMapped)
    #expect(inventory.selectableDeviceIDs(for: .monitor, configuration: config) == ["cam1"])
}

@Test func previousLocalOnlyCamerasRequireASelectionBeforeSharing() {
    var config = AppConfiguration()
    config.update(.board) { $0 = CameraMapping(deviceID: "private") }
    config.update(.monitor) { $0 = CameraMapping(deviceID: "shared", automationAllowed: true) }

    let converted = config.usingSharedCameraSelections()
    #expect(converted.mapping(for: .board) == CameraMapping())
    #expect(converted.mapping(for: .monitor) == config.mapping(for: .monitor))
    #expect(AutomationDenial.forMapping(converted.mapping(for: .board)) == .cameraNotMapped)
}

@Test func invalidAndOversizedImagesAreRejected() throws {
    let temp = FileManager.default.temporaryDirectory.appendingPathComponent(UUID().uuidString)
    let store = CaptureFileStore(directory: temp)
    defer { try? FileManager.default.removeItem(at: temp) }
    #expect(throws: CaptureFileError.notJPEG) {
        try store.saveJPEG(Data("not an image".utf8), role: .board)
    }
    #expect(throws: CaptureFileError.invalidImage) {
        try store.saveJPEG(Data([0xff, 0xd8, 0xff, 0xd9]), role: .monitor)
    }
    #expect(throws: CaptureFileError.imageTooLarge) {
        try store.saveJPEG(Data(repeating: 0xff, count: CaptureProtocol.maximumImageBytes + 1), role: .board)
    }
    #expect(!FileManager.default.fileExists(atPath: temp.path))
}

@Test func validJPEGIsSavedWithMetadataPrivatePermissionsAndExpiry() throws {
    let bitmap = try #require(NSBitmapImageRep(
        bitmapDataPlanes: nil, pixelsWide: 448, pixelsHigh: 336,
        bitsPerSample: 8, samplesPerPixel: 3, hasAlpha: false, isPlanar: false,
        colorSpaceName: .deviceRGB, bytesPerRow: 0, bitsPerPixel: 0
    ))
    let jpeg = try #require(bitmap.representation(using: .jpeg, properties: [.compressionFactor: 0.7]))
    let temp = FileManager.default.temporaryDirectory.appendingPathComponent(UUID().uuidString)
    defer { try? FileManager.default.removeItem(at: temp) }
    let store = CaptureFileStore(directory: temp)
    let capture = try store.saveJPEG(jpeg, role: .board)
    #expect(capture.dimensions == PixelDimensions(width: 448, height: 336))
    #expect(capture.byteCount == jpeg.count)
    #expect(capture.sha256 == SHA256.hash(data: jpeg).map { String(format: "%02x", $0) }.joined())
    #expect(capture.filename.hasPrefix(temp.path + "/board-"))
    #expect(try Data(contentsOf: URL(fileURLWithPath: capture.filename)) == jpeg)
    let permissions = try FileManager.default.attributesOfItem(atPath: capture.filename)[.posixPermissions] as? Int
    #expect(permissions == 0o600)
    let url = URL(fileURLWithPath: capture.filename)
    guard case .available(let image?) = HistoryJPEG.load(at: url) else {
        Issue.record("Expected a thumbnail for the existing JPEG")
        return
    }
    #expect(image.width == 224 && image.height == 168)
    try FileManager.default.setAttributes([.modificationDate: Date(timeIntervalSince1970: 0)], ofItemAtPath: capture.filename)
    try store.purgeOlderThan(Date())
    #expect(!FileManager.default.fileExists(atPath: capture.filename))
    guard case .expired = HistoryJPEG.load(at: url) else {
        Issue.record("The thumbnail loader must report expiry after the JPEG is removed")
        return
    }
}
