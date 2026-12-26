import Foundation
import Observation

/// Where the reader is in opening a document.
enum ReaderPhase: Equatable {
    /// No document is open.
    case empty
    /// A file is being read and opened.
    case opening
    /// A document is open.
    case ready
    /// The chosen file could not be read.
    case cannotRead
    /// The chosen file is not a PDF the engine can open.
    case notAPDF
}

/// The password prompt for a protected document.
enum PasswordPrompt: Equatable {
    case none
    /// Ask for the password.
    case needed
    /// Ask again: the last password was wrong.
    case wrong
}

/// The panel beside the pages.
enum Sidebar: Equatable {
    case none
    /// Small images of the pages.
    case pages
    /// The document's outline.
    case bookmarks
    /// The notes kept inside the document.
    case notes
}

/// What to tell the user about a save or a print, once.
enum SaveNotice: Equatable {
    /// The document was saved under this name.
    case saved(name: String)
    /// The document was saved, without this many damaged parts that could not be read.
    case savedWithPartsLeftOut(Int)
    /// The document could not be saved; the changes are still open.
    case saveFailed
    /// The document could not be prepared for printing.
    case printFailed
    /// The continuous-page copy could not be written; the document is unchanged.
    case continuousCopyFailed
    /// The selection covers no text the page itself shows, so it cannot be replaced.
    case noEditableText
    /// The text could not be replaced; the page is unchanged.
    case replaceFailed
    /// Text was read from this many page images, this many words in all.
    case textRecognized(pages: Int, words: Int)
    /// No page needed reading: every page has text already.
    case nothingToRecognize
}

/// Reading text from page images: `done` of `total` pages are read.
struct RecognitionProgress: Equatable {
    var done: Int
    var total: Int
}

/// One place the search found its text: on `page`, covering `areas`.
struct SearchMatch: Equatable {
    var page: Int
    var areas: [ViewRect]
}

/// The search for text in the document.
struct SearchState: Equatable {
    /// Whether the search bar is shown.
    var active = false
    var query = ""
    /// Whether pages are still being searched.
    var running = false
    var matches: [SearchMatch] = []
    /// The match the reader is at, or -1 before any is chosen.
    var current = -1
}

/// A request to scroll to `page`, `top` points down it. A new `token` is a new request.
struct PageJump: Equatable {
    var page: Int
    var top: Double
    var token: Int
}

/// A request to bring a place of `page`, `across` and `down` points into it,
/// to the middle of the screen after the zoom changed. A new `token` is a new request.
struct ZoomFocus: Equatable {
    var page: Int
    var across: Double
    var down: Double
    var token: Int
}

/// An open document's tab: `id` names it for as long as it is open.
struct ReaderTab: Equatable, Identifiable {
    var id: Int
    var name: String
}

/// Holds the reader's state: the open documents, and for the one shown its
/// sidebar, zoom and search. Each document keeps its own zoom and search
/// while another is shown.
@Observable
final class ReaderModel {
    private(set) var phase: ReaderPhase = .empty
    private(set) var password: PasswordPrompt = .none
    /// The open documents, in the order of their tabs.
    private(set) var tabs: [ReaderTab] = []
    /// The id of the tab that is shown, or 0 when none is. Every document
    /// opened gets a new one, so the screen can tell what it drew for another.
    private(set) var documentNumber = 0
    private(set) var name = ""
    private(set) var pages: [PageSize] = []
    /// The width of a page as a multiple of the width that fits the screen.
    private(set) var zoom = 1.0
    private(set) var sidebar: Sidebar = .none
    private(set) var bookmarks: [Bookmark] = []
    private(set) var search = SearchState()
    /// The words the user selected, if any.
    private(set) var selection: TextSelection?
    /// The run of text the user is replacing, while its field is shown.
    private(set) var replacement: TextReplacement?
    /// Goes up each time a page's content changes, so the screen draws it again.
    private(set) var contentVersion = 0
    /// The page whose content changed last.
    private(set) var editedPage = 0
    private(set) var jump: PageJump?
    /// The place a double tap zoomed in or out at, to keep in view.
    private(set) var zoomFocus: ZoomFocus?
    /// A web or email address to hand to the system, once.
    private(set) var addressToOpen: URL?
    /// A link the app did not open, to tell the user once.
    private(set) var linkNotOpened: String?
    /// Whether the user turned on remembering the passwords of protected PDFs.
    private(set) var rememberPasswords: Bool
    /// Whether to tell the user, once, that the saved passwords were deleted.
    private(set) var passwordsForgotten = false
    /// Whether one page is shown at a time instead of all of them one under another.
    private(set) var singlePage = false
    /// The notes kept inside the document, as the user last typed them.
    private(set) var notes = ""
    /// Goes up when the notes are replaced from the file, so the notes field starts over.
    private(set) var notesVersion = 0
    /// Whether the document has changes that are not saved.
    private(set) var unsavedChanges = false
    /// Whether the document is being saved.
    private(set) var saving = false
    /// The tab the user asked to close while it has unsaved changes, to ask about.
    private(set) var confirmClose: Int?
    /// A checked copy for Save As to move where the user chooses, once.
    private(set) var saveAsCopy: SavedCopy?
    /// A continuous-page copy for the user to place, once; it then opens in a tab.
    private(set) var continuousCopy: ContinuousCopy?
    /// A copy of the document to hand to the print service, once.
    private(set) var printFile: URL?
    /// What to tell the user about a save, a print, or reading text, once.
    private(set) var saveNotice: SaveNotice?
    /// How far reading text from page images has come, while it runs.
    private(set) var recognition: RecognitionProgress?

    /// The narrowest and widest a page gets, as multiples of the fitting width.
    static let minimumZoom = 0.5
    static let maximumZoom = 5.0
    /// The zoom a double tap at the fitting width goes to.
    static let doubleTapZoom = 2.0

    private static let searchPause: Duration = .milliseconds(250)
    private static let matchMargin = 48.0

    /// A document that is open, and its zoom and search from when it was last put aside.
    private struct OpenTab {
        var id: Int
        var url: URL
        var document: any PDFDocumentHandle
        var zoom = 1.0
        var bookmarks: [Bookmark] = []
        var search = SearchState()
        /// The name of the file, which Save As changes.
        var name: String
        /// The notes as the user last typed them, and as they are in the file.
        var notes = ""
        var savedNotes = ""
        /// Whether a page's content was changed since the file was last saved.
        var contentEdited = false

        var hasUnsavedChanges: Bool { contentEdited || notes != savedNotes }
    }

    private let engine: any PDFEngine
    private let passwords: any PasswordStore
    private var openTabs: [OpenTab] = []
    private var tabIDs = 0
    /// The document that is shown.
    private var document: (any PDFDocumentHandle)?
    private var pending: URL?
    private var searching: Task<Void, Never>?
    private var recognizing: Task<Void, Never>?
    private var jumps = 0
    /// The words of the page a selection is on, and the word it started at.
    private var selectionWords: [PageWord] = []
    private var selectionStart = 0
    /// The page the screen shows, as it last reported. Not observed: it changes with every scroll.
    @ObservationIgnored private var shownPage = 0

    init(engine: any PDFEngine, passwords: any PasswordStore) {
        self.engine = engine
        self.passwords = passwords
        rememberPasswords = passwords.remembering()
    }

    /// Turns remembering the passwords of protected PDFs on or off.
    func setRememberPasswords(_ isOn: Bool) {
        passwords.setRemembering(isOn)
        rememberPasswords = isOn
    }

    /// Deletes every saved password, after the user confirmed.
    func forgetSavedPasswords() {
        passwords.forgetAll()
        passwordsForgotten = true
    }

    /// The screen told the user the saved passwords were deleted.
    func passwordsForgottenShown() {
        passwordsForgotten = false
    }

    /// Opens the file the user chose or another app sent. A file that is
    /// already open is shown again instead of being opened twice.
    func open(_ url: URL) async {
        if let tab = openTabs.first(where: { $0.url == url }) {
            switchTab(tab.id)
            return
        }
        phase = .opening
        password = .none
        await open(url, password: nil)
    }

    /// Tries the password the user typed for the protected file.
    func submitPassword(_ typed: String) async {
        guard let url = pending else { return }
        password = .none
        await open(url, password: typed)
    }

    /// Gives up opening the protected file.
    func cancelPassword() {
        pending = nil
        password = .none
        phase = phaseWithoutNewDocument(.empty)
    }

}

// MARK: - Tabs

extension ReaderModel {
    /// Shows another open document.
    func switchTab(_ id: Int) {
        guard id != documentNumber, let tab = openTabs.first(where: { $0.id == id }) else { return }
        putActiveAside()
        show(tab)
    }

    /// Closes an open document. One with unsaved changes is shown and asked
    /// about first. Closing the one shown shows its neighbor.
    func closeTab(_ id: Int) {
        guard let tab = openTabs.first(where: { $0.id == id }) else { return }
        let unsaved = id == documentNumber ? unsavedChanges : tab.hasUnsavedChanges
        if unsaved {
            switchTab(id)
            confirmClose = id
        } else {
            closeNow(id)
        }
    }

    /// Leaves the document with unsaved changes open.
    func cancelClose() {
        confirmClose = nil
    }

    /// Closes the document the user was asked about, without saving its changes.
    func discardAndClose() {
        guard let id = confirmClose else { return }
        confirmClose = nil
        closeNow(id)
    }

    /// Saves the document the user was asked about, and closes it if that worked.
    func saveAndClose() async {
        guard let id = confirmClose else { return }
        confirmClose = nil
        if await save(), documentNumber == id { closeNow(id) }
    }

}

// MARK: - Notes, Saving and Printing

extension ReaderModel {
    /// Reads the text on the image of the page shown, so it can be searched and selected.
    func recognizePage() {
        recognize(only: shownPage)
    }

    /// Reads the text on every page image that has no text yet.
    func recognizeDocument() {
        recognize(only: nil)
    }

    /// Stops reading page images. What was read so far stays.
    func stopRecognition() {
        recognizing?.cancel()
        recognizing = nil
        recognition = nil
    }

    /// Waits until the reading of page images that is running has finished.
    func recognitionFinished() async {
        await recognizing?.value
    }

    private func recognize(only: Int?) {
        guard recognizing == nil, let index = activeIndex else { return }
        let tab = openTabs[index]
        let count = pages.count
        recognizing = Task {
            defer { recognizing = nil }
            var wanted: [Int] = []
            if let only {
                wanted = [only]
            } else {
                for page in 0..<count where await tab.document.needsRecognition(page: page) {
                    wanted.append(page)
                }
            }
            if Task.isCancelled { return }
            guard !wanted.isEmpty else {
                saveNotice = .nothingToRecognize
                return
            }
            var read = 0
            var words = 0
            for page in wanted {
                recognition = RecognitionProgress(done: read, total: wanted.count)
                words += await tab.document.recognizeWords(page: page) ?? 0
                if Task.isCancelled { return }
                read += 1
            }
            recognition = nil
            saveNotice = .textRecognized(pages: read, words: words)
            // A search that is showing now also finds the text just read.
            let query = search.query
            if documentNumber == tab.id, !query.trimmingCharacters(in: .whitespaces).isEmpty {
                search.query = ""
                search(for: query)
            }
        }
    }

    /// Whether there are notes to export as a text file.
    var canExportNotes: Bool {
        phase == .ready && !notes.trimmingCharacters(in: .whitespacesAndNewlines).isEmpty
    }

    /// The file name suggested for the exported notes of the shown document.
    var notesExportName: String {
        Self.notesFileName(for: name)
    }

    /// The name of the text file for the notes of the PDF named `pdf`:
    /// `Report.pdf` gives `Report_notes.txt`.
    static func notesFileName(for pdf: String) -> String {
        var base = pdf
        if base.lowercased().hasSuffix(".pdf") {
            base.removeLast(4)
        }
        base = base.trimmingCharacters(in: .whitespaces)
        return base.isEmpty ? "notes.txt" : "\(base)_notes.txt"
    }

    /// The user typed in the notes.
    func editNotes(_ text: String) {
        guard let index = activeIndex, text != notes else { return }
        notes = text
        unsavedChanges = openTabs[index].contentEdited || text != openTabs[index].savedNotes
    }

    /// Saves the document over the file it was opened from. Returns whether it worked.
    @discardableResult
    func save() async -> Bool {
        guard let index = activeIndex else { return false }
        let tab = openTabs[index]
        let typed = notes
        saving = true
        let outcome: SaveOutcome = await tab.document.setNotes(typed) ? await tab.document.save() : .failed
        saving = false
        guard case .saved(let leftOut) = outcome else {
            saveNotice = .saveFailed
            return false
        }
        finishSave(tab.id, notes: typed, leftOut: leftOut)
        return true
    }

    /// Writes a checked copy for Save As; the screen then asks where to put it.
    func prepareSaveAs() async {
        guard let index = activeIndex else { return }
        let tab = openTabs[index]
        saving = true
        let copy = await tab.document.setNotes(notes) ? await tab.document.writeCopy(named: tab.name) : nil
        saving = false
        if let copy {
            saveAsCopy = copy
        } else {
            saveNotice = .saveFailed
        }
    }

    /// The user placed the Save As copy at `url`, which the open document then is.
    func savedAs(_ url: URL) {
        guard let copy = saveAsCopy, let index = activeIndex else { return }
        saveAsCopy = nil
        openTabs[index].url = url
        openTabs[index].name = url.lastPathComponent
        finishSave(openTabs[index].id, notes: notes, leftOut: copy.leftOut)
    }

    /// The user did not place the Save As copy; it is deleted.
    func saveAsCancelled() {
        guard let copy = saveAsCopy else { return }
        saveAsCopy = nil
        try? FileManager.default.removeItem(at: copy.url.deletingLastPathComponent())
    }

    /// The file name suggested for a continuous-page copy, as the desktop apps name it.
    static func continuousName(for name: String) -> String {
        let stem = (name as NSString).deletingPathExtension
        return "\(stem.isEmpty ? name : stem) - continuous.pdf"
    }

    /// Writes a copy with the pages joined into one tall page, including
    /// unsaved notes; the screen then asks where to put it. The open document
    /// is not changed.
    func prepareContinuousCopy(trimmingBlankSpace: Bool) async {
        guard let index = activeIndex else { return }
        let tab = openTabs[index]
        saving = true
        let copy =
            await tab.document.setNotes(notes)
            ? await tab.document.writeContinuousCopy(
                named: Self.continuousName(for: tab.name), trimmingBlankSpace: trimmingBlankSpace)
            : nil
        saving = false
        if let copy {
            continuousCopy = copy
        } else {
            saveNotice = .continuousCopyFailed
        }
    }

    /// The user placed the continuous-page copy at `url`; it opens in a tab of its own.
    /// The file mover may close its sheet, which clears the copy, before it
    /// reports where the file went, so this does not depend on the copy.
    func placedContinuousCopy(at url: URL) async {
        continuousCopy = nil
        await open(url)
    }

    /// The user did not place the continuous-page copy; it is deleted.
    func continuousCopyCancelled() {
        guard let copy = continuousCopy else { return }
        continuousCopy = nil
        try? FileManager.default.removeItem(at: copy.url.deletingLastPathComponent())
    }

    /// Prepares a copy of the document for the system's print service.
    func print() async {
        guard let index = activeIndex else { return }
        let tab = openTabs[index]
        // Print what is on screen, including notes not yet saved.
        _ = await tab.document.setNotes(notes)
        if let copy = await tab.document.printCopy() {
            printFile = copy
        } else {
            saveNotice = .printFailed
        }
    }

    /// The screen handed the print copy to the print service.
    func printStarted() {
        printFile = nil
    }

    /// The screen told the user about the save or the print.
    func saveNoticeShown() {
        saveNotice = nil
    }

    private var activeIndex: Int? {
        openTabs.firstIndex { $0.id == documentNumber }
    }

    private func finishSave(_ id: Int, notes saved: String, leftOut: Int) {
        guard let index = openTabs.firstIndex(where: { $0.id == id }) else { return }
        openTabs[index].savedNotes = saved
        openTabs[index].contentEdited = false
        tabs = openTabs.map { ReaderTab(id: $0.id, name: $0.name) }
        if documentNumber == id {
            name = openTabs[index].name
            unsavedChanges = notes != saved
        }
        saveNotice = leftOut > 0 ? .savedWithPartsLeftOut(leftOut) : .saved(name: openTabs[index].name)
    }

    private func closeNow(_ id: Int) {
        guard let index = openTabs.firstIndex(where: { $0.id == id }) else { return }
        openTabs.remove(at: index)
        tabs = openTabs.map { ReaderTab(id: $0.id, name: $0.name) }
        guard id == documentNumber else { return }
        searching?.cancel()
        stopRecognition()
        clearSelection()
        document = nil
        if let next = openTabs.indices.contains(index) ? openTabs[index] : openTabs.last {
            show(next)
        } else {
            phase = .empty
            documentNumber = 0
            name = ""
            pages = []
            zoom = 1
            bookmarks = []
            search = SearchState()
            jump = nil
            zoomFocus = nil
            notes = ""
            notesVersion += 1
            unsavedChanges = false
        }
    }

    /// Keeps the active document's zoom and search, to show again later.
    private func putActiveAside() {
        searching?.cancel()
        stopRecognition()
        clearSelection()
        guard let index = openTabs.firstIndex(where: { $0.id == documentNumber }) else { return }
        openTabs[index].zoom = zoom
        openTabs[index].notes = notes
        openTabs[index].bookmarks = bookmarks
        // A search that was stopped half way would show only part of its matches.
        openTabs[index].search = search.running ? SearchState() : search
    }

    private func show(_ tab: OpenTab) {
        document = tab.document
        tabs = openTabs.map { ReaderTab(id: $0.id, name: $0.name) }
        documentNumber = tab.id
        phase = .ready
        password = .none
        name = tab.name
        notes = tab.notes
        notesVersion += 1
        unsavedChanges = tab.hasUnsavedChanges
        saving = false
        confirmClose = nil
        pages = tab.document.pageSizes
        zoom = tab.zoom
        bookmarks = tab.bookmarks
        search = tab.search
        jump = nil
        zoomFocus = nil
    }

}

// MARK: - Drawing Pages

extension ReaderModel {
    /// Draws a page `widthPixels` wide, or nil when it cannot be drawn. The
    /// screen keeps the images; nothing drawn is held here.
    func renderPage(_ page: Int, widthPixels: Int) async -> PageImage? {
        guard let document, pages.indices.contains(page), widthPixels > 0, pages[page].width > 0 else { return nil }
        return await document.render(page: page, scale: Double(widthPixels) / pages[page].width)
    }

    /// The links on a page; empty when there are none or the document is gone.
    func pageLinks(_ page: Int) async -> [PageLink] {
        await document?.links(page: page) ?? []
    }

}

// MARK: - Selection, Zoom, Jumps and Links

extension ReaderModel {
    /// Selects the word the user pressed and held on, at a point of a page in points.
    func selectWord(page: Int, across: Double, down: Double) async {
        guard let document else { return }
        let number = documentNumber
        let words = await document.words(page: page)
        guard number == documentNumber else { return }
        guard let word = Selecting.wordAt(words, across: across, down: down) else {
            clearSelection()
            return
        }
        selectionWords = words
        selectionStart = word
        selection = TextSelection(page: page, words: words, from: word, to: word)
    }

    /// Stretches the selection to the word under the finger, on the page it started on.
    func extendSelection(across: Double, down: Double) {
        guard
            let page = selection?.page,
            let word = Selecting.wordAt(selectionWords, across: across, down: down)
        else { return }
        selection = TextSelection(page: page, words: selectionWords, from: selectionStart, to: word)
    }

    /// Puts the selection away.
    func clearSelection() {
        selectionWords = []
        selection = nil
    }

    /// Asks to replace the selected text: shows the run it is in, for the
    /// user to change, or says that the selection covers no editable text.
    func beginReplacingSelection() async {
        guard let document, let selection else { return }
        let number = documentNumber
        let text = await document.selectedRunText(page: selection.page, areas: selection.areas)
        guard number == documentNumber else { return }
        guard let text else {
            saveNotice = .noEditableText
            return
        }
        replacement = TextReplacement(page: selection.page, areas: selection.areas, original: text)
    }

    /// Replaces the run `request` found with `text`. Unchanged text changes nothing.
    /// The request is passed in, not read back, because the field may close,
    /// and cancel, before its button's work runs.
    func replaceText(_ request: TextReplacement, with text: String) async {
        replacement = nil
        guard let document, let index = activeIndex else { return }
        guard text != request.original else { return }
        guard await document.replaceText(page: request.page, areas: request.areas, with: text) else {
            saveNotice = .replaceFailed
            return
        }
        openTabs[index].contentEdited = true
        unsavedChanges = true
        clearSelection()
        editedPage = request.page
        contentVersion += 1
    }

    /// The user closed the replacement without changing the text.
    func cancelReplacement() {
        replacement = nil
    }

    /// Shows or hides a panel beside the pages. Choosing the one shown hides it.
    func toggleSidebar(_ chosen: Sidebar) {
        sidebar = sidebar == chosen ? .none : chosen
    }

    /// Makes the pages wider or narrower by `factor`, within the zoom limits.
    func zoomBy(_ factor: Double) {
        setZoom(zoom * factor)
    }

    /// Sets the page width as a multiple of the width that fits the screen.
    func setZoom(_ wanted: Double) {
        zoom = min(max(wanted, Self.minimumZoom), Self.maximumZoom)
    }

    /// Zooms in at a place the user double tapped, `across` and `down` points
    /// into `page`; a page zoomed in or out by any amount goes back to the
    /// fitting width instead. Either way the place is kept in view.
    func doubleTap(page: Int, across: Double, down: Double) {
        guard pages.indices.contains(page) else { return }
        setZoom(abs(zoom - 1) < 0.05 ? Self.doubleTapZoom : 1)
        jumps += 1
        zoomFocus = ZoomFocus(page: page, across: across, down: down, token: jumps)
    }

    /// The screen shows this page now; kept to come back to when the view changes.
    func pageShown(_ page: Int) {
        shownPage = page
    }

    /// Shows one page at a time, or all of them one under another, staying on the page.
    func setSinglePage(_ isOn: Bool) {
        guard isOn != singlePage else { return }
        let page = shownPage
        singlePage = isOn
        goTo(page: page)
    }

    /// Scrolls to a page, `top` points down it.
    func goTo(page: Int, top: Double = 0) {
        guard pages.indices.contains(page) else { return }
        jumps += 1
        jump = PageJump(page: page, top: max(top, 0), token: jumps)
    }

    /// Follows a bookmark, when it leads to a page.
    func follow(_ bookmark: Bookmark) {
        if let page = bookmark.page { goTo(page: page, top: bookmark.top ?? 0) }
    }

    /// Follows a link the user tapped. Only web and email addresses leave the app.
    func follow(_ link: PageLink) {
        switch link.target {
        case .page(let page, let top):
            goTo(page: page, top: top ?? 0)
        case .address(let address):
            if let url = Self.outsideURL(address) {
                addressToOpen = url
            } else {
                linkNotOpened = address
            }
        case .other(let name):
            linkNotOpened = name
        }
    }

    /// The screen handed the address to the system; `opened` says whether it took it.
    func addressHandled(opened: Bool) {
        if !opened, let address = addressToOpen { linkNotOpened = address.absoluteString }
        addressToOpen = nil
    }

    /// The screen showed the notice about a link.
    func noticeShown() {
        linkNotOpened = nil
    }

}

// MARK: - Search

extension ReaderModel {
    /// Shows the search bar.
    func startSearch() {
        search.active = true
    }

    /// Hides the search bar and clears what was found.
    func endSearch() {
        searching?.cancel()
        search = SearchState()
    }

    /// Searches the document for `query` as the user types it.
    func search(for query: String) {
        guard query != search.query else { return }
        searching?.cancel()
        guard let document, !query.trimmingCharacters(in: .whitespaces).isEmpty else {
            search = SearchState(active: true, query: query)
            return
        }
        search = SearchState(active: true, query: query, running: true)
        let count = pages.count
        searching = Task {
            // Wait for a pause in typing before reading every page.
            try? await Task.sleep(for: Self.searchPause)
            for page in 0..<count {
                if Task.isCancelled { return }
                let places = await document.search(page: page, for: query)
                if Task.isCancelled { return }
                let found = places.map { SearchMatch(page: page, areas: $0.areas) }
                guard let first = found.first else { continue }
                let wasEmpty = search.matches.isEmpty
                search.matches.append(contentsOf: found)
                // Show the first match as soon as it is found.
                if wasEmpty {
                    search.current = 0
                    jumpTo(first)
                }
            }
            search.running = false
        }
    }

    /// Waits until the search that is running has read every page.
    func searchFinished() async {
        await searching?.value
    }

    /// Goes to the next match, from the last back to the first.
    func nextMatch() {
        stepMatch(1)
    }

    /// Goes to the previous match, from the first back to the last.
    func previousMatch() {
        stepMatch(-1)
    }

    private func stepMatch(_ step: Int) {
        guard !search.matches.isEmpty else { return }
        let count = search.matches.count
        search.current = ((search.current + step) % count + count) % count
        jumpTo(search.matches[search.current])
    }

    /// A jump that leaves a little of the page above the match in view.
    private func jumpTo(_ match: SearchMatch) {
        let top = match.areas.map(\.top).min() ?? 0
        goTo(page: match.page, top: top - Self.matchMargin)
    }

}

// MARK: - Opening

extension ReaderModel {
    private func open(_ url: URL, password typed: String?) async {
        // A saved password is tried before the user is asked for one.
        let address = url.absoluteString
        let saved = typed == nil && rememberPasswords ? passwords.password(for: address) : nil
        var result = await engine.open(url: url, password: typed ?? saved)
        if saved != nil, case .failure(.wrongPassword) = result {
            // The file's password changed since it was saved.
            passwords.forget(address)
            result = .failure(.passwordRequired)
        }
        switch result {
        case .success(let opened):
            if let typed, rememberPasswords { passwords.save(typed, for: address) }
            pending = nil
            putActiveAside()
            tabIDs += 1
            let tab = OpenTab(id: tabIDs, url: url, document: opened, name: opened.name)
            openTabs.append(tab)
            show(tab)
            let outline = await opened.bookmarks()
            let inFile = await opened.notes()
            if let index = openTabs.firstIndex(where: { $0.id == tab.id }) {
                openTabs[index].bookmarks = outline
                openTabs[index].notes = inFile
                openTabs[index].savedNotes = inFile
            }
            // Unless the user went to another tab meanwhile.
            if documentNumber == tab.id {
                bookmarks = outline
                notes = inFile
                notesVersion += 1
            }
        case .failure(.passwordRequired):
            askForPassword(url, .needed)
        case .failure(.wrongPassword):
            askForPassword(url, .wrong)
        case .failure(.cannotRead):
            pending = nil
            phase = phaseWithoutNewDocument(.cannotRead)
        case .failure(.invalid):
            pending = nil
            phase = phaseWithoutNewDocument(.notAPDF)
        }
    }

    private func askForPassword(_ url: URL, _ prompt: PasswordPrompt) {
        pending = url
        phase = phaseWithoutNewDocument(.empty)
        password = prompt
    }

    /// A document that is already open stays on screen when another fails to open.
    private func phaseWithoutNewDocument(_ otherwise: ReaderPhase) -> ReaderPhase {
        document != nil ? .ready : otherwise
    }

    /// The address as a URL when it may be handed to the system: web pages
    /// and email only. A PDF can carry any address, such as one that dials
    /// a number or opens another app.
    nonisolated static func outsideURL(_ address: String) -> URL? {
        guard
            let url = URL(string: address), let scheme = url.scheme?.lowercased(),
            ["http", "https", "mailto"].contains(scheme)
        else { return nil }
        return url
    }
}
