import XCTest

/// Walks through the typical flow at a pace a viewer can follow, for the screen
/// recording App Review asks new apps for; see references/review-video.md in
/// the ios-dev plugin's app-store-release skill.
///
/// `testSimulatorWalkthrough` is the take `scripts/record-review-video.sh`
/// records. It is skipped unless the test runner's environment sets
/// `RECORD_REVIEW_VIDEO=1`, so ordinary test runs stay fast. The app is a paid
/// download with nothing to buy inside it, so the walkthrough has no purchase.
///
/// It opens only the made-up garden report from `scripts/make-store-sample.swift`
/// and a scanned copy of its first page, both in `/tmp/pop-store-sample/`, with
/// the Debug-only `-openFile` launch argument. That keeps the Files picker, which
/// can show other apps' files on the installed Simulator, out of the video. The
/// sample script writes both; run it on the Mac first.
@MainActor
final class AppReviewWalkthroughUITests: XCTestCase {
    private static let sample = "/tmp/pop-store-sample/Garden Report 2026.pdf"
    private static let scan = "/tmp/pop-store-sample/Garden Report Scan.pdf"
    private let app = XCUIApplication()

    override func setUp() async throws {
        continueAfterFailure = false
    }

    func testSimulatorWalkthrough() throws {
        #if targetEnvironment(simulator) && DEBUG
            guard ProcessInfo.processInfo.environment["RECORD_REVIEW_VIDEO"] == "1" else {
                throw XCTSkip("Run scripts/record-review-video.sh to record the review video.")
            }
            for file in [Self.sample, Self.scan] {
                XCTAssertTrue(
                    FileManager.default.fileExists(atPath: file),
                    "Run scripts/make-store-sample.swift first: \(file)")
            }
            XCUIDevice.shared.orientation = .portrait
            showHomeScreen()
            readAndSearch()
            keepNotes()
            selectText()
            recognizeScannedPage()
            showAboutAndFeedback()
        #else
            throw XCTSkip("The walkthrough runs in a Debug build in the Simulator.")
        #endif
    }

    /// The empty home screen: Open and Send Feedback.
    private func showHomeScreen() {
        app.launch()
        XCTAssertTrue(app.buttons["homeSendFeedbackButton"].waitForExistence(timeout: 20))
        pause(4)
        app.terminate()
    }

    /// Reading, page thumbnails, bookmarks and search.
    private func readAndSearch() {
        app.launchArguments = ["-openFile", Self.sample]
        app.launch()
        XCTAssertTrue(app.staticTexts["Page 1 of 5"].waitForExistence(timeout: 30))
        pause(3)
        for _ in 0..<3 {
            app.swipeUp()
            pause(1.5)
        }

        tap(app.buttons["Pages"])
        let lastPage = app.descendants(matching: .any)["Go to page 5"].firstMatch
        XCTAssertTrue(lastPage.waitForExistence(timeout: 15))
        pause(2)
        tap(app.descendants(matching: .any)["Go to page 1"].firstMatch)
        pause(2)
        tap(app.buttons["Bookmarks"])
        pause(2.5)
        tap(app.buttons["Bookmarks"])
        pause(1)

        tap(app.buttons["Search"])
        let field = app.textFields["searchField"]
        XCTAssertTrue(field.waitForExistence(timeout: 10))
        for letter in "rain" {
            field.typeText(String(letter))
            pause(0.4)
        }
        let status = app.staticTexts["searchStatus"]
        wait(
            for: [expectation(for: NSPredicate(format: "label MATCHES %@", "1 of [0-9]+"), evaluatedWith: status)],
            timeout: 30)
        hideKeyboard()
        pause(2.5)
        tap(app.buttons["Next Match"])
        pause(2.5)
        tap(app.buttons["Next Match"])
        pause(2.5)
        tap(app.buttons["Close Search"])
        pause(1.5)
    }

    /// Notes kept inside the PDF, then Save.
    private func keepNotes() {
        tap(app.buttons["Notes"])
        let notes = app.textViews["notesField"]
        XCTAssertTrue(notes.waitForExistence(timeout: 10))
        notes.tap()
        notes.typeText("Ask the committee about the fourth rain tank before the March work day.")
        hideKeyboard()
        pause(2.5)
        tap(app.buttons["More"])
        pause(1.5)
        tap(app.buttons["Save"])
        let ok = app.alerts.buttons["OK"]
        XCTAssertTrue(ok.waitForExistence(timeout: 20), "No notice after saving")
        pause(3)
        ok.tap()
        pause(1)
        tap(app.buttons["Notes"])
        pause(1.5)
    }

    /// Press and hold on text, drag to select it, then Copy.
    private func selectText() {
        // Search left the document on a later page; go back to the first.
        tap(app.buttons["Pages"])
        tap(app.descendants(matching: .any)["Go to page 1"].firstMatch)
        pause(1)
        tap(app.buttons["Pages"])
        XCTAssertTrue(app.staticTexts["Page 1 of 5"].waitForExistence(timeout: 10))
        pause(1.5)
        let page = app.descendants(matching: .any)["Page 1"].firstMatch
        XCTAssertTrue(page.waitForExistence(timeout: 10))
        let start = page.coordinate(withNormalizedOffset: CGVector(dx: 0.13, dy: 0.475))
        let end = page.coordinate(withNormalizedOffset: CGVector(dx: 0.86, dy: 0.53))
        start.press(forDuration: 1, thenDragTo: end)
        let copy = app.buttons["copySelection"]
        XCTAssertTrue(copy.waitForExistence(timeout: 10))
        pause(3)
        copy.tap()
        pause(2)

        // Select the title and replace it.
        let titleStart = page.coordinate(withNormalizedOffset: CGVector(dx: 0.13, dy: 0.085))
        let titleEnd = page.coordinate(withNormalizedOffset: CGVector(dx: 0.55, dy: 0.095))
        titleStart.press(forDuration: 1, thenDragTo: titleEnd)
        tap(app.buttons["replaceSelection"])
        // An alert's text field loses its identifier, so find it in the alert.
        let field = app.alerts.textFields.firstMatch
        XCTAssertTrue(field.waitForExistence(timeout: 10))
        pause(1.5)
        // The field starts with the selected words; clear them first.
        field.tap()
        let original = (field.value as? String) ?? ""
        field.typeText(String(repeating: XCUIKeyboardKey.delete.rawValue, count: original.count))
        field.typeText("2026 Garden Season Report")
        pause(2)
        tap(app.alerts.buttons["Replace"])
        pause(4)
        app.terminate()
    }

    /// A scanned page, made searchable with text recognition.
    private func recognizeScannedPage() {
        app.launchArguments = ["-openFile", Self.scan]
        app.launch()
        XCTAssertTrue(app.staticTexts["Page 1 of 1"].waitForExistence(timeout: 30))
        pause(3)
        tap(app.buttons["More"])
        pause(1.5)
        tap(app.buttons["Recognize Text in Document"])
        let ok = app.alerts.buttons["OK"]
        XCTAssertTrue(ok.waitForExistence(timeout: 120), "Text recognition did not finish")
        pause(3.5)
        ok.tap()
        pause(1)
        tap(app.buttons["Search"])
        let field = app.textFields["searchField"]
        XCTAssertTrue(field.waitForExistence(timeout: 10))
        field.typeText("harvest")
        let status = app.staticTexts["searchStatus"]
        wait(
            for: [expectation(for: NSPredicate(format: "label MATCHES %@", "1 of [0-9]+"), evaluatedWith: status)],
            timeout: 30)
        hideKeyboard()
        pause(3.5)
        tap(app.buttons["Close Search"])
        pause(1)
    }

    /// About, with its links, and the feedback screen.
    private func showAboutAndFeedback() {
        tap(app.buttons["More"])
        pause(1.5)
        // The menu is taller than the screen; scroll it to reach About.
        let about = app.buttons["About PlainOpenPDF"]
        XCTAssertTrue(about.waitForExistence(timeout: 10))
        var scrolls = 0
        while !about.isHittable, scrolls < 4 {
            app.buttons["Recognize Text in Document"].firstMatch.swipeUp()
            pause(1)
            scrolls += 1
        }
        tap(about)
        XCTAssertTrue(app.staticTexts["aboutVersion"].waitForExistence(timeout: 10))
        pause(4)
        tap(app.buttons["aboutSendFeedbackButton"])
        XCTAssertTrue(app.buttons["feedbackWebFormButton"].waitForExistence(timeout: 10))
        pause(4)
        tap(app.buttons["feedbackDone"])
        pause(1.5)
        tap(app.buttons["aboutDone"])
        pause(3)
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

    /// Closes the on-screen keyboard when it is on screen.
    private func hideKeyboard() {
        let hide = app.keyboards.buttons["Hide keyboard"]
        guard hide.exists, app.windows.firstMatch.frame.contains(hide.frame) else { return }
        hide.coordinate(withNormalizedOffset: CGVector(dx: 0.5, dy: 0.5)).tap()
    }

    /// Pauses so each step stays on screen long enough to watch.
    private func pause(_ seconds: TimeInterval = 1.5) {
        Thread.sleep(forTimeInterval: seconds)
    }
}
