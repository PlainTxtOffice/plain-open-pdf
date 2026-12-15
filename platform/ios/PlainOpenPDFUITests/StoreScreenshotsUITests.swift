import XCTest

/// Captures the App Store screenshots in the Simulator; see
/// references/screenshots.md in the ios-dev plugin's app-store-release skill.
///
/// Skipped unless the test runner's environment sets `CAPTURE_STORE_SCREENSHOTS=1`
/// (`scripts/capture-store-screenshots.sh` sets it). Each screenshot is a test
/// attachment named `NN-screen`, in the order the store page shows them.
///
/// The document is a made-up garden report written by
/// `scripts/make-store-sample.swift`, so no real document appears on the store
/// page. Run that script on the Mac first; the app opens it with the Debug-only
/// `-openFile` launch argument, and a Debug build shows nothing else that a
/// Release build hides.
@MainActor
final class StoreScreenshotsUITests: XCTestCase {
    private static let sample = "/tmp/pop-store-sample/Garden Report 2026.pdf"
    private let app = XCUIApplication()

    override func setUp() async throws {
        continueAfterFailure = false
        #if targetEnvironment(simulator)
            guard ProcessInfo.processInfo.environment["CAPTURE_STORE_SCREENSHOTS"] == "1" else {
                throw XCTSkip("Set TEST_RUNNER_CAPTURE_STORE_SCREENSHOTS=1 to capture store screenshots.")
            }
        #else
            throw XCTSkip("Store screenshots are captured in the Simulator only.")
        #endif
    }

    func testCaptureStoreScreenshots() throws {
        #if DEBUG
            XCTAssertTrue(
                FileManager.default.fileExists(atPath: Self.sample),
                "Run scripts/make-store-sample.swift on the Mac first")
            XCUIDevice.shared.orientation = .portrait
            // The light set is 01 to 05 and the dark set 11 to 15, so the
            // owner can choose which to upload. The capture script sets light
            // appearance; the test switches the Simulator to dark itself and
            // puts it back.
            defer { XCUIDevice.shared.appearance = .light }
            for (appearance, first) in [(XCUIDevice.Appearance.light, 1), (.dark, 11)] {
                XCUIDevice.shared.appearance = appearance
                try captureScreens(numberedFrom: first, suffix: appearance == .dark ? "-dark" : "")
                app.terminate()
            }
        #else
            throw XCTSkip("the -openFile launch argument exists only in Debug builds")
        #endif
    }

    /// Opens the sample and captures the five store screens, numbered from
    /// `first`.
    private func captureScreens(numberedFrom first: Int, suffix: String) throws {
        func capture(_ offset: Int, _ name: String) {
            self.capture(String(format: "%02d-%@%@", first + offset, name, suffix))
        }
        #if DEBUG
            app.launchArguments = ["-openFile", Self.sample]
            app.launch()

            // Reading: the first page, drawn.
            XCTAssertTrue(app.staticTexts["Page 1 of 5"].waitForExistence(timeout: 30))
            settle(seconds: 3)
            capture(0, "reading")

            // Page thumbnails beside the document.
            tap(app.buttons["Pages"])
            XCTAssertTrue(app.descendants(matching: .any)["Go to page 5"].firstMatch.waitForExistence(timeout: 15))
            settle(seconds: 3)
            capture(1, "pages")
            tap(app.buttons["Pages"])

            // Search as you type, with the matches marked.
            tap(app.buttons["Search"])
            let field = app.textFields["searchField"]
            XCTAssertTrue(field.waitForExistence(timeout: 10))
            field.typeText("rain")
            let found = app.staticTexts["searchStatus"]
            let finished = expectation(
                for: NSPredicate(format: "label MATCHES %@", "1 of [0-9]+"), evaluatedWith: found)
            wait(for: [finished], timeout: 30)
            hideKeyboard()
            settle(seconds: 2)
            capture(2, "search")
            tap(app.buttons["Close Search"])

            // Notes saved inside the PDF.
            tap(app.buttons["Notes"])
            let notes = app.textViews["notesField"]
            XCTAssertTrue(notes.waitForExistence(timeout: 10))
            notes.tap()
            notes.typeText(
                "Ask the committee about the fourth rain tank before the March work day.\n\nMove the early greens to the raised beds by the shed."
            )
            hideKeyboard()
            settle()
            capture(3, "notes")
            tap(app.buttons["Notes"])

            // Press and hold on text to select and copy it.
            let page = app.descendants(matching: .any)["Page 1"].firstMatch
            XCTAssertTrue(page.waitForExistence(timeout: 10))
            let start = page.coordinate(withNormalizedOffset: CGVector(dx: 0.13, dy: 0.475))
            let end = page.coordinate(withNormalizedOffset: CGVector(dx: 0.86, dy: 0.53))
            start.press(forDuration: 1, thenDragTo: end)
            XCTAssertTrue(app.buttons["copySelection"].waitForExistence(timeout: 10))
            settle()
            capture(4, "select")
        #endif
    }

    // MARK: Helpers

    /// Taps a control. The search bar's small buttons exist but report that
    /// they cannot be hit, so those are tapped where they are.
    private func tap(_ element: XCUIElement) {
        XCTAssertTrue(element.waitForExistence(timeout: 10), "\(element) did not appear")
        if element.isHittable {
            element.tap()
        } else {
            element.coordinate(withNormalizedOffset: CGVector(dx: 0.5, dy: 0.5)).tap()
        }
    }

    /// Closes the on-screen keyboard with its own key, when it is on screen.
    /// With the Mac's keyboard connected the Simulator keeps its keys below
    /// the window, out of sight, and there is nothing to close.
    private func hideKeyboard() {
        let hide = app.keyboards.buttons["Hide keyboard"]
        guard hide.exists, app.windows.firstMatch.frame.contains(hide.frame) else { return }
        hide.coordinate(withNormalizedOffset: CGVector(dx: 0.5, dy: 0.5)).tap()
    }

    /// Lets drawing, animations and the keyboard finish before a capture.
    private func settle(seconds: TimeInterval = 1.5) {
        Thread.sleep(forTimeInterval: seconds)
    }

    private func capture(_ name: String) {
        let attachment = XCTAttachment(screenshot: XCUIScreen.main.screenshot())
        attachment.name = name
        attachment.lifetime = .keepAlways
        add(attachment)
    }
}
