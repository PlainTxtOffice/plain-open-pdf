import XCTest

final class PlainOpenPDFUITests: XCTestCase {
    /// A real PDF on the Mac that runs the Simulator; see `PDFSetTests`.
    private static let sample = "/tmp/pop-pdf-set/nature_s41586.pdf"

    override func setUpWithError() throws {
        continueAfterFailure = false
    }

    @MainActor
    func testHomeScreenShowsTheEmptyState() throws {
        let app = XCUIApplication()
        app.launch()

        XCTAssertTrue(app.staticTexts["Open a PDF to begin."].waitForExistence(timeout: 10))
    }

    @MainActor
    func testOpensAPDFShowsItsPagesAndFindsText() throws {
        #if DEBUG
            guard FileManager.default.fileExists(atPath: Self.sample) else {
                throw XCTSkip("no sample PDF at \(Self.sample)")
            }
            let app = XCUIApplication()
            app.launchArguments = ["-openFile", Self.sample]
            app.launch()

            XCTAssertTrue(app.staticTexts["Page 1 of 9"].waitForExistence(timeout: 20))

            tap(app.buttons["Pages"])
            let third = app.descendants(matching: .any)["Go to page 3"].firstMatch
            XCTAssertTrue(third.waitForExistence(timeout: 10))
            third.tap()
            XCTAssertTrue(app.staticTexts["Page 3 of 9"].waitForExistence(timeout: 10))

            tap(app.buttons["Search"])
            let field = app.textFields["searchField"]
            XCTAssertTrue(field.waitForExistence(timeout: 10))
            field.typeText("clocks")
            let found = app.staticTexts["searchStatus"]
            let finished = expectation(
                for: NSPredicate(format: "label MATCHES %@", "1 of [0-9]+"), evaluatedWith: found)
            wait(for: [finished], timeout: 30)
            // The first match is on the first page, so the search goes back there.
            XCTAssertTrue(app.staticTexts["Page 1 of 9"].waitForExistence(timeout: 10))
        #else
            throw XCTSkip("the -openFile launch argument exists only in Debug builds")
        #endif
    }

    @MainActor
    func testPressingAndHoldingOnTextOffersCopy() throws {
        #if DEBUG
            guard FileManager.default.fileExists(atPath: Self.sample) else {
                throw XCTSkip("no sample PDF at \(Self.sample)")
            }
            let app = XCUIApplication()
            app.launchArguments = ["-openFile", Self.sample]
            app.launch()
            let page = app.descendants(matching: .any)["Page 1"].firstMatch
            XCTAssertTrue(page.waitForExistence(timeout: 20))

            // The title, a fifth of the way down the first page.
            let start = page.coordinate(withNormalizedOffset: CGVector(dx: 0.3, dy: 0.16))
            let end = page.coordinate(withNormalizedOffset: CGVector(dx: 0.6, dy: 0.19))
            start.press(forDuration: 1, thenDragTo: end)

            XCTAssertTrue(app.buttons["copySelection"].waitForExistence(timeout: 10))
            app.buttons["copySelection"].tap()
            XCTAssertFalse(app.buttons["copySelection"].exists)

            // Pressing and holding must not take scrolling away from the finger.
            app.swipeUp(velocity: .fast)
            app.swipeUp(velocity: .fast)
            XCTAssertFalse(app.staticTexts["Page 1 of 9"].exists)
        #else
            throw XCTSkip("the -openFile launch argument exists only in Debug builds")
        #endif
    }

    @MainActor
    func testSinglePageViewSwipesFromPageToPage() throws {
        #if DEBUG
            guard FileManager.default.fileExists(atPath: Self.sample) else {
                throw XCTSkip("no sample PDF at \(Self.sample)")
            }
            let app = XCUIApplication()
            app.launchArguments = ["-openFile", Self.sample]
            app.launch()
            XCTAssertTrue(app.staticTexts["Page 1 of 9"].waitForExistence(timeout: 20))

            tap(app.buttons["More"])
            // Tap away from the menu to close it.
            app.coordinate(withNormalizedOffset: CGVector(dx: 0.5, dy: 0.9)).tap()
            XCTAssertTrue(app.staticTexts["Page 1 of 9"].waitForExistence(timeout: 10))

            app.swipeLeft()
            XCTAssertTrue(app.staticTexts["Page 2 of 9"].waitForExistence(timeout: 10))
            app.swipeRight()
            XCTAssertTrue(app.staticTexts["Page 1 of 9"].waitForExistence(timeout: 10))
        #else
            throw XCTSkip("the -openFile launch argument exists only in Debug builds")
        #endif
    }

    @MainActor
    func testExportNotesIsOfferedOnceThereAreNotes() throws {
        #if DEBUG
            guard FileManager.default.fileExists(atPath: Self.sample) else {
                throw XCTSkip("no sample PDF at \(Self.sample)")
            }
            let app = XCUIApplication()
            app.launchArguments = ["-openFile", Self.sample]
            app.launch()
            XCTAssertTrue(app.staticTexts["Page 1 of 9"].waitForExistence(timeout: 20))

            // The sample has no notes, so there is nothing to export yet.
            tap(app.buttons["More"])
            let export = app.buttons["Export Notes…"]
            XCTAssertTrue(export.waitForExistence(timeout: 10))
            XCTAssertFalse(export.isEnabled)
            tap(app.buttons["Single Page View"])

            tap(app.buttons["Notes"])
            let notes = app.textViews["notesField"]
            XCTAssertTrue(notes.waitForExistence(timeout: 10))
            notes.tap()
            notes.typeText("Check the figures.")

            tap(app.buttons["More"])
            XCTAssertTrue(export.waitForExistence(timeout: 10))
            XCTAssertTrue(export.isEnabled)
        #else
            throw XCTSkip("the -openFile launch argument exists only in Debug builds")
        #endif
    }

    @MainActor
    func testTypingNotesMakesTheDocumentAskBeforeClosing() throws {
        #if DEBUG
            guard FileManager.default.fileExists(atPath: Self.sample) else {
                throw XCTSkip("no sample PDF at \(Self.sample)")
            }
            let app = XCUIApplication()
            app.launchArguments = ["-openFile", Self.sample]
            app.launch()
            XCTAssertTrue(app.staticTexts["Page 1 of 9"].waitForExistence(timeout: 20))

            tap(app.buttons["Notes"])
            let notes = app.textViews["notesField"]
            XCTAssertTrue(notes.waitForExistence(timeout: 10))
            notes.tap()
            notes.typeText("Check the figures.")

            tap(app.buttons["Close nature_s41586.pdf"])
            XCTAssertTrue(app.buttons["Discard"].waitForExistence(timeout: 10))
            app.buttons["Discard"].tap()
            XCTAssertTrue(app.staticTexts["Open a PDF to begin."].waitForExistence(timeout: 10))
        #else
            throw XCTSkip("the -openFile launch argument exists only in Debug builds")
        #endif
    }

    @MainActor
    func testMoreMenuOpensFeedback() throws {
        let app = XCUIApplication()
        app.launch()

        tap(app.buttons["More"])
        tap(app.buttons["Send Feedback…"])
        assertFeedbackScreen(app)
    }

    @MainActor
    func testHomeScreenSendFeedbackButtonOpensFeedback() throws {
        let app = XCUIApplication()
        app.launch()

        tap(app.buttons["homeSendFeedbackButton"])
        assertFeedbackScreen(app)
    }

    @MainActor
    func testMoreMenuOpensAboutWithTheAppsDetailsAndLinks() throws {
        let app = XCUIApplication()
        app.launch()

        tap(app.buttons["More"])
        tap(app.buttons["About PlainOpenPDF"])
        XCTAssertTrue(app.images["aboutIcon"].waitForExistence(timeout: 10))
        XCTAssertEqual(app.staticTexts["aboutName"].label, "PlainOpenPDF")
        XCTAssertTrue(app.staticTexts["aboutVersion"].label.hasPrefix("Version "))
        for id in [
            "aboutWebsiteButton", "aboutPrivacyPolicyButton", "aboutTermsButton", "aboutUserManualButton",
            "aboutSendFeedbackButton", "aboutNoticesButton",
        ] {
            XCTAssertTrue(app.descendants(matching: .any)[id].exists, id)
        }
    }

    @MainActor
    func testAboutOpensTheLicenceNotices() throws {
        let app = XCUIApplication()
        app.launch()

        tap(app.buttons["More"])
        tap(app.buttons["About PlainOpenPDF"])
        tap(app.descendants(matching: .any)["aboutNoticesButton"])
        let heading = app.staticTexts.containing(
            NSPredicate(format: "label BEGINSWITH %@", "PlainOpenPDF Licence Notices")
        ).firstMatch
        XCTAssertTrue(heading.waitForExistence(timeout: 10))
    }

    @MainActor
    func testAboutOpensFeedback() throws {
        let app = XCUIApplication()
        app.launch()

        tap(app.buttons["More"])
        tap(app.buttons["About PlainOpenPDF"])
        tap(app.buttons["aboutSendFeedbackButton"])
        assertFeedbackScreen(app)
    }

    /// The feedback screen has its three rows and none of the About links.
    @MainActor
    private func assertFeedbackScreen(_ app: XCUIApplication) {
        XCTAssertTrue(app.buttons["feedbackReportBugButton"].waitForExistence(timeout: 10))
        XCTAssertTrue(app.buttons["feedbackRequestFeatureButton"].exists)
        XCTAssertTrue(app.buttons["feedbackWebFormButton"].exists)
        XCTAssertFalse(app.buttons["feedbackPrivacyPolicyButton"].exists)
        XCTAssertFalse(app.buttons["feedbackNoticesButton"].exists)
    }

    @MainActor
    func testTestFlightBuildsShowSendFeedbackOnTheMainScreen() throws {
        #if DEBUG
            let app = XCUIApplication()
            app.launchArguments = ["-showTestFlightFeedback"]
            app.launch()

            tap(app.buttons["testFlightFeedbackButton"])
            XCTAssertTrue(app.buttons["feedbackReportBugButton"].waitForExistence(timeout: 10))
        #else
            throw XCTSkip("the -showTestFlightFeedback launch argument exists only in Debug builds")
        #endif
    }

    /// Taps a control once it can be hit; right after launch it may still be sliding in.
    @MainActor
    private func tap(_ element: XCUIElement) {
        let hittable = expectation(for: NSPredicate(format: "isHittable == true"), evaluatedWith: element)
        wait(for: [hittable], timeout: 10)
        element.tap()
    }
}
