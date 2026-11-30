// swift-tools-version: 6.0
import PackageDescription

let package = Package(
    name: "APPLEPIE",
    platforms: [.macOS(.v14)],
    products: [
        .executable(name: "ApplePie", targets: ["ApplePie"]),
        .library(name: "ApplePieCore", targets: ["ApplePieCore"]),
    ],
    targets: [
        .target(name: "ApplePieCore"),
        .executableTarget(name: "ApplePie", dependencies: ["ApplePieCore"]),
        .testTarget(name: "ApplePieCoreTests", dependencies: ["ApplePieCore"]),
    ]
)
