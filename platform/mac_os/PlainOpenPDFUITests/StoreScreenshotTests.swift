import XCTest

/// Takes the Mac App Store pictures of the real app showing invented sample
/// PDFs. It runs only when `POPDF_STORE_SHOTS` names the folder that holds
/// the samples (pass it to `xcodebuild` as `TEST_RUNNER_POPDF_STORE_SHOTS`),
/// and it takes over the screen for about a minute. Each picture is kept as a
/// test attachment named like `01-reading`.
final class StoreScreenshotTests: XCTestCase {
    override func setUpWithError() throws {
        continueAfterFailure = false
    }

    @MainActor
    func testStoreScreenshots() throws {
        let samples = ProcessInfo.processInfo.environment["POPDF_STORE_SHOTS"] ?? ""
        try XCTSkipIf(samples.isEmpty, "POPDF_STORE_SHOTS is not set.")
        let app = XCUIApplication()
        app.launchArguments = [
            "-ApplePersistenceIgnoreState", "YES",
            "-NSRequiresAquaSystemAppearance", "YES",
        ]
        app.launch()

        open("\(samples)/Annual Report 2026.pdf", in: app)
        let report = window(titled: "Annual Report", in: app)
        XCTAssertTrue(report.waitForExistence(timeout: 15))
        resize(report)
        app.radioButtons["Bookmarks"].firstMatch.click()
        settle(2)
        keep(report, as: "01-reading", in: app)

        let search = app.searchFields.firstMatch
        search.click()
        search.typeText("harvest\n")
        settle(3)
        keep(report, as: "02-search", in: app)

        search.click()
        search.typeKey("a", modifierFlags: .command)
        search.typeKey(.delete, modifierFlags: [])
        app.radioButtons["Pages"].firstMatch.click()
        app.typeKey(.rightArrow, modifierFlags: .command)
        settle(3)
        keep(report, as: "03-pages", in: app)

        app.activate()
        app.radioButtons["Notes"].firstMatch.click()
        let notes = app.textViews["Notes"].firstMatch
        XCTAssertTrue(notes.waitForExistence(timeout: 5))
        notes.click()
        notes.typeText(
            "Annual meeting: last Sunday of January, in the garden shed.\n\n"
                + "- Check the harvest totals on page 3 against the shed log.\n"
                + "- Ask about a second water butt.\n")
        settle(2)
        keep(report, as: "04-notes", in: app)

        open("\(samples)/Scanned Handbook.pdf", in: app)
        let scan = window(titled: "Scanned Handbook", in: app)
        XCTAssertTrue(scan.waitForExistence(timeout: 15))
        resize(scan)
        app.menuBars.menuBarItems["Tools"].click()
        app.menuItems["Recognize Text on This Page"].click()
        settle(12)
        let scanSearch = scan.searchFields.firstMatch
        scanSearch.click()
        scanSearch.typeText("tools\n")
        settle(3)
        keep(scan, as: "05-text-recognition", in: app)
    }

    @MainActor
    private func window(titled title: String, in app: XCUIApplication) -> XCUIElement {
        app.windows.matching(NSPredicate(format: "title CONTAINS %@", title)).firstMatch
    }

    /// Opens a sample through the Open panel, as a user would, so the
    /// sandboxed app is given access to it.
    @MainActor
    private func open(_ path: String, in app: XCUIApplication) {
        app.typeKey("o", modifierFlags: .command)
        settle(2)
        app.typeKey("g", modifierFlags: [.command, .shift])
        settle(1)
        app.typeText(path)
        settle(1)
        app.typeKey(.return, modifierFlags: [])
        settle(2)
        app.typeKey(.return, modifierFlags: [])
        settle(3)
    }

    /// Drags the window's corner so its content is 1280 x 800 points.
    @MainActor
    private func resize(_ window: XCUIElement) {
        // XCUITest cannot resize a window by dragging its edge on this
        // macOS, so the script that starts this test sets each window to
        // 1280 x 800 points from outside. Wait here until it has.
        for _ in 0..<20 where abs(window.frame.width - 1280) >= 3 {
            settle(1)
        }
        XCTAssertEqual(window.frame.width, 1280, accuracy: 3)
        XCTAssertEqual(window.frame.height, 800, accuracy: 3)
    }

    @MainActor
    private func keep(_ window: XCUIElement, as name: String, in app: XCUIApplication) {
        // A window that is not in front is drawn dimmed.
        app.activate()
        settle(1)
        let attachment = XCTAttachment(screenshot: window.screenshot())
        attachment.name = name
        attachment.lifetime = .keepAlways
        add(attachment)
    }

    private func settle(_ seconds: TimeInterval) {
        Thread.sleep(forTimeInterval: seconds)
    }
}
