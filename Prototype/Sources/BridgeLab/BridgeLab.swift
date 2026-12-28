import SwiftUI
import ReportKit

@main
struct BridgeLab: App {
    init() {
        if CommandLine.arguments.contains("--render") {
            let renderer = ImageRenderer(content: Diagnostic().environment(\.colorScheme, .dark))
            renderer.scale = 2
            guard let image = renderer.cgImage,
                  let data = NSBitmapImageRep(cgImage: image).representation(using: .png, properties: [:])
            else { exit(1) }
            do { try data.write(to: URL(fileURLWithPath: ".build/diagnostic.png")) }
            catch { exit(1) }
            exit(0)
        }
    }

    var body: some Scene {
        MenuBarExtra("Bridge Lab", systemImage: "gamecontroller") {
            VStack(spacing: 0) {
                Diagnostic()
                Divider()
                HStack {
                    if #available(macOS 14, *) { SettingsLink() }
                    else { Toggle("Raw bytes", isOn: $raw) }
                    Spacer()
                    Button("Quit Lab") { NSApp.terminate(nil) }.keyboardShortcut("q")
                }.padding(14)
            }
        }.menuBarExtraStyle(.window)
        Settings {
            Toggle("Show raw report bytes", isOn: $raw).padding(24)
        }
    }

    @AppStorage("labShowBytes") private var raw = false
}

struct Diagnostic: View {
    @AppStorage("labShowBytes") private var raw = false
    @State private var sample = 1
    private let reports: [[UInt8]] = [
        [0,0,0,0,0,0,8,128,0,8,128],
        [0,0,2,0,16,0,12,128,0,8,64],
        [0,0,2]
    ]

    var body: some View {
        let body = reports[sample]
        let report = Report(body: body)
        VStack(alignment: .leading, spacing: 16) {
            HStack {
                Image(systemName: "gamecontroller.fill").font(.title).accessibilityHidden(true)
                Text("Bridge Lab").font(.title2.bold())
                Spacer()
                Text("SIMULATION").font(.caption.bold()).tracking(1)
                    .padding(.horizontal, 10).padding(.vertical, 5)
                    .background(.primary.opacity(0.09), in: Capsule())
            }
            HStack(spacing: 2) {
                ForEach(reports.indices, id: \.self) { i in
                    Button { sample = i } label: {
                        Text(["Neutral", "A + C", "Truncated"][i])
                            .font(.body.weight(i == sample ? .semibold : .regular))
                            .frame(maxWidth: .infinity, minHeight: 26)
                            .background(.primary.opacity(i == sample ? 0.15 : 0),
                                        in: RoundedRectangle(cornerRadius: 6))
                            .contentShape(Rectangle())
                    }.buttonStyle(.plain)
                        .accessibilityAddTraits(i == sample ? .isSelected : [])
                }
            }.padding(3).background(.primary.opacity(0.06), in: RoundedRectangle(cornerRadius: 9))
            VStack(spacing: 14) {
                HStack {
                    Text("Input report").font(.headline)
                    Spacer()
                    Text("\(body.count) bytes").foregroundStyle(.secondary)
                }
                Divider()
                if let report {
                    HStack {
                        Stick(name: "Left", x: report.axes[0], y: report.axes[1])
                        Spacer()
                        Text(report.buttons.isEmpty ? "Idle" : report.buttons.joined(separator: " + "))
                            .font(.title2.bold())
                        Spacer()
                        Stick(name: "Right", x: report.axes[2], y: report.axes[3])
                    }
                } else {
                    Label("Report rejected. Expected at least 11 bytes.", systemImage: "exclamationmark.triangle")
                        .frame(height: 104)
                }
                if raw {
                    Text(body.map { String(format: "%02X", $0) }.joined(separator: " ")).font(.system(.caption, design: .monospaced))
                }
            }.padding(16).background(.primary.opacity(0.06), in: RoundedRectangle(cornerRadius: 14))
            Text("Simulated reports only. No scanning or key presses.")
                .font(.callout).foregroundStyle(.secondary).fixedSize(horizontal: false, vertical: true)
        }.padding(20).frame(width: 364).background(Color(nsColor: .windowBackgroundColor))
    }
}

struct Stick: View {
    let name: String
    let x, y: Double
    var body: some View {
        VStack {
            ZStack {
                Circle().stroke(.secondary.opacity(0.5))
                Rectangle().frame(height: 1).foregroundStyle(.quaternary)
                Rectangle().frame(width: 1).foregroundStyle(.quaternary)
                Circle().fill(.primary).frame(width: 14, height: 14).offset(x: x * 29, y: -y * 29)
            }.frame(width: 76, height: 76)
            Text(name).font(.caption.bold())
            Text(String(format: "%+.2f  %+.2f", x, y)).font(.system(.caption, design: .monospaced))
        }.accessibilityElement(children: .combine)
    }
}
