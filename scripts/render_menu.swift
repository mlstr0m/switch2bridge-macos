// Monochrome menu-bar templates. AppKit supplies foreground color and contrast.
import AppKit

for mode in ["idle", "search", "linked"] {
    let bitmap = NSBitmapImageRep(bitmapDataPlanes: nil, pixelsWide: 80, pixelsHigh: 80,
                                  bitsPerSample: 8, samplesPerPixel: 4, hasAlpha: true,
                                  isPlanar: false, colorSpaceName: .deviceRGB,
                                  bytesPerRow: 0, bitsPerPixel: 0)!
    NSGraphicsContext.saveGraphicsState()
    NSGraphicsContext.current = NSGraphicsContext(bitmapImageRep: bitmap)!
    let c = NSGraphicsContext.current!.cgContext
    c.translateBy(x: 0, y: 80)
    c.scaleBy(x: 4, y: -4)
    let body = NSBezierPath()
    body.move(to: NSPoint(x: 5.8, y: 4.6))
    body.line(to: NSPoint(x: 14.2, y: 4.6))
    body.curve(to: NSPoint(x: 19, y: 13.8), controlPoint1: NSPoint(x: 17.4, y: 4.6),
               controlPoint2: NSPoint(x: 18.6, y: 9.3))
    body.curve(to: NSPoint(x: 14.8, y: 15), controlPoint1: NSPoint(x: 19.3, y: 16.8),
               controlPoint2: NSPoint(x: 16.4, y: 16.6))
    body.line(to: NSPoint(x: 13, y: 13))
    body.line(to: NSPoint(x: 7, y: 13))
    body.line(to: NSPoint(x: 5.2, y: 15))
    body.curve(to: NSPoint(x: 1, y: 13.8), controlPoint1: NSPoint(x: 3.6, y: 16.6),
               controlPoint2: NSPoint(x: 0.7, y: 16.8))
    body.curve(to: NSPoint(x: 5.8, y: 4.6), controlPoint1: NSPoint(x: 1.4, y: 9.3),
               controlPoint2: NSPoint(x: 2.6, y: 4.6))
    body.close()
    body.lineWidth = 1.35
    NSColor.black.set()
    body.stroke()
    if mode == "linked" {
        body.fill()
        c.setBlendMode(.clear)
    }
    if mode == "search" {
        for x in [6, 10, 14] {
            NSBezierPath(ovalIn: NSRect(x: x-1, y: 8, width: 2, height: 2)).fill()
        }
    } else {
        NSBezierPath(roundedRect: NSRect(x: 4.1, y: 8.25, width: 4.8, height: 1.5),
                     xRadius: 0.5, yRadius: 0.5).fill()
        NSBezierPath(roundedRect: NSRect(x: 5.75, y: 6.6, width: 1.5, height: 4.8),
                     xRadius: 0.5, yRadius: 0.5).fill()
        for (x,y) in [(11.2,9.0), (13.8,6.8)] {
            NSBezierPath(ovalIn: NSRect(x: x, y: y, width: 2.1, height: 2.1)).fill()
        }
    }
    NSGraphicsContext.restoreGraphicsState()
    try bitmap.representation(using: .png, properties: [:])!.write(to: URL(fileURLWithPath: "docs/menu-\(mode).png"))
}
