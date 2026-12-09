import AppKit
import Testing

@testable import PlainOpenPDF

/// Makes a PDF whose only page is a picture of text, like a scan.
enum ScannedPDF {
    static func write(lines: [String], to url: URL) throws {
        // US Letter at 200 pixels per inch.
        let width = 1700
        let height = 2200
        let bitmap = try #require(
            NSBitmapImageRep(
                bitmapDataPlanes: nil, pixelsWide: width, pixelsHigh: height, bitsPerSample: 8,
                samplesPerPixel: 4, hasAlpha: true, isPlanar: false, colorSpaceName: .deviceRGB,
                bytesPerRow: 0, bitsPerPixel: 0))
        let drawing = try #require(NSGraphicsContext(bitmapImageRep: bitmap))
        NSGraphicsContext.saveGraphicsState()
        NSGraphicsContext.current = drawing
        NSColor.white.setFill()
        NSRect(x: 0, y: 0, width: width, height: height).fill()
        let attributes: [NSAttributedString.Key: Any] = [
            .font: NSFont(name: "Times New Roman", size: 44) ?? NSFont.systemFont(ofSize: 44),
            .foregroundColor: NSColor.black,
        ]
        for (index, line) in lines.enumerated() {
            line.draw(at: NSPoint(x: 200, y: height - 300 - index * 90), withAttributes: attributes)
        }
        NSGraphicsContext.restoreGraphicsState()
        let image = try #require(bitmap.cgImage)

        var box = CGRect(x: 0, y: 0, width: 612, height: 792)
        let pdf = try #require(CGContext(url as CFURL, mediaBox: &box, nil))
        pdf.beginPDFPage(nil)
        pdf.draw(image, in: box)
        pdf.endPDFPage()
        pdf.closePDF()
    }
}

@MainActor
struct TextRecognitionTests {
    @Test func recognizesAndFindsTextOnAScannedPage() async throws {
        let url = FileManager.default.temporaryDirectory.appendingPathComponent("scan-\(UUID().uuidString).pdf")
        defer { try? FileManager.default.removeItem(at: url) }
        try ScannedPDF.write(lines: ["The quick brown fox", "jumps over the lazy dog"], to: url)

        // The page has a picture and no text of its own.
        let document = try EngineDocument.open(data: Data(contentsOf: url))
        #expect(try document.words(page: 0).isEmpty)

        let session = DocumentSession(url: url)
        await session.open()
        #expect(session.phase == .ready)
        session.recognizeCurrentPage()
        await session.recognitionTask?.value
        let text = TextService.text(of: session.recognizedWords[0] ?? []).lowercased()
        print("RECOGNIZED \(text)")
        #expect(text.contains("quick"))
        #expect(text.contains("lazy dog"))

        // Recognized text can be selected and searched like a page's own.
        #expect(await session.words(forPage: 0).isEmpty == false)
        session.search(for: "brown fox")
        await session.searchTask?.value
        #expect(session.searchHits.count == 1)
    }
}
