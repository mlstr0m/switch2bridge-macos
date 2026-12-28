// From the repository root, run swift scripts/render_social.swift after render_controller.swift.
import AppKit

func color(_ hex: Int, alpha: CGFloat = 1) -> NSColor {
    NSColor(srgbRed: CGFloat(hex >> 16) / 255,
            green: CGFloat((hex >> 8) & 255) / 255,
            blue: CGFloat(hex & 255) / 255, alpha: alpha)
}

let canvas = NSRect(x: 0, y: 0, width: 1280, height: 640)
let bitmap = NSBitmapImageRep(bitmapDataPlanes: nil, pixelsWide: 1280, pixelsHigh: 640,
                              bitsPerSample: 8, samplesPerPixel: 4, hasAlpha: true,
                              isPlanar: false, colorSpaceName: .deviceRGB,
                              bytesPerRow: 0, bitsPerPixel: 0)!
NSGraphicsContext.saveGraphicsState()
NSGraphicsContext.current = NSGraphicsContext(bitmapImageRep: bitmap)!
NSGraphicsContext.current?.imageInterpolation = .high
NSGradient(colors: [color(0xF1F0EC), color(0xFCFBF8)])!
    .draw(in: canvas, angle: 85)

let controller = NSImage(contentsOfFile: "docs/controller.png")!
controller.draw(in: NSRect(x: 660, y: 95, width: 600, height: 450))

func line(_ text: String, y: CGFloat, size: CGFloat, weight: NSFont.Weight, tint: NSColor) {
    let attrs: [NSAttributedString.Key: Any] = [
        .font: NSFont.systemFont(ofSize: size, weight: weight), .foregroundColor: tint
    ]
    precondition(text.size(withAttributes: attrs).width < 580)
    text.draw(at: NSPoint(x: 80, y: y), withAttributes: attrs)
}
line("Switch2Bridge", y: 337, size: 80, weight: .bold, tint: color(0x201F1D))
line("Switch 2 Pro Controller for Mac", y: 275, size: 38, weight: .medium, tint: color(0x353431))
line("Keyboard mapping  ·  Analog via DSU", y: 217, size: 30, weight: .regular, tint: color(0x62615C))
NSGraphicsContext.restoreGraphicsState()
let png = bitmap.representation(using: .png, properties: [:])!
precondition(png.count < 1_000_000)
try png.write(to: URL(fileURLWithPath: "docs/social.png"), options: .atomic)
