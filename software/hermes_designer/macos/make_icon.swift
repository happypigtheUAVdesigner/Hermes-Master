// Renders the app icon (1024 px PNG): a swept blended-wing silhouette over a dark gradient.
import Cocoa

let size = 1024.0
let img = NSImage(size: NSSize(width: size, height: size))
img.lockFocus()
let rect = NSRect(x: 0, y: 0, width: size, height: size).insetBy(dx: 100, dy: 100)
let bg = NSBezierPath(roundedRect: rect, xRadius: 185, yRadius: 185)
NSGradient(starting: NSColor(calibratedRed: 0.10, green: 0.16, blue: 0.30, alpha: 1),
           ending: NSColor(calibratedRed: 0.04, green: 0.06, blue: 0.12, alpha: 1))!.draw(in: bg, angle: -90)
// grid lines
NSColor(calibratedWhite: 1, alpha: 0.06).setStroke()
for i in stride(from: 200.0, through: 824.0, by: 78.0) {
    let p = NSBezierPath(); p.move(to: NSPoint(x: i, y: 130)); p.line(to: NSPoint(x: i, y: 894)); p.lineWidth = 3; p.stroke()
    let q = NSBezierPath(); q.move(to: NSPoint(x: 130, y: i)); q.line(to: NSPoint(x: 894, y: i)); q.lineWidth = 3; q.stroke()
}
// BWB planform, nose up
let w = NSBezierPath()
w.move(to: NSPoint(x: 512, y: 820))
w.curve(to: NSPoint(x: 590, y: 600), controlPoint1: NSPoint(x: 560, y: 790), controlPoint2: NSPoint(x: 585, y: 700))
w.line(to: NSPoint(x: 850, y: 380))
w.line(to: NSPoint(x: 840, y: 330))
w.line(to: NSPoint(x: 590, y: 400))
w.line(to: NSPoint(x: 560, y: 250))
w.line(to: NSPoint(x: 464, y: 250))
w.line(to: NSPoint(x: 434, y: 400))
w.line(to: NSPoint(x: 184, y: 330))
w.line(to: NSPoint(x: 174, y: 380))
w.line(to: NSPoint(x: 434, y: 600))
w.curve(to: NSPoint(x: 512, y: 820), controlPoint1: NSPoint(x: 439, y: 700), controlPoint2: NSPoint(x: 464, y: 790))
w.close()
NSGradient(starting: NSColor(calibratedRed: 0.45, green: 0.72, blue: 1.0, alpha: 1),
           ending: NSColor(calibratedRed: 0.18, green: 0.45, blue: 0.95, alpha: 1))!.draw(in: w, angle: -90)
// CG marker
let cg = NSRect(x: 512 - 42, y: 470 - 42, width: 84, height: 84)
NSColor.white.setFill(); NSBezierPath(ovalIn: cg).fill()
NSColor(calibratedRed: 0.08, green: 0.12, blue: 0.22, alpha: 1).setFill()
let q1 = NSBezierPath(); q1.move(to: NSPoint(x: 512, y: 470)); q1.appendArc(withCenter: NSPoint(x: 512, y: 470), radius: 42, startAngle: 90, endAngle: 180); q1.close(); q1.fill()
let q2 = NSBezierPath(); q2.move(to: NSPoint(x: 512, y: 470)); q2.appendArc(withCenter: NSPoint(x: 512, y: 470), radius: 42, startAngle: 270, endAngle: 360); q2.close(); q2.fill()
img.unlockFocus()
let rep = NSBitmapImageRep(data: img.tiffRepresentation!)!
try! rep.representation(using: .png, properties: [:])!.write(to: URL(fileURLWithPath: CommandLine.arguments[1]))
