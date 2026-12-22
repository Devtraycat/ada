// swift-tools-version: 5.9
import PackageDescription

let package = Package(
    name: "AdaOverlay",
    platforms: [.macOS(.v14)],
    targets: [
        .executableTarget(
            name: "AdaOverlay",
            path: "Sources/AdaOverlay",
            linkerSettings: [
                .linkedFramework("AppKit"),
                .linkedFramework("ApplicationServices"),
                .linkedFramework("AVFoundation"),
                .linkedFramework("CoreGraphics"),
                .linkedFramework("Network"),
                .linkedFramework("SceneKit"),
                .linkedFramework("ScreenCaptureKit"),
            ]
        )
    ]
)
