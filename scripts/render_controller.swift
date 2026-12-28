// Run swift scripts/render_controller.swift from the repository root on macOS.
import AppKit

let image = NSBitmapImageRep(
  bitmapDataPlanes: nil, pixelsWide: 600, pixelsHigh: 450,
  bitsPerSample: 8, samplesPerPixel: 4, hasAlpha: true,
  isPlanar: false, colorSpaceName: .deviceRGB,
  bytesPerRow: 0, bitsPerPixel: 0)!
NSGraphicsContext.saveGraphicsState()
NSGraphicsContext.current = NSGraphicsContext(bitmapImageRep: image)!
let g = NSGraphicsContext.current!.cgContext
let space = CGColorSpace(name: CGColorSpace.sRGB)!
func point(_ x: CGFloat, _ y: CGFloat) -> CGPoint { CGPoint(x: x, y: y) }
func color(_ rgb: Int, _ a: CGFloat = 1) -> CGColor {
  CGColor(
    colorSpace: space,
    components: [
      CGFloat(rgb >> 16) / 255,
      CGFloat((rgb >> 8) & 255) / 255, CGFloat(rgb & 255) / 255, a,
    ])!
}
func fill(_ shape: CGPath, _ rgb: Int, _ alpha: CGFloat = 1) {
  g.setFillColor(color(rgb, alpha))
  g.addPath(shape)
  g.fillPath()
}
func rim(_ shape: CGPath, _ rgb: Int, _ width: CGFloat, _ alpha: CGFloat = 1) {
  g.setStrokeColor(color(rgb, alpha))
  g.setLineWidth(width)
  g.addPath(shape)
  g.strokePath()
}
func layer(_ x: CGFloat = 0, _ y: CGFloat = 0, _ draw: () -> Void) {
  g.saveGState()
  g.translateBy(x: x, y: y)
  draw()
  g.restoreGState()
}
func shade(_ shape: CGPath, _ colors: [Int], _ from: CGPoint, _ to: CGPoint) {
  layer {
    g.addPath(shape)
    g.clip()
    let gradient = CGGradient(
      colorsSpace: space, colors: colors.map { color($0) } as CFArray, locations: nil)!
    g.drawLinearGradient(
      gradient, start: from, end: to,
      options: [.drawsBeforeStartLocation, .drawsAfterEndLocation])
  }
}
func pill(_ x: CGFloat, _ y: CGFloat, _ w: CGFloat, _ h: CGFloat, _ r: CGFloat) -> CGPath {
  CGPath(
    roundedRect: CGRect(x: x - w / 2, y: y - h / 2, width: w, height: h),
    cornerWidth: r, cornerHeight: r, transform: nil)
}
func shadow(_ path: CGPath, _ blur: CGFloat, _ delta: CGFloat) {
  layer {
    g.setShadow(
      offset: CGSize(width: delta / 2, height: -delta), blur: blur,
      color: color(0x000000, blur > 15 ? 0.32 : 0.48))
    fill(path, 0x080808)
  }
}

// Front elevation in a 600 × 450 design space. Keep artwork independent
// of device state. Rear paddles are occluded in this projection.
g.translateBy(x: 300, y: 225)
g.scaleBy(x: 1.05, y: -1.05)
g.translateBy(x: -275, y: -275)
func ellipse(_ x: CGFloat, _ y: CGFloat, _ r: CGFloat) -> CGPath {
  CGPath(ellipseIn: CGRect(x: x - r, y: y - r, width: 2 * r, height: 2 * r), transform: nil)
}
func bloom(_ x: CGFloat, _ y: CGFloat, _ w: CGFloat, _ h: CGFloat, _ rgb: Int, _ opacity: CGFloat) {
  layer(x, y) {
    g.scaleBy(x: w, y: h)
    let ramp = CGGradient(
      colorsSpace: space, colors: [color(rgb, opacity), color(rgb, 0)] as CFArray, locations: nil)!
    g.drawRadialGradient(
      ramp, startCenter: .zero, startRadius: 0, endCenter: .zero, endRadius: 1, options: [])
  }
}
func mirror(_ draw: () -> Void) {
  draw()
  layer(550, 0) {
    g.scaleBy(x: -1, y: 1)
    draw()
  }
}
func curve(
  _ path: CGMutablePath, _ a: CGFloat, _ b: CGFloat, _ c: CGFloat, _ d: CGFloat, _ x: CGFloat,
  _ y: CGFloat
) {
  path.addCurve(to: point(x, y), control1: point(a, b), control2: point(c, d))
}
func clip(_ p: CGPath, _ draw: () -> Void) {
  layer {
    g.addPath(p)
    g.clip()
    draw()
  }
}
let body = CGMutablePath()
body.move(to: point(275, 108))
curve(body, 156, 108, 88, 111, 70, 158)
curve(body, 54, 199, 28, 344, 27, 382)
curve(body, 25, 431, 45, 452, 75, 452)
curve(body, 108, 452, 118, 416, 146, 363)
curve(body, 152, 351, 157, 349, 171, 349)
body.addLine(to: point(379, 349))
curve(body, 393, 349, 398, 351, 404, 363)
curve(body, 432, 416, 442, 452, 475, 452)
curve(body, 505, 452, 525, 431, 523, 382)
curve(body, 522, 344, 496, 199, 480, 158)
curve(body, 462, 111, 394, 108, 275, 108)
body.closeSubpath()
shadow(body, 20, 5)
shade(body, [0x3b4046, 0x22252a, 0x16191c, 0x25282c, 0x43464a], point(275, 130), point(275, 455))
clip(body) {
  mirror {
    layer(74, 310) {
      g.rotate(by: 0.16)
      bloom(0, 0, 65, 227, 0x757b82, 0.57)
      bloom(-38, 0, 27, 198, 0x030609, 0.65)
      bloom(46, 62, 52, 169, 0x0a0b0c, 0.58)
    }
    bloom(86, 459, 62, 35, 0xb1b7bc, 0.28)
    bloom(138, 372, 38, 66, 0x85898c, 0.3)
  }
  bloom(275, 350, 154, 16, 0x83868a, 0.38)
}
rim(body, 0x868b90, 1.2, 0.7)

// Shoulder caps and narrow pearl rail.
shade(
  pill(275, 118, 226, 25, 12), [0xaeafb0, 0xf5f6f6, 0xb6b8ba], point(162, 110), point(388, 110))
mirror {
  let cap = CGMutablePath()
  cap.move(to: point(81, 145))
  curve(cap, 91, 111, 128, 100, 172, 99)
  curve(cap, 186, 98, 195, 106, 207, 110)
  curve(cap, 152, 115, 116, 126, 81, 145)
  cap.closeSubpath()
  shade(cap, [0x797d82, 0xbcc1c5, 0xedeff0, 0xd2d5d7], point(85, 121), point(198, 121))
  clip(cap) { bloom(154, 98, 70, 7, 0xffffff, 0.9) }
  rim(cap, 0x85898e, 0.7)
}
let face = CGMutablePath()
face.move(to: point(82, 143))
curve(face, 121, 113, 167, 110, 275, 110)
curve(face, 383, 110, 429, 113, 468, 143)
curve(face, 488, 198, 470, 255, 428, 311)
curve(face, 413, 331, 401, 336, 378, 336)
face.addLine(to: point(172, 336))
curve(face, 149, 336, 137, 331, 122, 311)
curve(face, 80, 255, 62, 198, 82, 143)
face.closeSubpath()
layer(0, 1.5) { rim(face, 0x686d72, 1, 0.38) }
shade(
  face, [0x81888f, 0x454a50, 0x34383d, 0x292c30, 0x202326, 0x16191c], point(275, 110),
  point(275, 337))
clip(face) {
  bloom(206, 120, 200, 18, 0xd1d7dc, 0.44)
  bloom(150, 164, 170, 146, 0xa5aaaf, 0.13)
  mirror {
    bloom(87, 150, 40, 107, 0x181b1f, 0.58)
    bloom(92, 184, 33, 110, 0xaab2b8, 0.16)
  }
}
rim(face, 0x090b0d, 1, 0.82)

func stick(_ x: CGFloat, _ y: CGFloat) {
  layer(x, y) {
    shade(
      ellipse(0, 0, 49), [0x71767c, 0x34383c, 0x1e2023, 0x383b3e], point(-6, -49), point(7, 49))
    shade(ellipse(0, 1, 44), [0x35393d, 0x1a1d20, 0x141619], point(0, -44), point(0, 45))
    shadow(ellipse(0, 0, 36), 10, 5)
    shade(
      ellipse(0, 0, 34), [0x636970, 0x9ea3a8, 0x757b80, 0x3e4247], point(-31, -9), point(29, 16))
    let cap = ellipse(0, -2, 31)
    shade(cap, [0x676c71, 0x282b2f, 0x0e1012], point(-8, -33), point(5, 29))
    rim(cap, 0x131619, 1.3)
    for r: CGFloat in [26, 27.6, 29.2] { rim(ellipse(0, -2, r), 0x0e1012, 0.6, 0.7) }
    shade(ellipse(0, -2, 24), [0x080a0c, 0x181a1d, 0x767b7f], point(0, -26), point(0, 22))
    shade(ellipse(0, -2, 21.8), [0x474b50, 0x292c30, 0x212428], point(-4, -24), point(4, 19))
    bloom(3, 13, 18, 9, 0x70757a, 0.19)
  }
}
stick(141, 206)
stick(335, 276)

func button(_ x: CGFloat, _ y: CGFloat, _ r: CGFloat, _ draw: () -> Void) {
  layer(x, y) {
    shadow(ellipse(0, 0, r + 1), 5, 3)
    let top = ellipse(0, -1, r)
    shade(top, [0x666b70, 0x464a4f, 0x24272b], point(-4, -r), point(4, r))
    rim(top, 0x080a0c, 1.4)
    bloom(-r * 0.18, -r * 0.76, r * 0.69, r * 0.16, 0xd1d5da, 0.21)
    layer(0, -1) { draw() }
  }
}
func letter(_ label: String, _ size: CGFloat, _ tint: NSColor) {
  layer {
    g.scaleBy(x: 1, y: -1)
    let font = NSFont.systemFont(ofSize: size, weight: .medium)
    let str = NSAttributedString(string: label, attributes: [.font: font, .foregroundColor: tint])
    str.draw(at: point(-str.size().width / 2, -str.size().height / 2))
  }
}
for (x, y, key) in [(403, 171, "X"), (443, 206, "A"), (363, 206, "Y"), (403, 241, "B")] {
  button(CGFloat(x), CGFloat(y), 19.6) { letter(key, 19, .init(white: 0.92, alpha: 1)) }
}
for x: CGFloat in [215, 335] {
  button(x, 168, 11.8) {
    fill(pill(0, 0, 12, 2.5, 0.6), 0x0c0d0f)
    if x > 275 { fill(pill(0, 0, 2.5, 12, 0.6), 0x0c0d0f) }
  }
}
func square(_ x: CGFloat, _ y: CGFloat) {
  let p = pill(x, y, 21, 21, 4)
  shade(p, [0x494d52, 0x24272a], point(x, y - 11), point(x, y + 11))
  rim(p, 0x090b0c, 1.4)
}
square(245, 206)
rim(ellipse(245, 206, 7), 0x17191b, 1.4)
button(305, 207, 12.8) {
  let house = CGMutablePath()
  house.addLines(between: [
    point(-8, 0), point(0, -7), point(8, 0), point(6, 0), point(6, 5), point(-6, 5), point(-6, 0),
  ])
  fill(house, 0x0a0b0c)
  fill(pill(0, 1, 5, 4, 0.4), 0x50555b)
}
square(275, 313)
layer(275, 313) { letter("C", 15, .init(white: 0.04, alpha: 1)) }

layer(203, 276) {
  let cross = CGMutablePath()
  cross.addLines(between: [
    point(-12, -38), point(12, -38), point(12, -12), point(38, -12),
    point(38, 12), point(12, 12), point(12, 38), point(-12, 38),
    point(-12, 12), point(-38, 12), point(-38, -12), point(-12, -12),
  ])
  cross.closeSubpath()
  g.setLineJoin(.round)
  shadow(cross, 7, 4)
  rim(cross, 0x08090b, 6)
  layer(0, -1) {
    shade(cross, [0x55595d, 0x272a2e, 0x44484c], point(-15, -38), point(15, 38))
    rim(cross, 0x1d1f23, 2)
    for _ in 0..<4 {
      g.rotate(by: .pi / 2)
      let arrow = CGMutablePath()
      arrow.addLines(between: [point(0, -28), point(-3, -23), point(3, -23)])
      fill(arrow, 0xbec1c4)
      fill(pill(0, -36, 20, 1.5, 0.6), 0xbac0c5, 0.52)
    }
  }
}
NSGraphicsContext.restoreGraphicsState()
let png = image.representation(using: .png, properties: [:])!
try png.write(to: URL(fileURLWithPath: "docs/controller.png"), options: .atomic)
