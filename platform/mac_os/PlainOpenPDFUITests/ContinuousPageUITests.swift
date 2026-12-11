import XCTest

/// Drives File > Save as One Continuous Page… in the real app: opens a
/// three-page PDF, saves the joined copy through the save panel, and checks
/// that the copy opens with one page while the original keeps its three.
final class ContinuousPageUITests: XCTestCase {
    private var folder: URL!

    override func setUpWithError() throws {
        continueAfterFailure = false
        folder = FileManager.default.temporaryDirectory
            .appendingPathComponent("popdf-ui-\(UUID().uuidString)")
        try FileManager.default.createDirectory(at: folder, withIntermediateDirectories: true)
    }

    override func tearDownWithError() throws {
        try? FileManager.default.removeItem(at: folder)
    }

    @MainActor
    func testSavesAPagedPDFAsOneContinuousPage() throws {
        let original = folder.appendingPathComponent("Paged.pdf")
        let before = Self.pagedPDF(pages: ["Page one", "Page two", "Page three"])
        try before.write(to: original)

        let app = XCUIApplication()
        app.launchArguments = ["-ApplePersistenceIgnoreState", "YES"]
        app.launch()
        defer { app.terminate() }

        // Open the paged file through the Open panel, as a user would.
        app.typeKey("o", modifierFlags: .command)
        goToFolder(original.path, in: app)
        app.typeKey(.return, modifierFlags: [])
        XCTAssertTrue(window(titled: "Paged", in: app).waitForExistence(timeout: 15))
        XCTAssertTrue(app.staticTexts["of 3"].firstMatch.waitForExistence(timeout: 10))

        // Save the continuous copy beside it, under the suggested name.
        // A click in the window first: after only typed keys, the menu bar
        // does not answer the test's click.
        app.radioButtons["Pages"].firstMatch.click()
        app.menuBars.menuBarItems["File"].click()
        app.menuItems["Save as One Continuous Page…"].click()
        goToFolder(folder.path, in: app)
        app.typeKey(.return, modifierFlags: [])

        // The copy opens by itself, as one page.
        XCTAssertTrue(window(titled: "Paged - continuous", in: app).waitForExistence(timeout: 20))
        XCTAssertTrue(app.staticTexts["of 1"].firstMatch.waitForExistence(timeout: 10))

        // The copy is a new PDF file, and the original is untouched.
        let copy = folder.appendingPathComponent("Paged - continuous.pdf")
        let joined = try Data(contentsOf: copy)
        XCTAssertTrue(joined.starts(with: Data("%PDF".utf8)))
        XCTAssertNotEqual(joined, before)
        XCTAssertEqual(try Data(contentsOf: original), before)
    }

    /// A small PDF with one US Letter page per line of text. Git ignores PDF
    /// files in this repository, so the sample is written here.
    private static func pagedPDF(pages: [String]) -> Data {
        let kids = pages.indices.map { "\(4 + 2 * $0) 0 R" }.joined(separator: " ")
        var objects = [
            "<< /Type /Catalog /Pages 2 0 R >>",
            "<< /Type /Pages /Kids [\(kids)] /Count \(pages.count) >>",
            "<< /Type /Font /Subtype /Type1 /BaseFont /Helvetica >>",
        ]
        for (index, text) in pages.enumerated() {
            let stream = "BT /F1 24 Tf 72 700 Td (\(text)) Tj ET"
            objects.append(
                "<< /Type /Page /Parent 2 0 R /MediaBox [0 0 612 792] "
                    + "/Resources << /Font << /F1 3 0 R >> >> /Contents \(5 + 2 * index) 0 R >>")
            objects.append("<< /Length \(stream.utf8.count) >>\nstream\n\(stream)\nendstream")
        }
        var file = "%PDF-1.4\n"
        var offsets: [Int] = []
        for (index, object) in objects.enumerated() {
            offsets.append(file.utf8.count)
            file += "\(index + 1) 0 obj\n\(object)\nendobj\n"
        }
        let table = file.utf8.count
        file += "xref\n0 \(objects.count + 1)\n0000000000 65535 f \n"
        for offset in offsets {
            file += String(format: "%010d 00000 n \n", offset)
        }
        file += "trailer\n<< /Size \(objects.count + 1) /Root 1 0 R >>\nstartxref\n\(table)\n%%EOF\n"
        return Data(file.utf8)
    }

    @MainActor
    private func window(titled title: String, in app: XCUIApplication) -> XCUIElement {
        app.windows.matching(NSPredicate(format: "title CONTAINS %@", title)).firstMatch
    }

    /// Types a path into the Go to Folder sheet of an open or save panel.
    @MainActor
    private func goToFolder(_ path: String, in app: XCUIApplication) {
        Thread.sleep(forTimeInterval: 2)
        app.typeKey("g", modifierFlags: [.command, .shift])
        Thread.sleep(forTimeInterval: 1)
        app.typeText(path)
        Thread.sleep(forTimeInterval: 1)
        app.typeKey(.return, modifierFlags: [])
        Thread.sleep(forTimeInterval: 2)
    }
}
