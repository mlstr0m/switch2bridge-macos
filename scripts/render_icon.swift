// Run from the repository root with swift scripts/render_icon.swift
import AppKit

func color(_ hex: Int, alpha: CGFloat = 1) -> NSColor {
    NSColor(srgbRed: CGFloat(hex >> 16) / 255,
            green: CGFloat((hex >> 8) & 255) / 255,
            blue: CGFloat(hex & 255) / 255, alpha: alpha)
}

func render(_ pixels: Int) throws -> Data {
    let bitmap = NSBitmapImageRep(bitmapDataPlanes: nil, pixelsWide: pixels, pixelsHigh: pixels,
                                  bitsPerSample: 8, samplesPerPixel: 4, hasAlpha: true,
                                  isPlanar: false, colorSpaceName: .deviceRGB,
                                  bytesPerRow: 0, bitsPerPixel: 0)!
    let context = NSGraphicsContext(bitmapImageRep: bitmap)!
    NSGraphicsContext.saveGraphicsState()
    defer { NSGraphicsContext.restoreGraphicsState() }
    NSGraphicsContext.current = context
    let cg = context.cgContext
    cg.translateBy(x: 0, y: CGFloat(pixels))
    cg.scaleBy(x: CGFloat(pixels) / 1024, y: -CGFloat(pixels) / 1024)

    let small = pixels <= 32
    let ink = color(0x161615)
    let vermilion = color(0xFF472D)
    func rounded(_ rect: NSRect, _ radius: CGFloat) -> NSBezierPath {
        NSBezierPath(roundedRect: rect, xRadius: radius, yRadius: radius)
    }
    func cast(_ path: NSBezierPath, offset: CGFloat, blur: CGFloat) {
        cg.saveGState()
        let ratio = CGFloat(pixels) / 1024
        cg.setShadow(offset: CGSize(width: 0, height: -offset * ratio), blur: blur * ratio,
                     color: color(0x000000, alpha: 0.4).cgColor)
        ink.setFill()
        path.fill()
        cg.restoreGState()
    }

    let tile = rounded(NSRect(x: 100, y: 100, width: 824, height: 824), 188)
    cast(tile, offset: 13, blur: 20)
    NSGradient(colors: [color(0xFFFFFF), color(0xF7F7F6), color(0xD3D3D2)])!.draw(in: tile, angle: 75)
    color(0xFFFFFF, alpha: 0.85).setStroke()
    tile.lineWidth = 4
    tile.stroke()

    // A single graphite arch joins the controls. Keep the cutout clear at 16 pt.
    let shell = NSBezierPath()
    shell.move(to: NSPoint(x: 361, y: 301))
    func curve(_ x: CGFloat, _ y: CGFloat, _ a: CGFloat, _ b: CGFloat, _ c: CGFloat, _ d: CGFloat) {
        shell.curve(to: NSPoint(x: x, y: y), controlPoint1: NSPoint(x: a, y: b),
                    controlPoint2: NSPoint(x: c, y: d))
    }
    curve(663, 301, 437, 291, 587, 291)
    curve(793, 415, 738, 307, 778, 346)
    curve(839, 641, 807, 469, 839, 585)
    curve(682, 696, 839, 725, 751, 766)
    curve(342, 696, 566, 567, 458, 567)
    curve(185, 641, 273, 766, 185, 725)
    curve(231, 415, 185, 585, 217, 469)
    curve(361, 301, 246, 346, 286, 307)
    shell.close()
    cg.saveGState()
    cg.translateBy(x: 0, y: 13)
    cast(shell, offset: 16, blur: 26)
    cg.restoreGState()
    NSGradient(colors: [color(0x4B4B4C), color(0x313132), ink])!.draw(in: shell, angle: 80)
    color(0xFFFFFF).setFill()
    let width: CGFloat = small ? 65 : 48
    rounded(NSRect(x: 270, y: 466 - width / 2, width: 158, height: width), 14).fill()
    rounded(NSRect(x: 349 - width / 2, y: 387, width: width, height: 158), 14).fill()

    func dot(_ x: CGFloat, _ y: CGFloat, _ radius: CGFloat, _ fill: NSColor) {
        fill.setFill()
        NSBezierPath(ovalIn: NSRect(x: x - radius, y: y - radius,
                                    width: 2 * radius, height: 2 * radius)).fill()
    }
    let ivory = color(0xFAFAF9)
    if small {
        dot(640, 506, 46, ivory)
        dot(723, 423, 50, vermilion)
    } else {
        dot(675, 401, 34, ivory)
        dot(740, 466, 36, vermilion)
        dot(610, 466, 34, ivory)
        dot(675, 531, 34, ivory)
    }
    return bitmap.representation(using: .png, properties: [:])!
}

let files = FileManager.default
let root = URL(fileURLWithPath: files.currentDirectoryPath)
let folder = files.temporaryDirectory.appendingPathComponent(UUID().uuidString + ".iconset")
try files.createDirectory(at: folder, withIntermediateDirectories: true)
defer { try? files.removeItem(at: folder) }
try files.createDirectory(at: root.appendingPathComponent("docs"), withIntermediateDirectories: true)
for points in [16, 32, 128, 256, 512] {
    for scale in [1, 2] {
        let suffix = scale == 1 ? "" : "@2x"
        let name = "icon_\(points)x\(points)\(suffix).png"
        let png = try render(points * scale)
        try png.write(to: folder.appendingPathComponent(name))
        if points == 256 && scale == 1 {
            try png.write(to: root.appendingPathComponent("docs/icon.png"), options: .atomic)
        }
    }
}
let iconutil = Process()
iconutil.executableURL = URL(fileURLWithPath: "/usr/bin/iconutil")
iconutil.arguments = ["-c", "icns", folder.path, "-o", "AppIcon.icns"]
try iconutil.run()
iconutil.waitUntilExit()
exit(iconutil.terminationStatus)
