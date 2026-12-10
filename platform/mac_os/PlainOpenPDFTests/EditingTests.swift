import CoreGraphics
import Foundation
import Testing

@testable import PlainOpenPDF

@MainActor
struct EditingTests {
    /// A session on a three-page file whose pages read "one", "two", "three".
    private func session() async throws -> (DocumentSession, URL) {
        let url = FileManager.default.temporaryDirectory.appendingPathComponent("edit-\(UUID().uuidString).pdf")
        let document = try SamplePDF.make(pages: 3, text: "one")
        try document.insertText("two", page: 1, originX: 72, originY: 700, size: 14)
        try document.insertText("three", page: 2, originX: 72, originY: 700, size: 14)
        try document.save().write(to: url)
        let session = DocumentSession(url: url)
        await session.open()
        return (session, url)
    }

    private func settle(_ session: DocumentSession) async throws {
        for _ in 0..<400 where session.busy {
            try await Task.sleep(for: .milliseconds(10))
        }
        #expect(!session.busy)
    }

    private func texts(of session: DocumentSession) throws -> [String] {
        let document = try #require(session.document)
        return try session.pages.indices.map {
            try document.text(page: $0).trimmingCharacters(in: .whitespacesAndNewlines)
        }
    }

    @Test func movesDeletesInsertsAndRotatesPages() async throws {
        let (session, url) = try await session()
        defer { try? FileManager.default.removeItem(at: url) }
        session.movePage(2, to: 0)
        try await settle(session)
        #expect(try texts(of: session) == ["three", "one", "two"])
        #expect(session.currentPage == 0)

        session.deletePage(1)
        try await settle(session)
        #expect(try texts(of: session) == ["three", "two"])

        session.go(toPage: 1)
        session.insertBlankPage(afterCurrent: true)
        try await settle(session)
        #expect(try texts(of: session) == ["three", "two", ""])
        #expect(session.pages[2].size == session.pages[1].size)

        session.go(toPage: 0)
        session.rotateCurrentPageClockwise()
        try await settle(session)
        #expect(session.pages[0].rotation == 90)
        #expect(session.pages[0].width == 792)
        #expect(session.isDirty)
    }

    @Test func keepsTheLastPage() async throws {
        let url = try SamplePDF.file(pages: 1)
        defer { try? FileManager.default.removeItem(at: url) }
        let session = DocumentSession(url: url)
        await session.open()
        session.deletePage(0)
        try await settle(session)
        #expect(session.pages.count == 1)
        #expect(!session.isDirty)
    }

    @Test func removesContentUnderARegionForGood() async throws {
        let (session, url) = try await session()
        defer { try? FileManager.default.removeItem(at: url) }
        session.regionSelection = RegionSelection(
            page: 0, rect: PageRect(left: 50, bottom: 680, right: 400, top: 730))
        session.removeSelectedContent()
        try await settle(session)
        #expect(try texts(of: session) == ["", "two", "three"])
        #expect(session.regionSelection == nil)
        // The first removal says that bookmarks and properties are untouched.
        #expect(session.notice?.contains("Bookmarks") == true)

        #expect(await session.save())
        let saved = try EngineDocument.open(data: Data(contentsOf: url))
        #expect(try saved.text(page: 0).contains("one") == false)
    }

    @Test func replacesARunOfText() async throws {
        let (session, url) = try await session()
        defer { try? FileManager.default.removeItem(at: url) }
        let document = try #require(session.document)
        let span = try #require(try document.spans(page: 1).first)
        #expect(span.text == "two")
        session.replaceText(ReplacementRequest(page: 1, span: span), with: "second")
        try await settle(session)
        #expect(try texts(of: session) == ["one", "second", "three"])
    }

    @Test func choosesTheRunASelectionCoversMost() {
        func span(_ text: String, left: Double, right: Double) -> TextSpan {
            TextSpan(
                text: text, bounds: PageRect(left: left, bottom: 0, right: right, top: 10), originX: left,
                originY: 2, font: "ABCDEF+Arial-Bold", size: 10, color: [0, 0, 0])
        }
        let spans = [span("first", left: 0, right: 50), span("second", left: 50, right: 100)]
        let area = PageRect(left: 40, bottom: 0, right: 100, top: 10)
        #expect(DocumentSession.span(coveredBy: [area], in: spans)?.text == "second")
        let elsewhere = PageRect(left: 200, bottom: 0, right: 210, top: 10)
        #expect(DocumentSession.span(coveredBy: [elsewhere], in: spans) == nil)
        #expect(EditService.standardFont(for: "ABCDEF+Arial-Bold") == "Helvetica")
        #expect(EditService.standardFont(for: "TimesNewRomanPSMT") == "Times-Roman")
        #expect(EditService.standardFont(for: "Courier-Bold") == "Courier")
        #expect(EditService.standardFont(for: "Garamond") == "Helvetica")
    }

    @Test func savesNotesBookmarksAndPropertiesInsideThePDF() async throws {
        let (session, url) = try await session()
        defer { try? FileManager.default.removeItem(at: url) }
        #expect(!session.hasUnsavedChanges)
        session.notesText = "Check page two."
        #expect(session.hasUnsavedChanges)
        session.go(toPage: 1)
        session.applyBookmarkEdit(BookmarkEdit(index: nil, title: ""), title: "  Second  ")
        try await settle(session)
        session.setInformation(["Title": "Sample", "Author": ""])
        try await settle(session)
        #expect(await session.save())
        #expect(!session.hasUnsavedChanges)

        let reopened = DocumentSession(url: url)
        await reopened.open()
        #expect(reopened.notesText == "Check page two.")
        #expect(reopened.outline.map(\.title) == ["Second"])
        #expect(reopened.outline.first?.page == 1)
        #expect(await reopened.information()["Title"] == "Sample")

        reopened.deleteBookmark(at: 0)
        try await settle(reopened)
        reopened.notesText = ""
        #expect(await reopened.save())
        let final = try EngineDocument.open(data: Data(contentsOf: url))
        #expect(try final.outline().isEmpty)
        #expect(try final.attachments().isEmpty)
    }

    /// The menus read this value, so typing notes must change it: reading
    /// the session alone left File > Save unavailable.
    @Test func typingNotesTellsTheMenusThereIsSomethingToSave() async throws {
        let (session, url) = try await session()
        defer { try? FileManager.default.removeItem(at: url) }
        let opened = DocumentMenuState(session)
        #expect(opened.ready)
        #expect(!opened.hasUnsavedChanges)

        session.notesText = "Check page two."
        let edited = DocumentMenuState(session)
        #expect(edited.hasUnsavedChanges)
        #expect(edited != opened)

        #expect(await session.save())
        #expect(DocumentMenuState(session) == opened)
        #expect(!DocumentMenuState(nil).ready)
    }

    /// The window reads whether the notes differ from the saved ones. A save
    /// that changed only the saved notes must tell it, or the window keeps
    /// asking about unsaved changes when it closes.
    @Test func savingNotesTellsTheWindowNothingIsUnsaved() async throws {
        let (session, url) = try await session()
        defer { try? FileManager.default.removeItem(at: url) }
        session.notesText = "Check page two."
        #expect(session.hasUnsavedChanges)

        let told = Told()
        withObservationTracking {
            _ = session.savedNotesText
        } onChange: {
            told.value = true
        }
        #expect(await session.save())
        #expect(told.value)
        #expect(!session.hasUnsavedChanges)
    }

    private final class Told: @unchecked Sendable {
        var value = false
    }

    @Test func savesACopyWithThePagesJoinedIntoOne() async throws {
        let (session, url) = try await session()
        defer { try? FileManager.default.removeItem(at: url) }
        let copy = url.deletingLastPathComponent().appendingPathComponent(SavePanel.continuousPageName(for: url))
        defer { try? FileManager.default.removeItem(at: copy) }
        #expect(copy.lastPathComponent.hasSuffix(" - continuous.pdf"))

        #expect(await session.saveContinuousPage(to: copy, trimmingBlankSpace: false))
        // The open document keeps its three pages and has nothing to save.
        #expect(session.pages.count == 3)
        #expect(!session.isDirty)

        let joined = try EngineDocument.open(data: Data(contentsOf: copy))
        #expect(try joined.pages().count == 1)
        let text = try joined.text(page: 0)
        for word in ["one", "two", "three"] {
            #expect(text.contains(word), "\(word)")
        }

        // Over the original it is refused, and the original keeps its pages.
        #expect(!(await session.saveContinuousPage(to: url, trimmingBlankSpace: true)))
        #expect(session.notice != nil)
        #expect(try EngineDocument.open(data: Data(contentsOf: url)).pages().count == 3)
    }

    @Test func trimmingMakesTheJoinedPageShorter() throws {
        let full = try SamplePDF.make(pages: 3, text: "one")
        let trimmed = try SamplePDF.make(pages: 3, text: "one")
        let whole = try full.joinPages(trimmingBlankSpace: false)
        let cut = try trimmed.joinPages(trimmingBlankSpace: true)
        #expect(whole == JoinedPages(pages: 1, joined: 3, blankLeftOut: 0))
        #expect(cut.pages == 1)
        #expect(cut.joined + cut.blankLeftOut == 3)
        #expect(try trimmed.pages()[0].height < full.pages()[0].height)
    }

    @Test func aFailedSaveKeepsTheChanges() async throws {
        let (session, url) = try await session()
        defer { try? FileManager.default.removeItem(at: url) }
        session.rotateCurrentPageClockwise()
        try await settle(session)
        let nowhere = URL(fileURLWithPath: "/nonexistent-folder/out.pdf")
        #expect(await session.save(to: nowhere) == false)
        #expect(session.isDirty)
        #expect(session.url == url)
        #expect(session.notice?.contains("could not be saved") == true)
        #expect(session.pages[0].rotation == 90)
    }

    @Test func savesToAnotherFileAndCarriesOnThere() async throws {
        let (session, url) = try await session()
        let copy = FileManager.default.temporaryDirectory.appendingPathComponent("copy-\(UUID().uuidString).pdf")
        defer {
            try? FileManager.default.removeItem(at: url)
            try? FileManager.default.removeItem(at: copy)
        }
        session.deletePage(0)
        try await settle(session)
        #expect(await session.save(to: copy))
        #expect(session.url == copy)
        #expect(!session.isDirty)
        #expect(try EngineDocument.open(data: Data(contentsOf: copy)).summary().pageCount == 2)
        #expect(try EngineDocument.open(data: Data(contentsOf: url)).summary().pageCount == 3)
    }

    @Test func warnsAboutContentARedactionLeftInTheFile() {
        let clean = RedactionResult(
            glyphs: 3, images: 0, graphics: 0, keptImages: 0, stillUsed: 0, annotations: 0, keptForms: 0)
        #expect(DocumentSession.redactionNotice(for: clean, first: false) == nil)
        let left = RedactionResult(
            glyphs: 0, images: 0, graphics: 0, keptImages: 2, stillUsed: 1, annotations: 0, keptForms: 0)
        let notice = DocumentSession.redactionNotice(for: left, first: false)
        #expect(notice?.contains("still in the file") == true)
        #expect(notice?.contains("recover") == true)
    }
}

@MainActor
struct BookmarkListTests {
    @Test func leavesOutTheMarksWordKeepsForItself() {
        func entry(_ title: String) -> OutlineEntry {
            OutlineEntry(level: 1, title: title, page: 0, view: nil)
        }
        for hidden in ["_GoBack", " _GoBack ", "_Toc123456", "_Ref98", "_Hlk5", "_Hlt77"] {
            #expect(entry(hidden).isWordHiddenBookmark, "\(hidden)")
        }
        for shown in ["Chapter 1", "_Toc", "_Tocsin", "_Notes", "GoBack", "_goback", "1 _GoBack"] {
            #expect(!entry(shown).isWordHiddenBookmark, "\(shown)")
        }
    }

    @Test func listsBookmarksWithTheirPlaceInTheOutline() async throws {
        let url = try SamplePDF.file(pages: 2)
        defer { try? FileManager.default.removeItem(at: url) }
        let document = try EngineDocument.open(data: Data(contentsOf: url))
        try document.setOutline([
            OutlineEntry(level: 1, title: "_GoBack", page: 1, view: nil),
            OutlineEntry(level: 1, title: "Start", page: 0, view: nil),
            OutlineEntry(level: 1, title: "_GoBack", page: 0, view: nil),
        ])
        try document.save().write(to: url)

        let session = DocumentSession(url: url)
        await session.open()
        #expect(session.outline.count == 3)
        #expect(session.hiddenBookmarkCount == 2)
        #expect(session.listedBookmarks.map(\.index) == [1])
        #expect(session.listedBookmarks.map(\.entry.title) == ["Start"])
    }
}
