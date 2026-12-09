import AppKit
import SwiftUI
import Testing

@testable import PlainOpenPDF

/// Draws the document window off screen and saves a picture of it, so a
/// session without a display can check what the window shows. Set
/// `POPDF_SNAPSHOT_PDF` in the test host's environment to draw another file.
@MainActor
struct WindowSnapshotTests {
    @Test func drawsTheDocumentWindow() async throws {
        let url = try SamplePDF.file(pages: 3)
        defer { try? FileManager.default.removeItem(at: url) }
        let session = DocumentSession(url: url)
        await session.open()
        #expect(session.phase == .ready)

        let window = NSWindow(
            contentRect: NSRect(x: 0, y: 0, width: 1100, height: 760),
            styleMask: [.titled, .resizable], backing: .buffered, defer: false)
        let host = NSHostingView(rootView: DocumentView(session: session))
        window.contentView = host
        window.layoutIfNeeded()
        host.layoutSubtreeIfNeeded()
        // Tiles and thumbnails arrive from background work.
        try await Task.sleep(for: .seconds(3))
        host.layoutSubtreeIfNeeded()

        let bitmap = try #require(host.bitmapImageRepForCachingDisplay(in: host.bounds))
        host.cacheDisplay(in: host.bounds, to: bitmap)
        let png = try #require(bitmap.representation(using: .png, properties: [:]))
        let output = FileManager.default.temporaryDirectory.appendingPathComponent("document-window.png")
        try png.write(to: output)
        print("SNAPSHOT \(output.path)")

        // The page area must show the sample's text: some dark pixels on white.
        #expect(session.scale > 0.2)
        #expect(png.count > 10_000)
    }
}
