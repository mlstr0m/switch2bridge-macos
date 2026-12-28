// swift-tools-version: 5.9
import PackageDescription

let package = Package(
    name: "BridgeLab",
    platforms: [.macOS(.v13)],
    targets: [
        .target(name: "ReportKit"),
        .executableTarget(name: "BridgeLab", dependencies: ["ReportKit"]),
        .testTarget(name: "ReportKitTests", dependencies: ["ReportKit"],
                    resources: [.copy("reports.json")])
    ]
)
