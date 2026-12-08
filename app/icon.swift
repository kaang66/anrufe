// Zeichnet das App-Symbol (abgerundetes Quadrat, gruener Verlauf, Telefonhoerer) in allen Groessen
// nach build/Anrufe.iconset. Danach: iconutil -c icns build/Anrufe.iconset
import AppKit

func zeichne(_ px: Int) -> NSImage {
    let img = NSImage(size: NSSize(width: px, height: px))
    img.lockFocus()
    let r = NSRect(x: 0, y: 0, width: px, height: px)
    let inset = CGFloat(px) * 0.09          // Apple-Symbole haben Luft zum Rand
    let q = r.insetBy(dx: inset, dy: inset)
    let pfad = NSBezierPath(roundedRect: q, xRadius: q.width * 0.2237, yRadius: q.width * 0.2237)
    let grad = NSGradient(colors: [NSColor(red: 0.22, green: 0.86, blue: 0.62, alpha: 1),
                                   NSColor(red: 0.05, green: 0.42, blue: 0.28, alpha: 1)])!
    grad.draw(in: pfad, angle: -70)
    // feiner Innenrand
    NSColor.white.withAlphaComponent(0.18).setStroke()
    pfad.lineWidth = max(1, CGFloat(px) / 200)
    pfad.stroke()
    // Telefonhoerer
    let cfg = NSImage.SymbolConfiguration(pointSize: CGFloat(px) * 0.46, weight: .semibold)
    if let sym = NSImage(systemSymbolName: "phone.fill", accessibilityDescription: nil)?.withSymbolConfiguration(cfg) {
        let s = sym.size
        let ziel = NSRect(x: (CGFloat(px) - s.width) / 2, y: (CGFloat(px) - s.height) / 2 - CGFloat(px) * 0.01, width: s.width, height: s.height)
        // Schatten
        let sch = NSShadow(); sch.shadowColor = NSColor.black.withAlphaComponent(0.25); sch.shadowBlurRadius = CGFloat(px) * 0.02; sch.shadowOffset = NSSize(width: 0, height: -CGFloat(px) * 0.01)
        sch.set()
        let weiss = sym.copy() as! NSImage
        weiss.lockFocus(); NSColor.white.set(); NSRect(origin: .zero, size: s).fill(using: .sourceAtop); weiss.unlockFocus()
        weiss.draw(in: ziel)
    }
    img.unlockFocus()
    return img
}

let ordner = "build/Anrufe.iconset"
try? FileManager.default.createDirectory(atPath: ordner, withIntermediateDirectories: true)
for (name, px) in [("icon_16x16", 16), ("icon_16x16@2x", 32), ("icon_32x32", 32), ("icon_32x32@2x", 64),
                   ("icon_128x128", 128), ("icon_128x128@2x", 256), ("icon_256x256", 256), ("icon_256x256@2x", 512),
                   ("icon_512x512", 512), ("icon_512x512@2x", 1024)] {
    let img = zeichne(px)
    guard let tiff = img.tiffRepresentation, let rep = NSBitmapImageRep(data: tiff) else { continue }
    rep.size = NSSize(width: px, height: px)
    guard let png = rep.representation(using: .png, properties: [:]) else { continue }
    try? png.write(to: URL(fileURLWithPath: "\(ordner)/\(name).png"))
}
print("iconset fertig")
