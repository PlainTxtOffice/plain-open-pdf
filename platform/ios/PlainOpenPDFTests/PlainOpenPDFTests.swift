import CoreGraphics
import Foundation
import Testing
import UniformTypeIdentifiers

@testable import PlainOpenPDF

/// Runs off the main actor, as the app calls the core.
struct NativeEngineInfoTests {
    @Test func tabletCoreIsLinkedAndPassesItsCheck() async {
        let status = await NativeEngineInfo().status()

        #expect(status == EngineStatus(version: "0.1.0", ready: true))
    }
}

struct NativePDFEngineTests {
    @Test func reportsAFileThatCannotBeRead() async {
        let missing = URL(fileURLWithPath: "/nonexistent/none.pdf")

        let result = await NativePDFEngine().open(url: missing, password: nil)

        #expect(result.failure == .cannotRead)
    }

    @Test func reportsAFileThatIsNotAPDF() async throws {
        let url = FileManager.default.temporaryDirectory.appendingPathComponent("not-\(UUID().uuidString).pdf")
        try Data("not a pdf".utf8).write(to: url)
        defer { try? FileManager.default.removeItem(at: url) }

        let result = await NativePDFEngine().open(url: url, password: nil)

        #expect(result.failure == .invalid)
    }
}

extension Result where Failure == OpenFailure {
    /// The failure, or nil for a success.
    fileprivate var failure: OpenFailure? {
        if case .failure(let failure) = self { failure } else { nil }
    }
}

struct CoreLinesTests {
    @Test func readsBookmarksWithAndWithoutATarget() {
        let text = "1\t0\t100.00\tStart here\n2\t1\t-\tSecond Page\n1\t-\t-\tNowhere\n"

        let expected: [Bookmark] = [
            Bookmark(level: 1, title: "Start here", page: 0, top: 100),
            Bookmark(level: 2, title: "Second Page", page: 1, top: nil),
            Bookmark(level: 1, title: "Nowhere", page: nil, top: nil),
        ]
        #expect(CoreLines.bookmarks(text) == expected)
    }

    @Test func readsLinksOfEveryKind() {
        let text =
            "72.00\t172.00\t172.00\t192.00\tpage\t1\t0.00\t\n"
            + "1.00\t2.00\t3.00\t4.00\turi\t-\t-\thttps://plaintxtoffice.com/\n"
            + "1.00\t2.00\t3.00\t4.00\tother\t-\t-\tother.pdf\n"
        let small = ViewRect(left: 1, top: 2, right: 3, bottom: 4)

        let expected: [PageLink] = [
            PageLink(area: ViewRect(left: 72, top: 172, right: 172, bottom: 192), target: .page(1, top: 0)),
            PageLink(area: small, target: .address("https://plaintxtoffice.com/")),
            PageLink(area: small, target: .other("other.pdf")),
        ]
        #expect(CoreLines.links(text) == expected)
    }

    @Test func readsWords() {
        let text = "72.00\t75.00\t130.00\t97.00\t0\t0\tPlain\n140.00\t75.00\t200.00\t97.00\t0\t1\tOpen\n"

        let expected: [PageWord] = [
            PageWord(area: ViewRect(left: 72, top: 75, right: 130, bottom: 97), block: 0, line: 0, text: "Plain"),
            PageWord(area: ViewRect(left: 140, top: 75, right: 200, bottom: 97), block: 0, line: 1, text: "Open"),
        ]
        #expect(CoreLines.words(text) == expected)
    }

    @Test func groupsSearchRectanglesByPlace() {
        let text = "0\t1.00\t2.00\t3.00\t4.00\n1\t5.00\t6.00\t7.00\t8.00\n1\t1.00\t9.00\t3.00\t11.00\n"

        let expected: [SearchPlace] = [
            SearchPlace(areas: [ViewRect(left: 1, top: 2, right: 3, bottom: 4)]),
            SearchPlace(areas: [
                ViewRect(left: 5, top: 6, right: 7, bottom: 8),
                ViewRect(left: 1, top: 9, right: 3, bottom: 11),
            ]),
        ]
        #expect(CoreLines.places(text) == expected)
    }

    @Test func leavesOutLinesThatDoNotFit() {
        #expect(CoreLines.bookmarks("\nnot\ta bookmark\n").isEmpty)
        #expect(CoreLines.links("1\t2\t3\t4\tmystery\t-\t-\tx\n").isEmpty)
        #expect(CoreLines.words("a\tb\tc\td\t0\t0\tword\n").isEmpty)
        #expect(CoreLines.places("").isEmpty)
    }
}

struct PageLayoutTests {
    private let pages = Array(repeating: PageSize(width: 612, height: 792), count: 3)

    @Test func placesPagesOneUnderAnother() {
        let layout = PageLayout(pages: pages, pageWidth: 306)

        let heights: [Double] = [396, 396, 396]
        #expect(layout.heights == heights)
        let tops: [Double] = [16, 424, 832]
        #expect(layout.tops == tops)
    }

    @Test func givesTheOffsetOfAPlaceOnAPage() {
        let layout = PageLayout(pages: pages, pageWidth: 306)

        #expect(layout.offset(page: 0, top: 0, in: pages) == 0)
        // Page 2 starts 408 down; 100 points are 50 on screen at half size.
        #expect(layout.offset(page: 1, top: 100, in: pages) == 458)
        #expect(layout.offset(page: 9, top: 0, in: pages) == nil)
    }

    @Test func findsThePageAtTheTopOfTheScreen() {
        let layout = PageLayout(pages: pages, pageWidth: 306)

        #expect(layout.page(at: 0) == 0)
        #expect(layout.page(at: 300) == 0)
        #expect(layout.page(at: 400) == 1)
        #expect(layout.page(at: 5000) == 2)
    }

    @Test func centersADoubleTappedPlaceWithinTheColumn() {
        // Full size: the pages start 16, 820 and 1624 down; the column is 644 by 2432.
        let layout = PageLayout(pages: pages, pageWidth: 612)
        let viewport = CGSize(width: 400, height: 600)

        #expect(
            layout.centering(page: 1, across: 300, down: 400, in: pages, viewport: viewport)
                == CGPoint(x: 116, y: 920))
        // Near the edges the column cannot scroll any further.
        #expect(
            layout.centering(page: 0, across: 10, down: 10, in: pages, viewport: viewport) == .zero)
        #expect(
            layout.centering(page: 2, across: 600, down: 790, in: pages, viewport: viewport)
                == CGPoint(x: 244, y: 1832))
        #expect(layout.centering(page: 9, across: 0, down: 0, in: pages, viewport: viewport) == nil)
    }

    @Test func doesNotScrollSidewaysWhenTheColumnIsNarrowerThanTheScreen() {
        let layout = PageLayout(pages: pages, pageWidth: 306)
        let point = layout.centering(
            page: 0, across: 600, down: 0, in: pages, viewport: CGSize(width: 1000, height: 600))

        #expect(point?.x == 0)
    }
}

struct SelectingTests {
    private let words = [
        PageWord(area: ViewRect(left: 72, top: 100, right: 100, bottom: 112), block: 0, line: 0, text: "Total"),
        PageWord(area: ViewRect(left: 104, top: 100, right: 130, bottom: 112), block: 0, line: 0, text: "sales"),
        PageWord(area: ViewRect(left: 72, top: 120, right: 96, bottom: 132), block: 0, line: 1, text: "rose"),
        PageWord(area: ViewRect(left: 72, top: 200, right: 120, bottom: 212), block: 1, line: 0, text: "Outlook"),
    ]

    @Test func findsTheWordThatHoldsThePoint() {
        #expect(Selecting.wordAt(words, across: 110, down: 105) == 1)
    }

    @Test func findsTheNearestWordWithinReach() {
        #expect(Selecting.wordAt(words, across: 100, down: 140) == 2)
        #expect(Selecting.wordAt(words, across: 400, down: 400) == nil)
        #expect(Selecting.wordAt([], across: 80, down: 105) == nil)
    }

    @Test func joinsWordsWithSpacesAndLinesWithLineBreaks() {
        #expect(Selecting.text(words) == "Total sales\nrose\nOutlook")
    }

    @Test func selectsFromOneWordToAnotherInEitherDirection() {
        let forward = TextSelection(page: 4, words: words, from: 1, to: 2)
        let backward = TextSelection(page: 4, words: words, from: 2, to: 1)

        #expect(forward?.text == "sales\nrose")
        #expect(forward == backward)
        #expect(forward?.page == 4)
        #expect(forward?.areas == [words[1].area, words[2].area])
        #expect(TextSelection(page: 4, words: words, from: 0, to: 9) == nil)
    }
}

private final class FakeDocument: PDFDocumentHandle, @unchecked Sendable {
    let name: String
    let pageSizes = Array(repeating: PageSize(width: 612, height: 792), count: 3)
    let outline = [
        Bookmark(level: 1, title: "Summary", page: 0, top: nil),
        Bookmark(level: 2, title: "Results", page: 1, top: 120),
    ]
    private let lock = NSLock()
    private var scales: [Double] = []

    init(name: String = "report.pdf") {
        self.name = name
    }

    /// The scales pages were drawn at, in order.
    var drawn: [Double] {
        lock.withLock { scales }
    }

    func render(page: Int, scale: Double) async -> PageImage? {
        lock.withLock { scales.append(scale) }
        guard
            let image = CGContext(
                data: nil, width: 1, height: 1, bitsPerComponent: 8, bytesPerRow: 4,
                space: CGColorSpaceCreateDeviceRGB(), bitmapInfo: CGImageAlphaInfo.noneSkipLast.rawValue
            )?.makeImage()
        else { return nil }
        return PageImage(image: image, width: 1, height: 1)
    }

    func recognize(page: Int) async -> String? { "text of page \(page)" }

    func bookmarks() async -> [Bookmark] { outline }

    func links(page: Int) async -> [PageLink] { [] }

    /// The first page says "Total sales" on one line and "rose" on the next.
    func words(page: Int) async -> [PageWord] {
        guard page == 0 else { return [] }
        return [
            PageWord(area: ViewRect(left: 72, top: 100, right: 100, bottom: 112), block: 0, line: 0, text: "Total"),
            PageWord(area: ViewRect(left: 104, top: 100, right: 130, bottom: 112), block: 0, line: 0, text: "sales"),
            PageWord(area: ViewRect(left: 72, top: 120, right: 96, bottom: 132), block: 0, line: 1, text: "rose"),
        ]
    }

    /// The pages that are pictures without text, and the pages read so far; guarded by the lock.
    private var pictures: Set<Int> = []
    private var read: [Int] = []

    /// The pages read so far, in order.
    var recognized: [Int] { lock.withLock { read } }

    /// Makes these pages pictures without text.
    func scan(_ pages: Set<Int>) { lock.withLock { pictures = pages } }

    func recognizeWords(page: Int) async -> Int? {
        lock.withLock { read.append(page) }
        return 40
    }

    func needsRecognition(page: Int) async -> Bool {
        lock.withLock { pictures.contains(page) && !read.contains(page) }
    }

    /// What saving does, and what was saved; guarded by the lock.
    private var inFile = "from the file"
    private var inDocument = "from the file"
    private var failing = false
    private var damaged = 0

    /// The notes in the file, and the notes last put in the open document.
    var fileNotes: String { lock.withLock { inFile } }
    var openNotes: String { lock.withLock { inDocument } }

    /// Makes every save and print fail from now on.
    func failSaves() { lock.withLock { failing = true } }

    /// Makes saves report damaged parts left out.
    func leaveOut(_ count: Int) { lock.withLock { damaged = count } }

    func notes() async -> String { fileNotes }

    func setNotes(_ text: String) async -> Bool {
        lock.withLock { inDocument = text }
        return true
    }

    func save() async -> SaveOutcome {
        lock.withLock {
            if failing { return .failed }
            inFile = inDocument
            return .saved(leftOut: damaged)
        }
    }

    func writeCopy(named name: String) async -> SavedCopy? {
        lock.withLock {
            failing ? nil : SavedCopy(url: URL(fileURLWithPath: "/tmp/save/\(name)"), leftOut: damaged)
        }
    }

    /// The replacements made, as page and new text, in order.
    private var replaced: [(page: Int, text: String)] = []
    var replacements: [String] { lock.withLock { replaced.map(\.text) } }

    /// The first line of page 0 is a run of text; anything else is not.
    func selectedRunText(page: Int, areas: [ViewRect]) async -> String? {
        let onFirstLine = areas.contains { $0.top < 116 && $0.bottom > 100 }
        return page == 0 && onFirstLine ? "Total sales" : nil
    }

    func replaceText(page: Int, areas: [ViewRect], with text: String) async -> Bool {
        lock.withLock {
            guard !failing else { return false }
            replaced.append((page, text))
            return true
        }
    }

    /// Whether continuous-page copies were asked to trim blank space, in order.
    private var trims: [Bool] = []
    var continuousTrims: [Bool] { lock.withLock { trims } }

    func writeContinuousCopy(named name: String, trimmingBlankSpace: Bool) async -> ContinuousCopy? {
        lock.withLock {
            trims.append(trimmingBlankSpace)
            guard !failing else { return nil }
            return ContinuousCopy(
                url: URL(fileURLWithPath: "/tmp/continuous/\(name)"), pages: 1, joined: 3, blankLeftOut: 0)
        }
    }

    func printCopy() async -> URL? {
        lock.withLock { failing ? nil : URL(fileURLWithPath: "/tmp/print/\(name)") }
    }

    /// "total" is once on the first page and twice on the last.
    func search(page: Int, for needle: String) async -> [SearchPlace] {
        let place = SearchPlace(areas: [ViewRect(left: 72, top: 100, right: 120, bottom: 112)])
        guard needle == "total" else { return [] }
        switch page {
        case 0: return [place]
        case 2: return [place, place]
        default: return []
        }
    }
}

private struct FakeEngine: PDFEngine {
    var document = FakeDocument()
    /// What opening gives for a password; nil means the document opens.
    var failure: @Sendable (String?) -> OpenFailure? = { _ in nil }

    static let report = URL(fileURLWithPath: "/report.pdf")
    static let second = URL(fileURLWithPath: "/second.pdf")

    func open(url: URL, password: String?) async -> Result<any PDFDocumentHandle, OpenFailure> {
        if url == Self.second { return .success(FakeDocument(name: "second.pdf")) }
        guard url == Self.report else { return .failure(.cannotRead) }
        if let failure = failure(password) { return .failure(failure) }
        return .success(document)
    }
}

private final class FakePasswords: PasswordStore, @unchecked Sendable {
    private let lock = NSLock()
    private var isOn: Bool
    private var entries: [String: String]

    init(remembering: Bool = false, saved: [String: String] = [:]) {
        isOn = remembering
        entries = saved
    }

    /// What is saved now.
    var saved: [String: String] {
        lock.withLock { entries }
    }

    func remembering() -> Bool { lock.withLock { isOn } }
    func setRemembering(_ isOn: Bool) { lock.withLock { self.isOn = isOn } }
    func password(for address: String) -> String? { lock.withLock { entries[address] } }
    func save(_ password: String, for address: String) { lock.withLock { entries[address] = password } }
    func forget(_ address: String) { lock.withLock { _ = entries.removeValue(forKey: address) } }
    func forgetAll() { lock.withLock { entries.removeAll() } }
}

@MainActor
struct RememberedPasswordTests {
    private static let address = FakeEngine.report.absoluteString

    private func protectedBy(_ password: String) -> FakeEngine {
        FakeEngine(failure: { typed in
            switch typed {
            case nil: .passwordRequired
            case password: nil
            default: .wrongPassword
            }
        })
    }

    @Test func savesNoPasswordUntilRememberingIsTurnedOn() async {
        let passwords = FakePasswords()
        let model = ReaderModel(engine: protectedBy("open"), passwords: passwords)
        await model.open(FakeEngine.report)
        #expect(!model.rememberPasswords)

        await model.submitPassword("open")

        #expect(model.phase == .ready)
        #expect(passwords.saved.isEmpty)
    }

    @Test func remembersAPasswordAndOpensWithItNextTime() async {
        let passwords = FakePasswords()
        let model = ReaderModel(engine: protectedBy("open"), passwords: passwords)
        model.setRememberPasswords(true)
        await model.open(FakeEngine.report)
        await model.submitPassword("open")
        #expect(passwords.saved == [Self.address: "open"])

        model.closeTab(1)
        await model.open(FakeEngine.report)

        // Opened without asking.
        #expect(model.password == .none)
        #expect(model.phase == .ready)
    }

    @Test func forgetsASavedPasswordThatNoLongerOpensTheFile() async {
        let passwords = FakePasswords(remembering: true, saved: [Self.address: "old"])
        let model = ReaderModel(engine: protectedBy("new"), passwords: passwords)

        await model.open(FakeEngine.report)

        // Asked as for a first time, not told the password was wrong.
        #expect(model.password == .needed)
        #expect(passwords.saved.isEmpty)
    }

    @Test func doesNotUseSavedPasswordsWhileRememberingIsOff() async {
        let passwords = FakePasswords(saved: [Self.address: "open"])
        let model = ReaderModel(engine: protectedBy("open"), passwords: passwords)

        await model.open(FakeEngine.report)

        #expect(model.password == .needed)
    }

    @Test func forgetsEverySavedPasswordWhenAsked() {
        let passwords = FakePasswords(saved: [Self.address: "open", "file:///other.pdf": "other"])
        let model = ReaderModel(engine: FakeEngine(), passwords: passwords)

        model.forgetSavedPasswords()

        #expect(passwords.saved.isEmpty)
        #expect(model.passwordsForgotten)
    }
}

/// Uses the Simulator's real Keychain.
struct KeychainPasswordStoreTests {
    @Test func savesReadsAndForgetsPasswordsByAddress() {
        let store = KeychainPasswordStore()
        let first = "file:///test-\(UUID().uuidString)-a.pdf"
        let second = "file:///test-\(UUID().uuidString)-b.pdf"
        defer {
            store.forget(first)
            store.forget(second)
        }

        store.save("first pässword", for: first)
        store.save("second", for: second)
        store.save("second again", for: second)

        #expect(store.password(for: first) == "first pässword")
        #expect(store.password(for: second) == "second again")
        #expect(store.password(for: "file:///never-saved.pdf") == nil)

        store.forget(first)
        #expect(store.password(for: first) == nil)
        #expect(store.password(for: second) == "second again")
    }
}

@MainActor
struct NotesAndSavingTests {
    private func opened(_ engine: FakeEngine = FakeEngine()) async -> ReaderModel {
        let model = ReaderModel(engine: engine, passwords: FakePasswords())
        await model.open(FakeEngine.report)
        return model
    }

    @Test func showsTheNotesInTheFileAndTracksEdits() async {
        let model = await opened()
        #expect(model.notes == "from the file")
        #expect(!model.unsavedChanges)

        model.editNotes("from the file, and more")
        #expect(model.unsavedChanges)

        // Typing the saved text back leaves nothing to save.
        model.editNotes("from the file")
        #expect(!model.unsavedChanges)
    }

    @Test func offersTheNotesForExportOnlyWhenThereAreSome() async {
        let model = await opened()
        #expect(model.canExportNotes)
        #expect(model.notesExportName == "report_notes.txt")

        // Notes that are only blank space are nothing to export.
        model.editNotes(" \n\t")
        #expect(!model.canExportNotes)

        // Notes typed but not saved yet are exported as typed.
        model.editNotes("typed, not saved")
        #expect(model.canExportNotes)
        #expect(model.unsavedChanges)
        #expect(String(decoding: NotesFile(text: model.notes).contents, as: UTF8.self) == "typed, not saved")

        // Without an open document there is nothing to export.
        let empty = ReaderModel(engine: FakeEngine(), passwords: FakePasswords())
        #expect(!empty.canExportNotes)
    }

    @Test func namesTheExportedNotesAfterThePDF() {
        #expect(ReaderModel.notesFileName(for: "Annual Report.pdf") == "Annual Report_notes.txt")
        #expect(ReaderModel.notesFileName(for: "SCAN.PDF") == "SCAN_notes.txt")
        #expect(ReaderModel.notesFileName(for: "draft.v2") == "draft.v2_notes.txt")
        #expect(ReaderModel.notesFileName(for: ".pdf") == "notes.txt")
        #expect(ReaderModel.notesFileName(for: "") == "notes.txt")
    }

    @Test func exportsTheNotesAsUTF8Text() {
        let file = NotesFile(text: "Café – page 3\nSecond line")
        #expect(file.contents == Data("Café – page 3\nSecond line".utf8))
        #expect(NotesFile.readableContentTypes == [.plainText])
    }

    @Test func savesNotesOverTheFileItWasOpenedFrom() async {
        let engine = FakeEngine()
        let model = await opened(engine)
        model.editNotes("new notes")

        #expect(await model.save())

        #expect(engine.document.fileNotes == "new notes")
        #expect(!model.unsavedChanges)
        #expect(!model.saving)
        #expect(model.saveNotice == .saved(name: "report.pdf"))
    }

    @Test func aFailedSaveKeepsTheChangesOpen() async {
        let engine = FakeEngine()
        let model = await opened(engine)
        model.editNotes("new notes")
        engine.document.failSaves()

        #expect(await !model.save())

        #expect(model.notes == "new notes")
        #expect(model.unsavedChanges)
        #expect(model.saveNotice == .saveFailed)
        #expect(engine.document.fileNotes == "from the file")
    }

    @Test func saveAsMakesTheNewFileTheOpenDocument() async {
        let model = await opened()
        model.editNotes("new notes")

        await model.prepareSaveAs()
        #expect(model.saveAsCopy?.url.lastPathComponent == "report.pdf")
        model.savedAs(URL(fileURLWithPath: "/elsewhere/copy.pdf"))

        #expect(model.saveAsCopy == nil)
        #expect(model.name == "copy.pdf")
        #expect(model.tabs == [ReaderTab(id: 1, name: "copy.pdf")])
        #expect(!model.unsavedChanges)
        // Opening the original again opens it afresh, not this tab.
        await model.open(FakeEngine.report)
        #expect(model.tabs.count == 2)
    }

    @Test func cancellingSaveAsLeavesTheChangesUnsaved() async {
        let model = await opened()
        model.editNotes("new notes")
        await model.prepareSaveAs()

        model.saveAsCancelled()

        #expect(model.saveAsCopy == nil)
        #expect(model.unsavedChanges)
        #expect(model.name == "report.pdf")
    }

    @Test func aContinuousCopyIncludesUnsavedNotesAndOpensInATabOfItsOwn() async {
        let engine = FakeEngine()
        let model = await opened(engine)
        model.editNotes("new notes")

        await model.prepareContinuousCopy(trimmingBlankSpace: true)
        #expect(model.continuousCopy?.url.lastPathComponent == "report - continuous.pdf")
        #expect(engine.document.continuousTrims == [true])
        #expect(engine.document.openNotes == "new notes")
        #expect(!model.saving)

        await model.placedContinuousCopy(at: FakeEngine.second)
        #expect(model.continuousCopy == nil)
        #expect(model.tabs.map(\.name) == ["report.pdf", "second.pdf"])
        #expect(model.name == "second.pdf")
        // The original stays open with its changes still unsaved.
        model.switchTab(1)
        #expect(model.unsavedChanges)
        #expect(engine.document.fileNotes == "from the file")
    }

    @Test func aPlacedContinuousCopyOpensEvenWhenTheSheetClosedFirst() async {
        let model = await opened()
        await model.prepareContinuousCopy(trimmingBlankSpace: false)
        // Closing the file mover's sheet clears the copy before it reports the place.
        model.continuousCopyCancelled()

        await model.placedContinuousCopy(at: FakeEngine.second)

        #expect(model.tabs.map(\.name) == ["report.pdf", "second.pdf"])
        #expect(model.name == "second.pdf")
    }

    @Test func cancellingAContinuousCopyOpensNothing() async {
        let engine = FakeEngine()
        let model = await opened(engine)
        await model.prepareContinuousCopy(trimmingBlankSpace: false)
        #expect(engine.document.continuousTrims == [false])

        model.continuousCopyCancelled()

        #expect(model.continuousCopy == nil)
        #expect(model.tabs.count == 1)
    }

    @Test func aContinuousCopyThatCannotBeWrittenSaysSo() async {
        let engine = FakeEngine()
        let model = await opened(engine)
        engine.document.failSaves()

        await model.prepareContinuousCopy(trimmingBlankSpace: false)

        #expect(model.continuousCopy == nil)
        #expect(model.saveNotice == .continuousCopyFailed)
    }

    @Test func continuousCopiesAreNamedAsOnTheDesktop() {
        #expect(ReaderModel.continuousName(for: "report.pdf") == "report - continuous.pdf")
        #expect(ReaderModel.continuousName(for: "Annual Report.PDF") == "Annual Report - continuous.pdf")
        #expect(ReaderModel.continuousName(for: "notes") == "notes - continuous.pdf")
    }

    @Test func tellsWhenDamagedPartsWereLeftOutOfTheSavedFile() async {
        let engine = FakeEngine()
        let model = await opened(engine)
        model.editNotes("new notes")
        engine.document.leaveOut(2)

        await model.save()

        #expect(model.saveNotice == .savedWithPartsLeftOut(2))
    }

    @Test func asksBeforeClosingADocumentWithUnsavedNotes() async {
        let engine = FakeEngine()
        let model = await opened(engine)
        model.editNotes("new notes")

        model.closeTab(1)
        #expect(model.confirmClose == 1)
        #expect(model.tabs.count == 1)

        model.cancelClose()
        #expect(model.confirmClose == nil)
        #expect(model.tabs.count == 1)

        model.closeTab(1)
        model.discardAndClose()
        #expect(model.tabs.isEmpty)
        #expect(engine.document.fileNotes == "from the file")
    }

    @Test func savingFromTheCloseQuestionSavesAndCloses() async {
        let engine = FakeEngine()
        let model = await opened(engine)
        model.editNotes("new notes")
        model.closeTab(1)

        await model.saveAndClose()

        #expect(engine.document.fileNotes == "new notes")
        #expect(model.phase == .empty)
    }

    @Test func aFailedSaveFromTheCloseQuestionKeepsTheDocumentOpen() async {
        let engine = FakeEngine()
        let model = await opened(engine)
        model.editNotes("new notes")
        model.closeTab(1)
        engine.document.failSaves()

        await model.saveAndClose()

        #expect(model.tabs.count == 1)
        #expect(model.notes == "new notes")
    }

    @Test func unsavedNotesStayWithTheirTab() async {
        let model = await opened()
        model.editNotes("new notes")
        await model.open(FakeEngine.second)
        #expect(!model.unsavedChanges)

        // Closing the tab that is not shown still asks, and shows it.
        model.closeTab(1)
        #expect(model.confirmClose == 1)
        #expect(model.documentNumber == 1)
        #expect(model.notes == "new notes")
        #expect(model.unsavedChanges)
    }

    @Test func printsACopyThatIncludesUnsavedNotes() async {
        let engine = FakeEngine()
        let model = await opened(engine)
        model.editNotes("new notes")

        await model.print()

        #expect(model.printFile?.lastPathComponent == "report.pdf")
        #expect(engine.document.openNotes == "new notes")
        model.printStarted()
        #expect(model.printFile == nil)

        engine.document.failSaves()
        await model.print()
        #expect(model.saveNotice == .printFailed)
    }
}

@MainActor
struct RecognitionTests {
    private func opened(_ engine: FakeEngine = FakeEngine()) async -> ReaderModel {
        let model = ReaderModel(engine: engine, passwords: FakePasswords())
        await model.open(FakeEngine.report)
        return model
    }

    @Test func readsTheTextOfThePageShown() async {
        let engine = FakeEngine()
        let model = await opened(engine)
        model.pageShown(1)

        model.recognizePage()
        await model.recognitionFinished()

        #expect(engine.document.recognized == [1])
        #expect(model.recognition == nil)
        #expect(model.saveNotice == .textRecognized(pages: 1, words: 40))
    }

    @Test func readsOnlyThePagesOfTheDocumentThatHaveNoText() async {
        let engine = FakeEngine()
        engine.document.scan([0, 2])
        let model = await opened(engine)

        model.recognizeDocument()
        await model.recognitionFinished()

        #expect(engine.document.recognized == [0, 2])
        #expect(model.saveNotice == .textRecognized(pages: 2, words: 80))

        // A second run finds nothing left to read.
        model.saveNoticeShown()
        model.recognizeDocument()
        await model.recognitionFinished()
        #expect(model.saveNotice == .nothingToRecognize)
    }

    @Test func aSearchThatIsShowingFindsTheTextJustRead() async {
        let model = await opened()
        model.search(for: "total")
        await model.searchFinished()
        let before = model.search.matches.count

        model.recognizePage()
        await model.recognitionFinished()
        await model.searchFinished()

        // The search ran again, over what the document now holds.
        #expect(model.search.query == "total")
        #expect(model.search.matches.count == before)
        #expect(!model.search.running)
    }

    @Test func stoppingClearsTheProgress() async {
        let engine = FakeEngine()
        engine.document.scan([0, 1, 2])
        let model = await opened(engine)
        model.recognizeDocument()

        model.stopRecognition()

        #expect(model.recognition == nil)
        #expect(engine.document.recognized.count < 3)
    }
}

@MainActor
struct ReaderModelTests {
    private func opened(_ engine: FakeEngine = FakeEngine()) async -> ReaderModel {
        let model = ReaderModel(engine: engine, passwords: FakePasswords())
        await model.open(FakeEngine.report)
        return model
    }

    @Test func startsEmpty() {
        let model = ReaderModel(engine: FakeEngine(), passwords: FakePasswords())

        #expect(model.phase == .empty)
        #expect(model.password == .none)
        #expect(model.pages.isEmpty)
    }

    @Test func opensAFileWithItsPagesAndBookmarks() async {
        let engine = FakeEngine()
        let model = await opened(engine)

        #expect(model.phase == .ready)
        #expect(model.name == "report.pdf")
        #expect(model.pages.count == 3)
        #expect(model.documentNumber == 1)
        #expect(model.bookmarks == engine.document.outline)
    }

    @Test func reportsAFileThatCannotBeReadOrIsNotAPDF() async {
        let missing = ReaderModel(engine: FakeEngine(), passwords: FakePasswords())
        await missing.open(URL(fileURLWithPath: "/missing.pdf"))
        #expect(missing.phase == .cannotRead)

        let invalid = ReaderModel(engine: FakeEngine(failure: { _ in .invalid }), passwords: FakePasswords())
        await invalid.open(FakeEngine.report)
        #expect(invalid.phase == .notAPDF)
    }

    @Test func asksForAPasswordUntilItIsRight() async {
        let engine = FakeEngine(failure: { password in
            switch password {
            case nil: .passwordRequired
            case "open": nil
            default: .wrongPassword
            }
        })
        let model = ReaderModel(engine: engine, passwords: FakePasswords())

        await model.open(FakeEngine.report)
        #expect(model.password == .needed)

        await model.submitPassword("nope")
        #expect(model.password == .wrong)

        await model.submitPassword("open")
        #expect(model.password == .none)
        #expect(model.phase == .ready)
    }

    @Test func cancellingThePasswordGoesBackToEmpty() async {
        let model = ReaderModel(engine: FakeEngine(failure: { _ in .passwordRequired }), passwords: FakePasswords())
        await model.open(FakeEngine.report)

        model.cancelPassword()

        #expect(model.phase == .empty)
        #expect(model.password == .none)
    }

    @Test func aFailedOpenKeepsTheDocumentAlreadyShown() async {
        let model = await opened()

        await model.open(URL(fileURLWithPath: "/missing.pdf"))

        #expect(model.phase == .ready)
        #expect(model.name == "report.pdf")
    }

    @Test func drawsAPageAtTheWidthAskedFor() async {
        let engine = FakeEngine()
        let model = await opened(engine)

        #expect(await model.renderPage(1, widthPixels: 1224) != nil)
        #expect(engine.document.drawn == [2.0])
        #expect(await model.renderPage(9, widthPixels: 1224) == nil)
        #expect(await model.renderPage(0, widthPixels: 0) == nil)
    }

    @Test func togglesThePanelBesideThePages() async {
        let model = await opened()

        model.toggleSidebar(.pages)
        #expect(model.sidebar == .pages)
        model.toggleSidebar(.bookmarks)
        #expect(model.sidebar == .bookmarks)
        model.toggleSidebar(.bookmarks)
        #expect(model.sidebar == .none)
    }

    @Test func keepsTheZoomWithinItsLimits() async {
        let model = await opened()

        model.zoomBy(2)
        #expect(model.zoom == 2)
        model.zoomBy(100)
        #expect(model.zoom == ReaderModel.maximumZoom)
        model.setZoom(0)
        #expect(model.zoom == ReaderModel.minimumZoom)
    }

    @Test func doubleTapZoomsInAndBackToTheFittingWidth() async {
        let model = await opened()

        model.doubleTap(page: 1, across: 120, down: 300)
        #expect(model.zoom == ReaderModel.doubleTapZoom)
        let first = model.zoomFocus
        #expect(first?.page == 1)
        #expect(first?.across == 120)
        #expect(first?.down == 300)

        model.doubleTap(page: 1, across: 120, down: 300)
        #expect(model.zoom == 1)
        #expect(model.zoomFocus?.token != first?.token)

        // Pinched in or out, a double tap goes back to the fitting width.
        model.setZoom(1.5)
        model.doubleTap(page: 0, across: 0, down: 0)
        #expect(model.zoom == 1)
        model.setZoom(0.6)
        model.doubleTap(page: 0, across: 0, down: 0)
        #expect(model.zoom == 1)
        // Close enough to the fitting width still zooms in.
        model.setZoom(1.02)
        model.doubleTap(page: 0, across: 0, down: 0)
        #expect(model.zoom == ReaderModel.doubleTapZoom)
    }

    @Test func doubleTapOnAPageThatIsNotThereDoesNothing() async {
        let model = await opened()

        model.doubleTap(page: 9, across: 0, down: 0)
        #expect(model.zoom == 1)
        #expect(model.zoomFocus == nil)
    }

    @Test func goesToAPageOnlyWhenTheDocumentHasIt() async {
        let model = await opened()

        model.goTo(page: 7)
        #expect(model.jump == nil)

        model.goTo(page: 2, top: 40)
        let first = model.jump
        #expect(first?.page == 2)
        #expect(first?.top == 40)

        // The same place asked for again is a new request.
        model.goTo(page: 2, top: 40)
        #expect(model.jump?.token != first?.token)
    }

    @Test func followsABookmarkToItsPage() async {
        let model = await opened()

        model.follow(Bookmark(level: 1, title: "Results", page: 1, top: 120))
        #expect(model.jump?.page == 1)
        #expect(model.jump?.top == 120)

        model.follow(Bookmark(level: 1, title: "Nowhere", page: nil, top: nil))
        #expect(model.jump?.page == 1)
    }

    @Test func followsLinksToPagesAndOpensOnlyWebAndEmailAddresses() async {
        let model = await opened()
        let area = ViewRect(left: 0, top: 0, right: 10, bottom: 10)

        model.follow(PageLink(area: area, target: .page(2, top: nil)))
        #expect(model.jump?.page == 2)

        model.follow(PageLink(area: area, target: .address("https://plaintxtoffice.com/")))
        #expect(model.addressToOpen?.absoluteString == "https://plaintxtoffice.com/")
        model.addressHandled(opened: true)
        #expect(model.addressToOpen == nil)
        #expect(model.linkNotOpened == nil)

        model.follow(PageLink(area: area, target: .address("tel:5551234")))
        #expect(model.addressToOpen == nil)
        #expect(model.linkNotOpened == "tel:5551234")
        model.noticeShown()

        model.follow(PageLink(area: area, target: .other("run.app")))
        #expect(model.linkNotOpened == "run.app")
    }

    @Test func tellsTheUserWhenTheSystemCannotOpenAnAddress() async {
        let model = await opened()
        let area = ViewRect(left: 0, top: 0, right: 10, bottom: 10)
        model.follow(PageLink(area: area, target: .address("mailto:feedback@plaintxtoffice.com")))

        model.addressHandled(opened: false)

        #expect(model.addressToOpen == nil)
        #expect(model.linkNotOpened == "mailto:feedback@plaintxtoffice.com")
    }

    @Test func judgesWhichAddressesLeaveTheApp() {
        #expect(ReaderModel.outsideURL("https://example.com/a") != nil)
        #expect(ReaderModel.outsideURL("HTTP://example.com") != nil)
        #expect(ReaderModel.outsideURL("mailto:feedback@plaintxtoffice.com") != nil)
        #expect(ReaderModel.outsideURL("file:///private/secret.pdf") == nil)
        #expect(ReaderModel.outsideURL("javascript:alert(1)") == nil)
        #expect(ReaderModel.outsideURL("tel:5551234") == nil)
        #expect(ReaderModel.outsideURL("www.example.com") == nil)
    }

    @Test func searchesEveryPageAndGoesToTheFirstMatch() async {
        let model = await opened()
        model.startSearch()

        model.search(for: "total")
        #expect(model.search.running)
        await model.searchFinished()

        #expect(!model.search.running)
        #expect(model.search.matches.map(\.page) == [0, 2, 2])
        #expect(model.search.current == 0)
        #expect(model.jump?.page == 0)
    }

    @Test func stepsThroughMatchesAndWrapsAround() async {
        let model = await opened()
        model.search(for: "total")
        await model.searchFinished()

        model.nextMatch()
        #expect(model.search.current == 1)
        #expect(model.jump?.page == 2)
        model.nextMatch()
        model.nextMatch()
        #expect(model.search.current == 0)
        model.previousMatch()
        #expect(model.search.current == 2)
    }

    @Test func aNewQueryReplacesTheOldResults() async {
        let model = await opened()
        model.search(for: "total")
        await model.searchFinished()

        model.search(for: "absent")
        await model.searchFinished()
        #expect(model.search.matches.isEmpty)
        #expect(model.search.current == -1)

        model.search(for: "")
        #expect(!model.search.running)
    }

    @Test func endingTheSearchClearsIt() async {
        let model = await opened()
        model.startSearch()
        model.search(for: "total")
        await model.searchFinished()

        model.endSearch()

        #expect(model.search == SearchState())
    }

    @Test func selectsTheWordPressedAndStretchesToAnother() async {
        let model = await opened()

        await model.selectWord(page: 0, across: 80, down: 105)
        #expect(model.selection?.text == "Total")
        #expect(model.selection?.page == 0)

        model.extendSelection(across: 80, down: 125)
        #expect(model.selection?.text == "Total sales\nrose")
        #expect(model.selection?.areas.count == 3)

        // Back before the word it started on: the selection turns round.
        model.extendSelection(across: 80, down: 105)
        #expect(model.selection?.text == "Total")

        model.clearSelection()
        #expect(model.selection == nil)
    }

    @Test func pressingWhereNoWordIsSelectsNothing() async {
        let model = await opened()
        await model.selectWord(page: 0, across: 80, down: 105)

        await model.selectWord(page: 0, across: 500, down: 700)

        #expect(model.selection == nil)
    }

    @Test func aSelectionDoesNotFollowToAnotherTab() async {
        let model = await opened()
        await model.selectWord(page: 0, across: 80, down: 105)

        await model.open(FakeEngine.second)
        #expect(model.selection == nil)

        model.switchTab(1)
        #expect(model.selection == nil)
    }

    @Test func changingToSinglePageViewStaysOnThePageShown() async {
        let model = await opened()
        model.pageShown(2)

        model.setSinglePage(true)

        #expect(model.singlePage)
        #expect(model.jump?.page == 2)

        // The choice is the reader's: another document opens the same way.
        await model.open(FakeEngine.second)
        #expect(model.singlePage)

        model.setSinglePage(false)
        #expect(!model.singlePage)
    }

    @Test func opensEachDocumentInItsOwnTab() async {
        let model = await opened()
        model.toggleSidebar(.pages)
        model.zoomBy(2)

        await model.open(FakeEngine.second)

        #expect(model.tabs == [ReaderTab(id: 1, name: "report.pdf"), ReaderTab(id: 2, name: "second.pdf")])
        #expect(model.documentNumber == 2)
        #expect(model.name == "second.pdf")
        #expect(model.zoom == 1)
        // The panel the user chose stays.
        #expect(model.sidebar == .pages)
    }

    @Test func switchingTabsBringsBackEachDocumentsView() async {
        let engine = FakeEngine()
        let model = await opened(engine)
        model.zoomBy(2)
        model.search(for: "total")
        await model.searchFinished()
        await model.open(FakeEngine.second)

        model.switchTab(1)

        #expect(model.documentNumber == 1)
        #expect(model.name == "report.pdf")
        #expect(model.zoom == 2)
        #expect(model.search.matches.count == 3)
        #expect(model.bookmarks == engine.document.outline)
        // What is drawn now comes from the document shown.
        _ = await model.renderPage(0, widthPixels: 612)
        #expect(engine.document.drawn == [1.0])
    }

    @Test func openingAFileThatIsAlreadyOpenShowsItsTab() async {
        let model = await opened()
        await model.open(FakeEngine.second)

        await model.open(FakeEngine.report)

        #expect(model.tabs.count == 2)
        #expect(model.documentNumber == 1)
    }

    @Test func closingTabsShowsTheNeighborAndThenNothing() async {
        let model = await opened()
        await model.open(FakeEngine.second)

        model.closeTab(1)
        #expect(model.tabs == [ReaderTab(id: 2, name: "second.pdf")])
        #expect(model.documentNumber == 2)

        model.closeTab(2)
        #expect(model.phase == .empty)
        #expect(model.tabs.isEmpty)
        #expect(await model.renderPage(0, widthPixels: 612) == nil)
    }

    @Test func closingTheShownTabShowsTheOneAfterIt() async {
        let model = await opened()
        await model.open(FakeEngine.second)
        model.switchTab(1)

        model.closeTab(1)

        #expect(model.documentNumber == 2)
        #expect(model.name == "second.pdf")
    }
}

@MainActor
struct TextReplacementTests {
    private func selected(_ engine: FakeEngine = FakeEngine()) async -> ReaderModel {
        let model = ReaderModel(engine: engine, passwords: FakePasswords())
        await model.open(FakeEngine.report)
        await model.selectWord(page: 0, across: 110, down: 105)
        return model
    }

    @Test func replacingShowsTheSelectedRunAndChangesThePage() async {
        let engine = FakeEngine()
        let model = await selected(engine)

        await model.beginReplacingSelection()
        guard let request = model.replacement else {
            Issue.record("no replacement was asked for")
            return
        }
        #expect(request.original == "Total sales")
        #expect(request.page == 0)

        await model.replaceText(request, with: "Total costs")

        #expect(engine.document.replacements == ["Total costs"])
        #expect(model.replacement == nil)
        #expect(model.selection == nil)
        #expect(model.unsavedChanges)
        #expect(model.contentVersion == 1)
        #expect(model.editedPage == 0)
    }

    @Test func aReplacementWorksEvenWhenTheFieldClosedFirst() async {
        let engine = FakeEngine()
        let model = await selected(engine)
        await model.beginReplacingSelection()
        guard let request = model.replacement else {
            Issue.record("no replacement was asked for")
            return
        }
        // Closing the alert cancels before the Replace button's work runs.
        model.cancelReplacement()

        await model.replaceText(request, with: "Total costs")

        #expect(engine.document.replacements == ["Total costs"])
        #expect(model.unsavedChanges)
    }

    @Test func unchangedTextChangesNothing() async {
        let engine = FakeEngine()
        let model = await selected(engine)
        await model.beginReplacingSelection()
        guard let request = model.replacement else {
            Issue.record("no replacement was asked for")
            return
        }

        await model.replaceText(request, with: "Total sales")

        #expect(engine.document.replacements.isEmpty)
        #expect(!model.unsavedChanges)
        #expect(model.contentVersion == 0)
    }

    @Test func aSelectionOverNoEditableTextSaysSo() async {
        let model = ReaderModel(engine: FakeEngine(), passwords: FakePasswords())
        await model.open(FakeEngine.report)
        await model.selectWord(page: 0, across: 80, down: 125)

        await model.beginReplacingSelection()

        #expect(model.replacement == nil)
        #expect(model.saveNotice == .noEditableText)
    }

    @Test func aReplacementThatFailsSaysSoAndChangesNothing() async {
        let engine = FakeEngine()
        let model = await selected(engine)
        await model.beginReplacingSelection()
        guard let request = model.replacement else {
            Issue.record("no replacement was asked for")
            return
        }
        engine.document.failSaves()

        await model.replaceText(request, with: "Total costs")

        #expect(model.saveNotice == .replaceFailed)
        #expect(!model.unsavedChanges)
        #expect(model.contentVersion == 0)
    }

    @Test func anEditedPageIsUnsavedUntilSavedAndAcrossTabs() async {
        let model = await selected()
        await model.beginReplacingSelection()
        if let request = model.replacement { await model.replaceText(request, with: "Total costs") }

        await model.open(FakeEngine.second)
        #expect(!model.unsavedChanges)
        model.switchTab(1)
        #expect(model.unsavedChanges)

        #expect(await model.save())
        #expect(!model.unsavedChanges)
    }
}
