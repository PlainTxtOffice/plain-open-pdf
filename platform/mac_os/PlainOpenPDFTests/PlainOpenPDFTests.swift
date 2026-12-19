import CoreGraphics
import Foundation
import Testing

@testable import PlainOpenPDF

/// Builds small PDFs with the engine for the tests.
enum SamplePDF {
    /// A document of blank US Letter pages, the first showing a line of text.
    static func make(pages: Int = 2, text: String = "Hello PlainOpenPDF") throws -> EngineDocument {
        let document = try EngineDocument.makeEmpty()
        for index in 0..<pages {
            try document.insertBlankPage(at: index, width: 612, height: 792)
        }
        try document.insertText(text, page: 0, originX: 72, originY: 700, size: 14)
        return document
    }

    /// The same document saved to a file in the temporary folder.
    static func file(pages: Int = 2) throws -> URL {
        let url = FileManager.default.temporaryDirectory
            .appendingPathComponent("sample-\(UUID().uuidString).pdf")
        try make(pages: pages).save().write(to: url)
        return url
    }
}

struct EngineBridgeTests {
    @Test func reportsItsVersion() {
        #expect(EngineBridge.version == "0.1.0")
    }

    @Test func hasAnOCRModel() throws {
        #expect(try EngineBridge.ocrModelIdentifier().isEmpty == false)
    }
}

struct EngineDocumentTests {
    @Test func readsPagesTextAndSearchHits() throws {
        let saved = try SamplePDF.make().save()
        let document = try EngineDocument.open(data: saved)
        #expect(try document.summary().pageCount == 2)
        let pages = try document.pages()
        #expect(pages.map(\.width) == [612, 612])
        #expect(try document.text(page: 0).contains("Hello PlainOpenPDF"))
        #expect(try document.search(page: 0, for: "plainopenpdf").count == 1)
        #expect(try document.search(page: 1, for: "plainopenpdf").isEmpty)
        #expect(try document.words(page: 0).map(\.text) == ["Hello", "PlainOpenPDF"])
    }

    @Test func rendersARegionAsAnImage() throws {
        let document = try SamplePDF.make()
        let region = PixelRegion(left: 0, top: 0, width: 200, height: 100)
        let pixels = try document.render(page: 0, scale: 2, region: region)
        #expect(pixels.width == 200)
        #expect(pixels.height == 100)
        #expect(pixels.makeImage() != nil)
    }

    @Test func reportsNotAPDF() {
        #expect(throws: EngineError.self) {
            _ = try EngineDocument.open(data: Data("not a pdf".utf8))
        }
    }

    @Test func writesAndReadsBookmarks() throws {
        let document = try SamplePDF.make()
        let entries = [
            OutlineEntry(level: 1, title: "Start", page: 0, view: nil),
            OutlineEntry(level: 2, title: "Second Page", page: 1, view: nil),
        ]
        try document.setOutline(entries)
        let read = try EngineDocument.open(data: document.save()).outline()
        #expect(read.map(\.title) == ["Start", "Second Page"])
        #expect(read.map(\.level) == [1, 2])
        #expect(read.map(\.page) == [0, 1])
    }
}

struct PageGeometryTests {
    /// The Swift conversion must agree with the engine's for every rotation.
    @Test(arguments: [0, 90, 180, 270])
    func matchesTheEngine(rotation: Int) throws {
        let document = try SamplePDF.make(pages: 1)
        try document.setRotation(page: 0, degrees: rotation)
        let page = try #require(try document.pages().first)
        #expect(page.rotation == rotation)
        for (pageX, pageY) in [(0.0, 0.0), (100.0, 250.0), (612.0, 792.0)] {
            let expected = try document.displayPoint(page: 0, pageX: pageX, pageY: pageY)
            let actual = page.displayPoint(pageX: pageX, pageY: pageY)
            #expect(abs(actual.x - expected.x) < 0.001)
            #expect(abs(actual.y - expected.y) < 0.001)
            let back = page.pagePoint(displayed: actual)
            #expect(abs(back.x - pageX) < 0.001)
            #expect(abs(back.y - pageY) < 0.001)
        }
    }
}

@MainActor
struct DocumentSessionTests {
    @Test func reopensOnLastPageWithoutAddingAJump() async throws {
        let url = try SamplePDF.file(pages: 3)
        defer { try? FileManager.default.removeItem(at: url) }
        let suite = "pages-\(UUID().uuidString)"
        let store = try #require(UserDefaults(suiteName: suite))
        defer { store.removePersistentDomain(forName: suite) }
        let settings = AppSettings(defaults: store) { _ in }
        let first = DocumentSession(url: url, settings: settings)
        await first.open()
        first.goToLastPage()
        first.rememberPage()

        let next = DocumentSession(url: url, settings: AppSettings(defaults: store) { _ in })
        await next.open()
        #expect(next.currentPage == 2)
        #expect(next.navigation?.page == 2)
        #expect(next.backPages.isEmpty)
        next.goToFirstPage()
        next.rememberPage()
        #expect(settings.readingPage(for: url) == 0)
    }

    @Test func opensAFileAndNavigates() async throws {
        let url = try SamplePDF.file(pages: 3)
        defer { try? FileManager.default.removeItem(at: url) }
        let session = DocumentSession(url: url)
        await session.open()
        #expect(session.phase == .ready)
        #expect(session.pages.count == 3)
        session.goToLastPage()
        #expect(session.currentPage == 2)
        session.goToNextPage()
        #expect(session.currentPage == 2)
        session.go(toPage: -5)
        #expect(session.currentPage == 0)
    }

    @Test func reportsAMissingFile() async {
        let session = DocumentSession(url: URL(fileURLWithPath: "/nonexistent/none.pdf"))
        await session.open()
        guard case .failed = session.phase else {
            Issue.record("expected a failure, got \(session.phase)")
            return
        }
    }

    @Test func asksForThePasswordOfAProtectedFile() async throws {
        let url = FileManager.default.temporaryDirectory
            .appendingPathComponent("protected-\(UUID().uuidString).pdf")
        defer { try? FileManager.default.removeItem(at: url) }
        let permissions = DocumentPermissions(
            print: true, modify: false, copy: true, annotate: false, fillForms: false,
            extractForAccessibility: true, assemble: false, printHighQuality: true)
        try SamplePDF.make()
            .saveEncrypted(userPassword: "open", ownerPassword: "owner", permissions: permissions)
            .write(to: url)
        let session = DocumentSession(url: url)
        await session.open()
        #expect(session.phase == .passwordNeeded(wrong: false))
        await session.open(password: "nope")
        #expect(session.phase == .passwordNeeded(wrong: true))
        await session.open(password: "open")
        #expect(session.phase == .ready)
        #expect(session.summary?.permissions?.modify == false)
    }

    @Test func zoomStaysWithinLimits() {
        let session = DocumentSession(url: URL(fileURLWithPath: "/tmp/x.pdf"))
        session.setScale(100)
        #expect(session.zoom == .custom(DocumentSession.maximumScale))
        session.setScale(0)
        #expect(session.zoom == .custom(DocumentSession.minimumScale))
    }

    @Test func asksBeforeOpeningWebLinksAndRefusesTheRest() {
        #expect(
            DocumentSession.prompt(forAddress: "https://example.com/a")
                == .confirmOpen(URL(string: "https://example.com/a")!))
        #expect(
            DocumentSession.prompt(forAddress: "www.example.com")
                == .confirmOpen(URL(string: "https://www.example.com")!))
        #expect(DocumentSession.prompt(forAddress: "file:///etc/passwd") == .refused("file:///etc/passwd"))
        #expect(DocumentSession.prompt(forAddress: "javascript:alert(1)") == .refused("javascript:alert(1)"))

        let session = DocumentSession(url: URL(fileURLWithPath: "/tmp/x.pdf"))
        let area = PageRect(left: 0, bottom: 0, right: 10, top: 10)
        session.activate(PageLink(rectangle: area, kind: .launch, file: "run.app"))
        #expect(session.linkPrompt == .refused("run.app"))
    }
}

struct TextSearchTests {
    private func word(_ text: String, line: Int, left: Double) -> TextWord {
        let bottom = Double(100 - line * 20)
        let bounds = PageRect(left: left, bottom: bottom, right: left + 40, top: bottom + 12)
        return TextWord(bounds: bounds, text: text, block: 0, line: line, word: 0)
    }

    @Test func findsTextAcrossRecognizedWordsOfALine() {
        let words = [
            word("Annual", line: 0, left: 10), word("Report", line: 0, left: 60),
            word("report", line: 1, left: 10), word("card", line: 1, left: 60),
        ]
        let phrase = TextSearch.hits(in: words, needle: "ual rep")
        #expect(phrase == [PageRect(left: 10, bottom: 100, right: 100, top: 112)])
        #expect(TextSearch.hits(in: words, needle: "REPORT").count == 2)
        // A match does not run from one line into the next.
        #expect(TextSearch.hits(in: words, needle: "Report report").isEmpty)
        #expect(TextSearch.hits(in: words, needle: "report card").count == 1)
        #expect(TextSearch.hits(in: words, needle: "").isEmpty)
    }

    @Test func joinsWordsIntoLines() {
        let words = [word("one", line: 0, left: 0), word("two", line: 0, left: 50), word("three", line: 1, left: 0)]
        #expect(TextService.text(of: words) == "one two\nthree")
    }

    @Test func keepsRecognizedTextBetweenRuns() throws {
        let folder = FileManager.default.temporaryDirectory.appendingPathComponent("ocr-\(UUID().uuidString)")
        defer { try? FileManager.default.removeItem(at: folder) }
        let store = RecognizedTextStore(directory: folder)
        let fingerprint = RecognizedTextStore.fingerprint(of: Data("a file".utf8))
        #expect(store.load(fingerprint: fingerprint).isEmpty)
        var read = word("scan", line: 0, left: 5)
        read.confidence = 0.9
        try store.save([3: [read]], fingerprint: fingerprint)
        #expect(store.load(fingerprint: fingerprint) == [3: [read]])
        #expect(store.load(fingerprint: RecognizedTextStore.fingerprint(of: Data("another".utf8))).isEmpty)
    }
}

struct PageLayoutTests {
    private let letter = PageInfo(
        mediaBox: PageRect(left: 0, bottom: 0, right: 612, top: 792),
        cropBox: PageRect(left: 0, bottom: 0, right: 612, top: 792), rotation: 0, width: 612, height: 792)

    @Test func fitsTheWidestPageToTheWindow() {
        let viewport = CGSize(width: 636, height: 400)
        let scale = PageLayout.scale(for: .fitWidth, pages: [letter, letter], currentPage: 0, viewport: viewport)
        #expect(abs(scale - 1) < 0.0001)
        let layout = PageLayout(pages: [letter, letter], scale: scale, viewport: viewport)
        #expect(layout.frames[0] == CGRect(x: 12, y: 12, width: 612, height: 792))
        #expect(layout.frames[1].minY == 816)
        #expect(layout.contentSize.height == 1620)
    }

    @Test func convertsBetweenTheViewAndThePage() throws {
        let layout = PageLayout(pages: [letter], scale: 2, viewport: CGSize(width: 1300, height: 500))
        let frame = layout.frames[0]
        let place = try #require(layout.pagePoint(at: CGPoint(x: frame.minX + 200, y: frame.minY + 100)))
        #expect(place.page == 0)
        #expect(abs(place.point.x - 100) < 0.001)
        #expect(abs(place.point.y - 742) < 0.001)
        let rect = layout.viewRect(for: PageRect(left: 100, bottom: 700, right: 200, top: 742), onPage: 0)
        #expect(abs(rect.minX - (frame.minX + 200)) < 0.001)
        #expect(abs(rect.minY - (frame.minY + 100)) < 0.001)
        #expect(abs(rect.width - 200) < 0.001)
    }

    @Test func listsTheTilesAVisibleAreaTouches() {
        let layout = PageLayout(pages: [letter], scale: 1, viewport: CGSize(width: 636, height: 400))
        let keys = layout.tileKeys(forPage: 0, in: CGRect(x: 0, y: 0, width: 636, height: 400), density: 2)
        // 612 points across at 2 pixels a point is 1224 pixels: two tiles of 768.
        #expect(Set(keys.map(\.column)) == [0, 1])
        #expect(Set(keys.map(\.row)) == [0, 1])
        #expect(PageLayout.region(for: keys[0]).width == 768)
    }
}

@MainActor
struct DocumentTextTests {
    @Test func searchesTheDocumentAndStepsThroughMatches() async throws {
        let url = FileManager.default.temporaryDirectory.appendingPathComponent("search-\(UUID().uuidString).pdf")
        defer { try? FileManager.default.removeItem(at: url) }
        let document = try SamplePDF.make(pages: 3, text: "alpha beta")
        try document.insertText("beta gamma", page: 2, originX: 72, originY: 600)
        try document.save().write(to: url)
        let session = DocumentSession(url: url)
        await session.open()
        session.search(for: " BETA ")
        await session.searchTask?.value
        #expect(session.searchHits.map(\.page) == [0, 2])
        #expect(session.currentHit == 0)
        session.showNextHit()
        #expect(session.currentHit == 1)
        #expect(session.currentPage == 2)
        session.showNextHit()
        #expect(session.currentHit == 0)
        session.clearSearch()
        #expect(session.searchHits.isEmpty)
    }

    @Test func givesTheSelectedWordsAsText() async throws {
        let url = try SamplePDF.file(pages: 1)
        defer { try? FileManager.default.removeItem(at: url) }
        let session = DocumentSession(url: url)
        await session.open()
        let words = await session.words(forPage: 0)
        #expect(words.map(\.text) == ["Hello", "PlainOpenPDF"])
        session.selection = TextSelection(page: 0, words: 0...1)
        #expect(session.selectedText() == "Hello PlainOpenPDF")
    }
}
