// Render the website mark at the standard macOS icon sizes.
import AppKit

guard CommandLine.arguments.count == 2 else { fatalError("Expected an output .icns path") }
let output = URL(fileURLWithPath: CommandLine.arguments[1])
let files = FileManager.default
let set = files.temporaryDirectory.appendingPathComponent(UUID().uuidString + ".iconset")
try files.createDirectory(at: set, withIntermediateDirectories: false)
defer { try? files.removeItem(at: set) }

let source = try String(contentsOfFile: "web/favicon.svg", encoding: .utf8)
let svg = source.replacingOccurrences(of: "<svg ", with: "<svg width=\"1024\" height=\"1024\" ")
guard let icon = NSImage(data: Data(svg.utf8)) else { fatalError("Cannot read web/favicon.svg") }
for points in [16, 32, 128, 256, 512] {
    for scale in [1, 2] {
        let pixels = points * scale
        guard let bitmap = NSBitmapImageRep(bitmapDataPlanes: nil, pixelsWide: pixels, pixelsHigh: pixels,
            bitsPerSample: 8, samplesPerPixel: 4, hasAlpha: true, isPlanar: false,
            colorSpaceName: .deviceRGB, bytesPerRow: 0, bitsPerPixel: 32),
            let context = NSGraphicsContext(bitmapImageRep: bitmap) else { fatalError("Cannot draw icon") }
        let box = NSRect(x: 0, y: 0, width: CGFloat(pixels), height: CGFloat(pixels))
        let pad = (box.width * 0.10).rounded()
        NSGraphicsContext.saveGraphicsState()
        NSGraphicsContext.current = context
        context.cgContext.clear(box)
        icon.draw(in: box.insetBy(dx: pad, dy: pad), from: .zero, operation: .sourceOver, fraction: 1)
        NSGraphicsContext.restoreGraphicsState()
        guard let png = bitmap.representation(using: .png, properties: [:]),
              let center = bitmap.colorAt(x: pixels / 2, y: pixels / 2), center.alphaComponent > 0
            else { fatalError("Empty icon image") }
        let suffix = scale == 1 ? "" : "@2x"
        try png.write(to: set.appendingPathComponent("icon_\(points)x\(points)\(suffix).png"))
    }
}

let convert = Process()
convert.executableURL = URL(fileURLWithPath: "/usr/bin/iconutil")
convert.arguments = ["-c", "icns", "-o", output.path, set.path]
try convert.run()
convert.waitUntilExit()
guard convert.terminationStatus == 0 else { throw CocoaError(.fileWriteUnknown) }
