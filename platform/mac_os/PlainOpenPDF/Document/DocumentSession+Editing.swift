import CoreGraphics
import Foundation

/// A rectangle of a page chosen for removing what it shows.
struct RegionSelection: Equatable {
    var page: Int
    var rect: PageRect
}

/// A run of text being replaced.
struct ReplacementRequest: Equatable, Identifiable {
    var page: Int
    var span: TextSpan
    var id: String { "\(page):\(span.originX):\(span.originY)" }
}

/// A bookmark being added or renamed.
struct BookmarkEdit: Equatable, Identifiable {
    /// The bookmark's place in the outline, or nil for a new one.
    var index: Int?
    var title: String
    var id: Int { index ?? -1 }
}

/// Page edits, redaction, bookmarks, properties, notes and saving.
extension DocumentSession {
    static let defaultPageSize = CGSize(width: 612, height: 792)

    /// Whether anything, the notes included, differs from the saved file.
    var hasUnsavedChanges: Bool {
        isDirty || notesText != savedNotesText
    }

    /// Whether the document lets its pages be changed: an encrypted PDF may
    /// forbid it.
    var canEdit: Bool {
        phase == .ready && !busy && recognition == nil
    }

    // MARK: Pages

    func rotateCurrentPageClockwise() {
        let page = currentPage
        change(showing: page) { document in
            try await EditService.rotateClockwise(document: document, page: page)
        }
    }

    /// Inserts a blank page before or after the current one, the size of
    /// its neighbour.
    func insertBlankPage(afterCurrent: Bool) {
        let neighbour = currentPage
        let size = pages.indices.contains(neighbour) ? pages[neighbour].size : Self.defaultPageSize
        let target = pages.isEmpty ? 0 : (afterCurrent ? neighbour + 1 : neighbour)
        change(showing: target) { document in
            try await EditService.insertBlankPage(document: document, at: target, size: size)
        }
    }

    /// Deletes a page. The last page of a document stays.
    func deletePage(_ page: Int) {
        guard pages.count > 1, pages.indices.contains(page) else { return }
        let order = pages.indices.filter { $0 != page }
        change(showing: min(page, order.count - 1)) { document in
            try await EditService.selectPages(document: document, order: order)
        }
    }

    func movePage(_ page: Int, to destination: Int) {
        guard pages.indices.contains(page), pages.indices.contains(destination), page != destination else {
            return
        }
        var order = Array(pages.indices)
        order.insert(order.remove(at: page), at: destination)
        change(showing: destination) { document in
            try await EditService.selectPages(document: document, order: order)
        }
    }

    /// Runs a change that gives back the new pages, then updates what the
    /// window shows.
    private func change(
        showing page: Int, _ work: @escaping (EngineDocument) async throws -> [PageInfo]
    ) {
        guard let document, canEdit else { return }
        busy = true
        Task {
            defer { busy = false }
            do {
                let changed = try await work(document)
                contentChanged(pages: changed)
                go(toPage: page)
            } catch {
                notice = Self.message(forEditError: error)
            }
        }
    }

    /// Forgets everything read from the pages before an edit.
    private func contentChanged(pages changed: [PageInfo]? = nil) {
        if let changed { pages = changed }
        isDirty = true
        // Recognized text and matches name places on pages that have changed.
        recognizedWords = [:]
        wordCache = [:]
        selection = nil
        regionSelection = nil
        clearSearch()
        resetThumbnails()
        renderRevision += 1
        textRevision += 1
        currentPage = min(currentPage, max(pages.count - 1, 0))
    }

    static func message(forEditError error: Error) -> String {
        if let error = error as? EngineError {
            return message(for: error)
        }
        return error.localizedDescription
    }

    // MARK: Removing and replacing content

    /// The areas of the current selection: the chosen rectangle, or a
    /// rectangle for each line of the selected words.
    func selectedAreas() -> (page: Int, areas: [PageRect])? {
        if let region = regionSelection {
            return (region.page, [region.rect])
        }
        guard let selection, let words = wordCache[selection.page], selection.words.upperBound < words.count
        else { return nil }
        var lines: [PageRect] = []
        var previous: (block: Int, line: Int)?
        for word in words[selection.words] {
            if let last = lines.last, let previous, previous == (word.block, word.line) {
                lines[lines.count - 1] = PageRect(
                    left: min(last.left, word.bounds.left), bottom: min(last.bottom, word.bounds.bottom),
                    right: max(last.right, word.bounds.right), top: max(last.top, word.bounds.top))
            } else {
                lines.append(word.bounds)
            }
            previous = (word.block, word.line)
        }
        return (selection.page, lines)
    }

    /// Removes what the page shows under the selection, for good: the
    /// content leaves the file, it is not only covered.
    func removeSelectedContent() {
        guard let document, canEdit, let target = selectedAreas() else { return }
        busy = true
        Task {
            defer { busy = false }
            do {
                let result = try await EditService.redact(
                    document: document, page: target.page, areas: target.areas)
                redactionCount += 1
                contentChanged()
                notice = Self.redactionNotice(for: result, first: redactionCount == 1)
            } catch {
                notice = Self.message(forEditError: error)
            }
        }
    }

    /// What to tell the user after a redaction: content that was covered
    /// but is still in the file, and, once for each document, that
    /// bookmarks and properties keep text of their own.
    static func redactionNotice(for result: RedactionResult, first: Bool) -> String? {
        var lines: [String] = []
        if result.keptImages > 0 {
            lines.append(
                String(
                    localized: """
                        \(result.keptImages) images partly inside the selection could not be edited. They are \
                        covered on the page, but the whole image is still in the file.
                        """))
        }
        if result.stillUsed > 0 {
            lines.append(
                String(
                    localized: """
                        \(result.stillUsed) images or graphics removed from this page are also shown on another \
                        page, so they are still in the file.
                        """))
        }
        if result.keptForms > 0 {
            lines.append(
                String(
                    localized: """
                        \(result.keptForms) groups of content on this page are nested too deeply to edit. Anything \
                        they show under the selection is covered, but is still in the file.
                        """))
        }
        var parts: [String] = []
        if !lines.isEmpty {
            parts.append(
                String(
                    localized: """
                        The selection is covered, but not everything under it was removed from the PDF:
                        """))
            parts.append(lines.map { "• " + $0 }.joined(separator: "\n"))
            parts.append(
                String(
                    localized: """
                        Someone with the saved file could recover these. To remove an image completely, select all \
                        of it, on every page that shows it.
                        """))
        }
        if first {
            parts.append(
                String(
                    localized: """
                        Bookmarks and Properties are not changed by removing content. Check them for the same text.
                        """))
        }
        return parts.isEmpty ? nil : parts.joined(separator: "\n\n")
    }

    /// Finds the run of text the selection covers most and asks for its
    /// new text.
    func beginReplacingSelectedText() {
        guard let document, canEdit, let target = selectedAreas() else { return }
        Task {
            let spans = await EditService.spans(document: document, page: target.page)
            guard let span = Self.span(coveredBy: target.areas, in: spans) else {
                notice = String(localized: "Select the text to replace first.")
                return
            }
            replacement = ReplacementRequest(page: target.page, span: span)
        }
    }

    /// The run the areas cover most; the earlier one when two tie.
    static func span(coveredBy areas: [PageRect], in spans: [TextSpan]) -> TextSpan? {
        var best: TextSpan?
        var bestArea = 0.0
        for span in spans {
            let covered = areas.reduce(0.0) { total, area in
                let across = min(span.bounds.right, area.right) - max(span.bounds.left, area.left)
                let down = min(span.bounds.top, area.top) - max(span.bounds.bottom, area.bottom)
                return total + max(across, 0) * max(down, 0)
            }
            if covered > bestArea {
                best = span
                bestArea = covered
            }
        }
        return best
    }

    func replaceText(_ request: ReplacementRequest, with text: String) {
        guard let document, canEdit, text != request.span.text else { return }
        busy = true
        Task {
            defer { busy = false }
            do {
                try await EditService.replace(document: document, page: request.page, span: request.span, with: text)
                contentChanged()
            } catch {
                notice = Self.message(forEditError: error)
            }
        }
    }

    // MARK: Bookmarks

    /// The bookmarks the sidebar lists, each with its place in the outline:
    /// every entry but the ones Word keeps for itself.
    var listedBookmarks: [(index: Int, entry: OutlineEntry)] {
        outline.enumerated().filter { !$0.element.isWordHiddenBookmark }.map { ($0.offset, $0.element) }
    }

    /// How many outline entries are Word's own and are not listed.
    var hiddenBookmarkCount: Int {
        outline.count { $0.isWordHiddenBookmark }
    }

    func beginAddingBookmark() {
        bookmarkEdit = BookmarkEdit(index: nil, title: String(localized: "Page \(currentPage + 1)"))
    }

    /// Adds a bookmark for the current page after the last one, or renames
    /// one.
    func applyBookmarkEdit(_ edit: BookmarkEdit, title: String) {
        let name = title.trimmingCharacters(in: .whitespacesAndNewlines)
        guard !name.isEmpty else { return }
        var entries = outline
        if let index = edit.index, entries.indices.contains(index) {
            entries[index].title = name
        } else {
            entries.append(OutlineEntry(level: 1, title: name, page: currentPage, view: nil))
        }
        setOutline(entries)
    }

    /// Deletes a bookmark and the bookmarks nested under it.
    func deleteBookmark(at index: Int) {
        guard outline.indices.contains(index) else { return }
        var entries = outline
        var end = index + 1
        while end < entries.count, entries[end].level > entries[index].level {
            end += 1
        }
        entries.removeSubrange(index..<end)
        setOutline(entries)
    }

    private func setOutline(_ entries: [OutlineEntry]) {
        guard let document, canEdit else { return }
        busy = true
        Task {
            defer { busy = false }
            do {
                outline = try await EditService.setOutline(document: document, entries: entries)
                isDirty = true
            } catch {
                notice = Self.message(forEditError: error)
            }
        }
    }

    // MARK: Properties

    /// The keys of the properties the app edits.
    static let editableInformationKeys = ["Title", "Author", "Subject", "Keywords"]

    func information() async -> [String: String] {
        guard let document else { return [:] }
        return await EditService.information(document: document)
    }

    func setInformation(_ values: [String: String]) {
        guard let document, canEdit, !values.isEmpty else { return }
        busy = true
        Task {
            defer { busy = false }
            do {
                try await EditService.setInformation(document: document, values: values)
                isDirty = true
            } catch {
                notice = Self.message(forEditError: error)
            }
        }
    }

    // MARK: Saving

    /// Writes the document back to its file. On a failure the changes stay
    /// in the window, still unsaved, and the user is told why.
    @discardableResult
    func save() async -> Bool {
        await save(to: url)
    }

    /// Writes the document to another file and carries on with that file.
    @discardableResult
    func save(to destination: URL) async -> Bool {
        guard let document, phase == .ready, !busy else { return false }
        busy = true
        defer { busy = false }
        do {
            let notes = notesText
            let outcome = try await EditService.save(document: document, notes: notes, to: destination)
            url = destination
            isDirty = false
            savedNotesText = notes
            fingerprint = outcome.fingerprint
            if !recognizedWords.isEmpty {
                await TextService.save(recognizedWords, fingerprint: outcome.fingerprint)
            }
            if outcome.objectsLeftOut > 0 {
                notice = String(
                    localized: """
                        The PDF was saved, but \(outcome.objectsLeftOut) damaged parts of it could not be read and \
                        are not in the saved file.

                        Pages that showed correctly here are not affected. Keep a copy of the original if you may \
                        need what was damaged.
                        """)
            }
            return true
        } catch {
            notice = String(
                localized: """
                    The PDF could not be saved, and your changes are still open here.

                    \(Self.message(forEditError: error))
                    """)
            return false
        }
    }

    /// Saves a copy with the pages joined into one tall page, for reading
    /// without page breaks. The document in the window and its file stay
    /// as they are.
    @discardableResult
    func saveContinuousPage(to destination: URL, trimmingBlankSpace: Bool) async -> Bool {
        guard let document, phase == .ready, !busy else { return false }
        guard destination.standardizedFileURL != url.standardizedFileURL else {
            notice = String(localized: "Choose another file name. The original PDF is not replaced.")
            return false
        }
        busy = true
        defer { busy = false }
        do {
            let joined = try await EditService.saveContinuousPage(
                document: document, notes: notesText, password: password,
                trimmingBlankSpace: trimmingBlankSpace, to: destination)
            if joined.pages > 1 {
                notice = String(
                    localized: """
                        This document is too long for one page: many PDF readers stop at 200 inches. \
                        The copy has \(joined.pages) tall pages.
                        """)
            }
            return true
        } catch {
            notice = String(
                localized: """
                    The continuous page could not be saved.

                    \(Self.message(forEditError: error))
                    """)
            return false
        }
    }
}
