package com.plaintxtoffice.plainopenpdf.feature.reader

import com.plaintxtoffice.plainopenpdf.core.Bookmark
import com.plaintxtoffice.plainopenpdf.core.LinkTarget
import com.plaintxtoffice.plainopenpdf.core.OpenRequests
import com.plaintxtoffice.plainopenpdf.core.OpenResult
import com.plaintxtoffice.plainopenpdf.core.PageImage
import com.plaintxtoffice.plainopenpdf.core.PageLink
import com.plaintxtoffice.plainopenpdf.core.PageSize
import com.plaintxtoffice.plainopenpdf.core.PageWord
import com.plaintxtoffice.plainopenpdf.core.PasswordStore
import com.plaintxtoffice.plainopenpdf.core.PdfDocument
import com.plaintxtoffice.plainopenpdf.core.PdfEngine
import com.plaintxtoffice.plainopenpdf.core.SaveResult
import com.plaintxtoffice.plainopenpdf.core.SearchPlace
import com.plaintxtoffice.plainopenpdf.core.ViewRect
import java.nio.ByteBuffer
import kotlinx.coroutines.Dispatchers
import kotlinx.coroutines.ExperimentalCoroutinesApi
import kotlinx.coroutines.flow.MutableStateFlow
import kotlinx.coroutines.test.StandardTestDispatcher
import kotlinx.coroutines.test.advanceUntilIdle
import kotlinx.coroutines.test.resetMain
import kotlinx.coroutines.test.runTest
import kotlinx.coroutines.test.setMain
import org.junit.After
import org.junit.Assert.assertEquals
import org.junit.Assert.assertFalse
import org.junit.Assert.assertNotNull
import org.junit.Assert.assertNull
import org.junit.Assert.assertTrue
import org.junit.Before
import org.junit.Test

@OptIn(ExperimentalCoroutinesApi::class)
class ReaderViewModelTest {
    private val engine = FakeEngine()
    private val requests = OpenRequests()
    private val passwords = FakePasswordStore()

    @Before
    fun setUp() {
        Dispatchers.setMain(StandardTestDispatcher())
    }

    @After
    fun tearDown() {
        Dispatchers.resetMain()
    }

    private fun kotlinx.coroutines.test.TestScope.opened(): ReaderViewModel {
        val viewModel = ReaderViewModel(engine, requests, passwords)
        viewModel.open(REPORT)
        advanceUntilIdle()
        return viewModel
    }

    @Test
    fun startsEmpty() {
        assertEquals(ReaderUiState(), ReaderViewModel(engine, requests, passwords).state.value)
    }

    @Test
    fun opensAFileWithItsPagesAndBookmarks() = runTest {
        val viewModel = ReaderViewModel(engine, requests, passwords)

        viewModel.open(REPORT)
        assertEquals(ReaderPhase.Opening, viewModel.state.value.phase)
        advanceUntilIdle()

        val state = viewModel.state.value
        assertEquals(ReaderPhase.Ready, state.phase)
        assertEquals("report.pdf", state.name)
        assertEquals(3, state.pages.size)
        assertEquals(1, state.documentNumber)
        assertEquals(engine.document.outline, state.bookmarks)
    }

    @Test
    fun opensAFileAnotherAppSentOnce() = runTest {
        requests.add(REPORT)
        val viewModel = ReaderViewModel(engine, requests, passwords)
        advanceUntilIdle()

        assertEquals(ReaderPhase.Ready, viewModel.state.value.phase)
        assertEquals(1, viewModel.state.value.documentNumber)

        // A second reader, such as after the screen is rebuilt, does not open it again.
        val later = ReaderViewModel(engine, requests, passwords)
        advanceUntilIdle()
        assertEquals(ReaderPhase.Empty, later.state.value.phase)

        requests.add(SECOND)
        advanceUntilIdle()
        assertEquals(2, viewModel.state.value.documentNumber)
    }

    @Test
    fun reportsAFileThatCannotBeReadOrIsNotAPdf() = runTest {
        val viewModel = ReaderViewModel(engine, requests, passwords)

        viewModel.open("content://missing")
        advanceUntilIdle()
        assertEquals(ReaderPhase.CannotRead, viewModel.state.value.phase)

        engine.result = { OpenResult.Invalid }
        viewModel.open(REPORT)
        advanceUntilIdle()
        assertEquals(ReaderPhase.NotAPdf, viewModel.state.value.phase)
    }

    @Test
    fun asksForAPasswordUntilItIsRight() = runTest {
        engine.result = { password ->
            when (password) {
                null -> OpenResult.PasswordRequired
                "open" -> OpenResult.Opened(engine.document)
                else -> OpenResult.WrongPassword
            }
        }
        val viewModel = ReaderViewModel(engine, requests, passwords)

        viewModel.open(REPORT)
        advanceUntilIdle()
        assertEquals(PasswordPrompt.Needed, viewModel.state.value.password)

        viewModel.submitPassword("nope")
        advanceUntilIdle()
        assertEquals(PasswordPrompt.Wrong, viewModel.state.value.password)

        viewModel.submitPassword("open")
        advanceUntilIdle()
        assertEquals(PasswordPrompt.None, viewModel.state.value.password)
        assertEquals(ReaderPhase.Ready, viewModel.state.value.phase)
    }

    private fun protectedBy(password: String) {
        engine.result = { typed ->
            when (typed) {
                null -> OpenResult.PasswordRequired
                password -> OpenResult.Opened(engine.document)
                else -> OpenResult.WrongPassword
            }
        }
    }

    @Test
    fun savesNoPasswordUntilRememberingIsTurnedOn() = runTest {
        protectedBy("open")
        val viewModel = ReaderViewModel(engine, requests, passwords)
        viewModel.open(REPORT)
        advanceUntilIdle()
        assertFalse(viewModel.state.value.rememberPasswords)

        viewModel.submitPassword("open")
        advanceUntilIdle()

        assertEquals(ReaderPhase.Ready, viewModel.state.value.phase)
        assertEquals(emptyMap<String, String>(), passwords.saved)
    }

    @Test
    fun remembersAPasswordAndOpensWithItNextTime() = runTest {
        protectedBy("open")
        val viewModel = ReaderViewModel(engine, requests, passwords)
        viewModel.setRememberPasswords(true)
        viewModel.open(REPORT)
        advanceUntilIdle()
        assertTrue(viewModel.state.value.rememberPasswords)
        viewModel.submitPassword("open")
        advanceUntilIdle()
        assertEquals(mapOf(REPORT to "open"), passwords.saved)

        viewModel.closeTab(1)
        viewModel.open(REPORT)
        advanceUntilIdle()

        // Opened without asking.
        assertEquals(PasswordPrompt.None, viewModel.state.value.password)
        assertEquals(ReaderPhase.Ready, viewModel.state.value.phase)
    }

    @Test
    fun forgetsASavedPasswordThatNoLongerOpensTheFile() = runTest {
        protectedBy("new")
        passwords.remembering.value = true
        passwords.saved[REPORT] = "old"
        val viewModel = ReaderViewModel(engine, requests, passwords)

        viewModel.open(REPORT)
        advanceUntilIdle()

        // Asked as for a first time, not told the password was wrong.
        assertEquals(PasswordPrompt.Needed, viewModel.state.value.password)
        assertEquals(emptyMap<String, String>(), passwords.saved)
    }

    @Test
    fun doesNotUseSavedPasswordsWhileRememberingIsOff() = runTest {
        protectedBy("open")
        passwords.saved[REPORT] = "open"
        val viewModel = ReaderViewModel(engine, requests, passwords)

        viewModel.open(REPORT)
        advanceUntilIdle()

        assertEquals(PasswordPrompt.Needed, viewModel.state.value.password)
    }

    @Test
    fun forgetsEverySavedPasswordWhenAsked() = runTest {
        passwords.saved[REPORT] = "open"
        passwords.saved[SECOND] = "other"
        val viewModel = ReaderViewModel(engine, requests, passwords)

        viewModel.forgetSavedPasswords()
        advanceUntilIdle()

        assertEquals(emptyMap<String, String>(), passwords.saved)
        assertEquals(ReaderNotice.PasswordsForgotten, viewModel.state.value.notice)
    }

    @Test
    fun cancellingThePasswordGoesBackToEmpty() = runTest {
        engine.result = { OpenResult.PasswordRequired }
        val viewModel = ReaderViewModel(engine, requests, passwords)
        viewModel.open(REPORT)
        advanceUntilIdle()

        viewModel.cancelPassword()

        assertEquals(ReaderUiState(), viewModel.state.value)
    }

    @Test
    fun aFailedOpenKeepsTheDocumentAlreadyShown() = runTest {
        val viewModel = opened()

        viewModel.open("content://missing")
        advanceUntilIdle()

        assertEquals(ReaderPhase.Ready, viewModel.state.value.phase)
        assertEquals("report.pdf", viewModel.state.value.name)
        assertFalse(engine.document.closed)
    }

    @Test
    fun drawsAPageAtTheWidthAskedFor() = runTest {
        val viewModel = opened()

        assertNotNull(viewModel.renderPage(page = 1, widthPixels = 1224))
        assertEquals(listOf(1 to 2.0), engine.document.drawn)
        assertNull(viewModel.renderPage(page = 9, widthPixels = 1224))
        assertNull(viewModel.renderPage(page = 0, widthPixels = 0))
    }

    @Test
    fun togglesThePanelBesideThePages() = runTest {
        val viewModel = opened()

        viewModel.toggleSidebar(Sidebar.Pages)
        assertEquals(Sidebar.Pages, viewModel.state.value.sidebar)
        viewModel.toggleSidebar(Sidebar.Bookmarks)
        assertEquals(Sidebar.Bookmarks, viewModel.state.value.sidebar)
        viewModel.toggleSidebar(Sidebar.Bookmarks)
        assertEquals(Sidebar.None, viewModel.state.value.sidebar)
    }

    @Test
    fun keepsTheZoomWithinItsLimits() = runTest {
        val viewModel = opened()

        viewModel.zoomBy(2f)
        assertEquals(2f, viewModel.state.value.zoom)
        viewModel.zoomBy(100f)
        assertEquals(ReaderViewModel.MAXIMUM_ZOOM, viewModel.state.value.zoom)
        viewModel.setZoom(0f)
        assertEquals(ReaderViewModel.MINIMUM_ZOOM, viewModel.state.value.zoom)
    }

    @Test
    fun doubleTapZoomsInAndBackToTheFittingWidth() = runTest {
        val viewModel = opened()

        viewModel.doubleTap(1, 120f, 300f)
        assertEquals(ReaderViewModel.DOUBLE_TAP_ZOOM, viewModel.state.value.zoom)
        val first = viewModel.state.value.zoomFocus
        assertEquals(ZoomFocus(1, 120f, 300f, first?.token ?: -1), first)

        viewModel.doubleTap(1, 120f, 300f)
        assertEquals(1f, viewModel.state.value.zoom)
        assertTrue(viewModel.state.value.zoomFocus?.token != first?.token)

        // Pinched in or out, a double tap goes back to the fitting width.
        viewModel.setZoom(1.5f)
        viewModel.doubleTap(0, 0f, 0f)
        assertEquals(1f, viewModel.state.value.zoom)
        viewModel.setZoom(0.6f)
        viewModel.doubleTap(0, 0f, 0f)
        assertEquals(1f, viewModel.state.value.zoom)
        // Close enough to the fitting width still zooms in.
        viewModel.setZoom(1.02f)
        viewModel.doubleTap(0, 0f, 0f)
        assertEquals(ReaderViewModel.DOUBLE_TAP_ZOOM, viewModel.state.value.zoom)
    }

    @Test
    fun doubleTapOnAPageThatIsNotThereDoesNothing() = runTest {
        val viewModel = opened()

        viewModel.doubleTap(9, 0f, 0f)
        assertEquals(1f, viewModel.state.value.zoom)
        assertNull(viewModel.state.value.zoomFocus)
    }

    @Test
    fun goesToAPageOnlyWhenTheDocumentHasIt() = runTest {
        val viewModel = opened()

        viewModel.goTo(7)
        assertNull(viewModel.state.value.jump)

        viewModel.goTo(2, top = 40f)
        val first = viewModel.state.value.jump
        assertEquals(2 to 40f, first?.page to first?.top)

        // The same place asked for again is a new request.
        viewModel.goTo(2, top = 40f)
        assertTrue(viewModel.state.value.jump?.token != first?.token)
    }

    @Test
    fun followsABookmarkToItsPage() = runTest {
        val viewModel = opened()

        viewModel.follow(Bookmark(1, "Results", 1, 120f))
        assertEquals(1 to 120f, viewModel.state.value.jump?.let { it.page to it.top })

        viewModel.follow(Bookmark(1, "Nowhere", null, null))
        assertEquals(1, viewModel.state.value.jump?.page)
    }

    @Test
    fun followsLinksToPagesAndOpensOnlyWebAndEmailAddresses() = runTest {
        val viewModel = opened()
        val area = ViewRect(0f, 0f, 10f, 10f)

        viewModel.follow(PageLink(area, LinkTarget.Page(2, null)))
        assertEquals(2, viewModel.state.value.jump?.page)

        viewModel.follow(PageLink(area, LinkTarget.Address("https://plaintxtoffice.com/")))
        assertEquals("https://plaintxtoffice.com/", viewModel.state.value.addressToOpen)
        viewModel.addressOpened()
        assertNull(viewModel.state.value.addressToOpen)

        viewModel.follow(PageLink(area, LinkTarget.Address("tel:5551234")))
        assertNull(viewModel.state.value.addressToOpen)
        assertEquals(ReaderNotice.LinkNotOpened("tel:5551234"), viewModel.state.value.notice)
        viewModel.noticeShown()

        viewModel.follow(PageLink(area, LinkTarget.Other("run.exe")))
        assertEquals(ReaderNotice.LinkNotOpened("run.exe"), viewModel.state.value.notice)
    }

    @Test
    fun judgesWhichAddressesLeaveTheApp() {
        assertTrue(ReaderViewModel.opensOutside("https://example.com/a"))
        assertTrue(ReaderViewModel.opensOutside("HTTP://example.com"))
        assertTrue(ReaderViewModel.opensOutside("mailto:feedback@plaintxtoffice.com"))
        assertFalse(ReaderViewModel.opensOutside("file:///sdcard/secret.pdf"))
        assertFalse(ReaderViewModel.opensOutside("javascript:alert(1)"))
        assertFalse(ReaderViewModel.opensOutside("intent://scan/#Intent;end"))
        assertFalse(ReaderViewModel.opensOutside("www.example.com"))
    }

    @Test
    fun searchesEveryPageAndGoesToTheFirstMatch() = runTest {
        val viewModel = opened()
        viewModel.startSearch()

        viewModel.search("total")
        assertTrue(viewModel.state.value.search.running)
        advanceUntilIdle()

        val search = viewModel.state.value.search
        assertFalse(search.running)
        assertEquals(listOf(0, 2, 2), search.matches.map { it.page })
        assertEquals(0, search.current)
        assertEquals(0, viewModel.state.value.jump?.page)
    }

    @Test
    fun stepsThroughMatchesAndWrapsAround() = runTest {
        val viewModel = opened()
        viewModel.search("total")
        advanceUntilIdle()

        viewModel.nextMatch()
        assertEquals(1, viewModel.state.value.search.current)
        assertEquals(2, viewModel.state.value.jump?.page)
        viewModel.nextMatch()
        viewModel.nextMatch()
        assertEquals(0, viewModel.state.value.search.current)
        viewModel.previousMatch()
        assertEquals(2, viewModel.state.value.search.current)
    }

    @Test
    fun aNewQueryReplacesTheOldResults() = runTest {
        val viewModel = opened()
        viewModel.search("total")
        advanceUntilIdle()

        viewModel.search("absent")
        advanceUntilIdle()
        assertEquals(emptyList<SearchMatch>(), viewModel.state.value.search.matches)
        assertEquals(-1, viewModel.state.value.search.current)

        viewModel.search("")
        assertFalse(viewModel.state.value.search.running)
    }

    @Test
    fun endingTheSearchClearsIt() = runTest {
        val viewModel = opened()
        viewModel.startSearch()
        viewModel.search("total")
        advanceUntilIdle()

        viewModel.endSearch()

        assertEquals(SearchState(), viewModel.state.value.search)
    }

    @Test
    fun selectsTheWordPressedAndStretchesToAnother() = runTest {
        val viewModel = opened()

        viewModel.selectWord(page = 0, x = 80f, y = 105f)
        advanceUntilIdle()
        assertEquals("Total", viewModel.state.value.selection?.text)
        assertEquals(0, viewModel.state.value.selection?.page)

        viewModel.extendSelection(x = 80f, y = 125f)
        assertEquals("Total sales\nrose", viewModel.state.value.selection?.text)
        assertEquals(3, viewModel.state.value.selection?.areas?.size)

        // Back before the word it started on: the selection turns round.
        viewModel.extendSelection(x = 80f, y = 105f)
        assertEquals("Total", viewModel.state.value.selection?.text)

        viewModel.clearSelection()
        assertNull(viewModel.state.value.selection)
    }

    @Test
    fun pressingWhereNoWordIsSelectsNothing() = runTest {
        val viewModel = opened()
        viewModel.selectWord(page = 0, x = 80f, y = 105f)
        advanceUntilIdle()

        viewModel.selectWord(page = 0, x = 500f, y = 700f)
        advanceUntilIdle()

        assertNull(viewModel.state.value.selection)
    }

    @Test
    fun aSelectionDoesNotFollowToAnotherTab() = runTest {
        val viewModel = opened()
        viewModel.selectWord(page = 0, x = 80f, y = 105f)
        advanceUntilIdle()

        viewModel.open(SECOND)
        advanceUntilIdle()
        assertNull(viewModel.state.value.selection)

        viewModel.switchTab(1)
        assertNull(viewModel.state.value.selection)
    }

    @Test
    fun changingToSinglePageViewStaysOnThePageShown() = runTest {
        val viewModel = opened()
        viewModel.pageShown(2)

        viewModel.setSinglePage(true)

        assertTrue(viewModel.state.value.singlePage)
        assertEquals(2, viewModel.state.value.jump?.page)

        // The choice is the reader's: another document opens the same way.
        viewModel.open(SECOND)
        advanceUntilIdle()
        assertTrue(viewModel.state.value.singlePage)

        viewModel.setSinglePage(false)
        assertFalse(viewModel.state.value.singlePage)
    }

    @Test
    fun showsTheNotesInTheFileAndTracksEdits() = runTest {
        val viewModel = opened()
        assertEquals("from the file", viewModel.state.value.notes)
        assertFalse(viewModel.state.value.unsavedChanges)

        viewModel.editNotes("from the file, and more")
        assertTrue(viewModel.state.value.unsavedChanges)

        // Typing the saved text back leaves nothing to save.
        viewModel.editNotes("from the file")
        assertFalse(viewModel.state.value.unsavedChanges)
    }

    @Test
    fun offersTheNotesForExportOnlyWhenThereAreSome() = runTest {
        val viewModel = opened()
        assertTrue(viewModel.state.value.canExportNotes)
        assertEquals("report_notes.txt", viewModel.state.value.notesExportName)

        // Notes that are only blank space are nothing to export.
        viewModel.editNotes(" \n\t")
        assertFalse(viewModel.state.value.canExportNotes)

        // Notes typed but not saved yet can be exported as typed.
        viewModel.editNotes("typed, not saved")
        assertTrue(viewModel.state.value.canExportNotes)
        assertTrue(viewModel.state.value.unsavedChanges)

        // Without an open document there is nothing to export.
        assertFalse(ReaderUiState(notes = "left over").canExportNotes)
    }

    @Test
    fun namesTheExportedNotesAfterThePdf() {
        assertEquals("Annual Report_notes.txt", notesFileName("Annual Report.pdf"))
        assertEquals("SCAN_notes.txt", notesFileName("SCAN.PDF"))
        assertEquals("draft.v2_notes.txt", notesFileName("draft.v2"))
        assertEquals("notes.txt", notesFileName(".pdf"))
        assertEquals("notes.txt", notesFileName(""))
    }

    @Test
    fun tellsTheUserHowExportingTheNotesWent() = runTest {
        val viewModel = opened()

        viewModel.notesExportFinished(worked = true)
        assertEquals(ReaderNotice.NotesExported, viewModel.state.value.notice)

        viewModel.notesExportFinished(worked = false)
        assertEquals(ReaderNotice.NotesExportFailed, viewModel.state.value.notice)

        // Exporting changes neither the notes nor what is left to save.
        assertEquals("from the file", viewModel.state.value.notes)
        assertFalse(viewModel.state.value.unsavedChanges)
    }

    @Test
    fun savesNotesOverTheFileItWasOpenedFrom() = runTest {
        val viewModel = opened()
        viewModel.editNotes("new notes")

        viewModel.save()
        advanceUntilIdle()

        assertEquals("new notes", engine.document.fileNotes)
        assertEquals(listOf<String?>(null), engine.document.savedTo)
        assertFalse(viewModel.state.value.unsavedChanges)
        assertFalse(viewModel.state.value.saving)
        assertEquals(ReaderNotice.Saved("report.pdf"), viewModel.state.value.notice)
    }

    @Test
    fun aFailedSaveKeepsTheChangesOpen() = runTest {
        val viewModel = opened()
        viewModel.editNotes("new notes")
        engine.document.saveFails = true

        viewModel.save()
        advanceUntilIdle()

        assertEquals("new notes", viewModel.state.value.notes)
        assertTrue(viewModel.state.value.unsavedChanges)
        assertEquals(ReaderNotice.SaveFailed, viewModel.state.value.notice)
        assertEquals("from the file", engine.document.fileNotes)
    }

    @Test
    fun saveAsMakesTheNewFileTheOpenDocument() = runTest {
        val viewModel = opened()
        viewModel.editNotes("new notes")

        viewModel.saveAs("content://copy")
        advanceUntilIdle()

        assertEquals(listOf<String?>("content://copy"), engine.document.savedTo)
        assertEquals("copy.pdf", viewModel.state.value.name)
        assertEquals(listOf(ReaderTab(1, "copy.pdf")), viewModel.state.value.tabs)
        assertFalse(viewModel.state.value.unsavedChanges)
        // Opening the original again opens it afresh, not this tab.
        viewModel.open(REPORT)
        advanceUntilIdle()
        assertEquals(2, viewModel.state.value.tabs.size)
    }

    @Test
    fun aContinuousCopyIncludesUnsavedNotesAndOpensInATabOfItsOwn() = runTest {
        val viewModel = opened()
        viewModel.editNotes("new notes")

        viewModel.saveContinuousCopy(SECOND, trimBlankSpace = true)
        advanceUntilIdle()

        assertEquals(listOf(SECOND to true), engine.document.continuousCopies)
        assertEquals("new notes", engine.document.openNotes)
        assertEquals(listOf("report.pdf", "second.pdf"), viewModel.state.value.tabs.map { it.name })
        assertEquals("second.pdf", viewModel.state.value.name)
        assertFalse(viewModel.state.value.saving)
        // The original stays open with its changes still unsaved.
        viewModel.switchTab(1)
        assertTrue(viewModel.state.value.unsavedChanges)
        assertEquals("from the file", engine.document.fileNotes)
    }

    @Test
    fun aContinuousCopyThatCannotBeWrittenSaysSo() = runTest {
        val viewModel = opened()
        engine.document.saveFails = true

        viewModel.saveContinuousCopy(SECOND, trimBlankSpace = false)
        advanceUntilIdle()

        assertEquals(ReaderNotice.ContinuousCopyFailed, viewModel.state.value.notice)
        assertEquals(1, viewModel.state.value.tabs.size)
    }

    private fun kotlinx.coroutines.test.TestScope.replacing(): ReaderViewModel {
        val viewModel = opened()
        viewModel.selectWord(0, 110f, 105f)
        advanceUntilIdle()
        viewModel.beginReplacingSelection()
        advanceUntilIdle()
        return viewModel
    }

    @Test
    fun replacingShowsTheSelectedRunAndChangesThePage() = runTest {
        val viewModel = replacing()
        val replacement = viewModel.state.value.replacement
        assertEquals("Total sales", replacement?.original)
        assertEquals(0, replacement?.page)

        viewModel.replaceText("Total costs")
        advanceUntilIdle()

        val state = viewModel.state.value
        assertEquals(listOf("Total costs"), engine.document.replacements)
        assertNull(state.replacement)
        assertNull(state.selection)
        assertTrue(state.unsavedChanges)
        assertEquals(1, state.contentVersion)
        assertEquals(0, state.editedPage)
    }

    @Test
    fun unchangedReplacementTextChangesNothing() = runTest {
        val viewModel = replacing()

        viewModel.replaceText("Total sales")
        advanceUntilIdle()

        assertTrue(engine.document.replacements.isEmpty())
        assertFalse(viewModel.state.value.unsavedChanges)
        assertNull(viewModel.state.value.replacement)
        assertEquals(0, viewModel.state.value.contentVersion)
    }

    @Test
    fun cancellingAReplacementChangesNothing() = runTest {
        val viewModel = replacing()

        viewModel.cancelReplacement()
        advanceUntilIdle()

        assertNull(viewModel.state.value.replacement)
        assertTrue(engine.document.replacements.isEmpty())
    }

    @Test
    fun aSelectionOverNoEditableTextSaysSo() = runTest {
        val viewModel = opened()
        viewModel.selectWord(0, 80f, 125f)
        advanceUntilIdle()

        viewModel.beginReplacingSelection()
        advanceUntilIdle()

        assertNull(viewModel.state.value.replacement)
        assertEquals(ReaderNotice.NoEditableText, viewModel.state.value.notice)
    }

    @Test
    fun aReplacementThatFailsSaysSoAndChangesNothing() = runTest {
        val viewModel = replacing()
        engine.document.replaceFails = true

        viewModel.replaceText("Total costs")
        advanceUntilIdle()

        assertEquals(ReaderNotice.ReplaceFailed, viewModel.state.value.notice)
        assertFalse(viewModel.state.value.unsavedChanges)
        assertEquals(0, viewModel.state.value.contentVersion)
    }

    @Test
    fun anEditedPageIsUnsavedUntilSavedAndAcrossTabs() = runTest {
        val viewModel = replacing()
        viewModel.replaceText("Total costs")
        advanceUntilIdle()

        viewModel.open(SECOND)
        advanceUntilIdle()
        assertFalse(viewModel.state.value.unsavedChanges)
        viewModel.switchTab(1)
        // Notes typed and typed back keep the page edit unsaved.
        viewModel.editNotes("draft")
        viewModel.editNotes("from the file")
        assertTrue(viewModel.state.value.unsavedChanges)

        viewModel.save()
        advanceUntilIdle()
        assertFalse(viewModel.state.value.unsavedChanges)
    }

    @Test
    fun continuousCopiesAreNamedAsOnTheDesktop() {
        assertEquals("report - continuous.pdf", ReaderViewModel.continuousName("report.pdf"))
        assertEquals(
            "Annual Report - continuous.pdf",
            ReaderViewModel.continuousName("Annual Report.PDF"),
        )
        assertEquals("notes - continuous.pdf", ReaderViewModel.continuousName("notes"))
    }

    @Test
    fun tellsWhenDamagedPartsWereLeftOutOfTheSavedFile() = runTest {
        val viewModel = opened()
        viewModel.editNotes("new notes")
        engine.document.leftOut = 2

        viewModel.save()
        advanceUntilIdle()

        assertEquals(ReaderNotice.SavedWithPartsLeftOut(2), viewModel.state.value.notice)
    }

    @Test
    fun asksBeforeClosingADocumentWithUnsavedNotes() = runTest {
        val viewModel = opened()
        viewModel.editNotes("new notes")

        viewModel.closeTab(1)
        assertEquals(1, viewModel.state.value.confirmClose)
        assertFalse(engine.document.closed)

        viewModel.cancelClose()
        assertNull(viewModel.state.value.confirmClose)
        assertEquals(1, viewModel.state.value.tabs.size)

        viewModel.closeTab(1)
        viewModel.discardAndClose()
        assertTrue(engine.document.closed)
        assertEquals("from the file", engine.document.fileNotes)
    }

    @Test
    fun savingFromTheCloseQuestionSavesAndCloses() = runTest {
        val viewModel = opened()
        viewModel.editNotes("new notes")
        viewModel.closeTab(1)

        viewModel.saveAndClose()
        advanceUntilIdle()

        assertEquals("new notes", engine.document.fileNotes)
        assertTrue(engine.document.closed)
        assertEquals(ReaderPhase.Empty, viewModel.state.value.phase)
    }

    @Test
    fun aFailedSaveFromTheCloseQuestionKeepsTheDocumentOpen() = runTest {
        val viewModel = opened()
        viewModel.editNotes("new notes")
        viewModel.closeTab(1)
        engine.document.saveFails = true

        viewModel.saveAndClose()
        advanceUntilIdle()

        assertFalse(engine.document.closed)
        assertEquals("new notes", viewModel.state.value.notes)
    }

    @Test
    fun unsavedNotesStayWithTheirTab() = runTest {
        val viewModel = opened()
        viewModel.editNotes("new notes")
        viewModel.open(SECOND)
        advanceUntilIdle()
        assertFalse(viewModel.state.value.unsavedChanges)

        // Closing the tab that is not shown still asks, and shows it.
        viewModel.closeTab(1)
        assertEquals(1, viewModel.state.value.confirmClose)
        assertEquals(1, viewModel.state.value.documentNumber)
        assertEquals("new notes", viewModel.state.value.notes)
        assertTrue(viewModel.state.value.unsavedChanges)
    }

    @Test
    fun printsACopyThatIncludesUnsavedNotes() = runTest {
        val viewModel = opened()
        viewModel.editNotes("new notes")

        viewModel.print()
        advanceUntilIdle()

        assertEquals(PrintJob("/cache/print.pdf", "report.pdf"), viewModel.state.value.printJob)
        assertEquals("new notes", engine.document.openNotes)
        viewModel.printStarted()
        assertNull(viewModel.state.value.printJob)

        engine.document.saveFails = true
        viewModel.print()
        advanceUntilIdle()
        assertEquals(ReaderNotice.PrintFailed, viewModel.state.value.notice)
    }

    @Test
    fun readsTheTextOfThePageShown() = runTest {
        val viewModel = opened()
        viewModel.pageShown(1)

        viewModel.recognizePage()
        advanceUntilIdle()

        assertEquals(listOf(1), engine.document.recognized)
        assertNull(viewModel.state.value.recognition)
        assertEquals(ReaderNotice.TextRecognized(1, 40), viewModel.state.value.notice)
    }

    @Test
    fun readsOnlyThePagesOfTheDocumentThatHaveNoText() = runTest {
        engine.document.scanned += listOf(0, 2)
        val viewModel = opened()

        viewModel.recognizeDocument()
        advanceUntilIdle()

        assertEquals(listOf(0, 2), engine.document.recognized)
        assertEquals(ReaderNotice.TextRecognized(2, 80), viewModel.state.value.notice)

        // A second run finds nothing left to read.
        viewModel.noticeShown()
        viewModel.recognizeDocument()
        advanceUntilIdle()
        assertEquals(ReaderNotice.NothingToRecognize, viewModel.state.value.notice)
    }

    @Test
    fun aSearchThatIsShowingFindsTheTextJustRead() = runTest {
        val viewModel = opened()
        viewModel.search("total")
        advanceUntilIdle()
        val before = viewModel.state.value.search.matches.size

        viewModel.recognizePage()
        advanceUntilIdle()

        // The search ran again, over what the document now holds.
        assertEquals("total", viewModel.state.value.search.query)
        assertEquals(before, viewModel.state.value.search.matches.size)
        assertFalse(viewModel.state.value.search.running)
    }

    @Test
    fun stoppingKeepsWhatWasReadAndClearsTheProgress() = runTest {
        engine.document.scanned += listOf(0, 1, 2)
        val viewModel = opened()
        viewModel.recognizeDocument()

        viewModel.stopRecognition()
        advanceUntilIdle()

        assertNull(viewModel.state.value.recognition)
        assertTrue(engine.document.recognized.size < 3)
    }

    @Test
    fun opensEachDocumentInItsOwnTab() = runTest {
        val viewModel = opened()
        viewModel.toggleSidebar(Sidebar.Pages)
        viewModel.zoomBy(2f)

        viewModel.open(SECOND)
        advanceUntilIdle()

        val state = viewModel.state.value
        assertEquals(listOf(ReaderTab(1, "report.pdf"), ReaderTab(2, "second.pdf")), state.tabs)
        assertEquals(2, state.documentNumber)
        assertEquals("second.pdf", state.name)
        assertEquals(1f, state.zoom)
        // The panel the user chose stays; the first document stays open.
        assertEquals(Sidebar.Pages, state.sidebar)
        assertFalse(engine.document.closed)
    }

    @Test
    fun switchingTabsBringsBackEachDocumentsView() = runTest {
        val viewModel = opened()
        viewModel.zoomBy(2f)
        viewModel.search("total")
        advanceUntilIdle()
        viewModel.open(SECOND)
        advanceUntilIdle()

        viewModel.switchTab(1)

        val state = viewModel.state.value
        assertEquals(1, state.documentNumber)
        assertEquals("report.pdf", state.name)
        assertEquals(2f, state.zoom)
        assertEquals(3, state.search.matches.size)
        assertEquals(engine.document.outline, state.bookmarks)
        // What is drawn now comes from the document shown.
        viewModel.renderPage(page = 0, widthPixels = 612)
        assertEquals(listOf(0 to 1.0), engine.document.drawn)
    }

    @Test
    fun openingAFileThatIsAlreadyOpenShowsItsTab() = runTest {
        val viewModel = opened()
        viewModel.open(SECOND)
        advanceUntilIdle()

        viewModel.open(REPORT)
        advanceUntilIdle()

        assertEquals(2, viewModel.state.value.tabs.size)
        assertEquals(1, viewModel.state.value.documentNumber)
    }

    @Test
    fun closingTabsShowsTheNeighborAndThenNothing() = runTest {
        val viewModel = opened()
        viewModel.open(SECOND)
        advanceUntilIdle()

        viewModel.closeTab(1)
        assertTrue(engine.document.closed)
        assertEquals(listOf(ReaderTab(2, "second.pdf")), viewModel.state.value.tabs)
        assertEquals(2, viewModel.state.value.documentNumber)

        viewModel.closeTab(2)
        assertTrue(engine.second.closed)
        assertEquals(ReaderPhase.Empty, viewModel.state.value.phase)
        assertEquals(emptyList<ReaderTab>(), viewModel.state.value.tabs)
        assertNull(viewModel.renderPage(page = 0, widthPixels = 612))
    }

    @Test
    fun closingTheShownTabShowsTheOneAfterIt() = runTest {
        val viewModel = opened()
        viewModel.open(SECOND)
        advanceUntilIdle()
        viewModel.switchTab(1)

        viewModel.closeTab(1)

        assertEquals(2, viewModel.state.value.documentNumber)
        assertEquals("second.pdf", viewModel.state.value.name)
    }

    private companion object {
        const val REPORT = "content://report"
        const val SECOND = "content://second"
    }
}

private class FakeDocument(override val name: String = "report.pdf") : PdfDocument {
    val drawn = mutableListOf<Pair<Int, Double>>()
    var closed = false
    val outline = listOf(Bookmark(1, "Summary", 0, null), Bookmark(2, "Results", 1, 120f))

    override val pageSizes = List(3) { PageSize(612.0, 792.0) }

    override suspend fun render(page: Int, scale: Double): PageImage? {
        drawn += page to scale
        return PageImage(1, 1, ByteBuffer.allocate(4))
    }

    override suspend fun recognize(page: Int): String? = "text of page $page"

    override suspend fun bookmarks(): List<Bookmark> = outline

    override suspend fun links(page: Int): List<PageLink> = emptyList()

    /** The first page says "Total sales" on one line and "rose" on the next. */
    override suspend fun words(page: Int): List<PageWord> = if (page == 0) {
        listOf(
            PageWord(ViewRect(72f, 100f, 100f, 112f), 0, 0, "Total"),
            PageWord(ViewRect(104f, 100f, 130f, 112f), 0, 0, "sales"),
            PageWord(ViewRect(72f, 120f, 96f, 132f), 0, 1, "rose"),
        )
    } else {
        emptyList()
    }

    /** "total" is once on the first page and twice on the last. */
    override suspend fun search(page: Int, needle: String): List<SearchPlace> {
        val place = SearchPlace(listOf(ViewRect(72f, 100f, 120f, 112f)))
        return when {
            needle != "total" -> emptyList()
            page == 0 -> listOf(place)
            page == 2 -> listOf(place, place)
            else -> emptyList()
        }
    }

    /** The pages that are pictures without text, and the pages read so far. */
    val scanned = mutableSetOf<Int>()
    val recognized = mutableListOf<Int>()

    override suspend fun recognizeWords(page: Int): Int? {
        recognized += page
        return 40
    }

    override suspend fun needsRecognition(page: Int): Boolean =
        page in scanned && page !in recognized

    /** The notes in the file, the notes put in the open document, and where it was saved. */
    var fileNotes = "from the file"
    var openNotes = fileNotes
    val savedTo = mutableListOf<String?>()
    var saveFails = false
    var leftOut = 0

    override suspend fun notes(): String = fileNotes

    override suspend fun setNotes(text: String): Boolean {
        openNotes = text
        return true
    }

    override suspend fun save(address: String?): SaveResult {
        if (saveFails) return SaveResult.Failed
        savedTo += address
        fileNotes = openNotes
        return SaveResult.Saved(leftOut, if (address == null) name else "copy.pdf")
    }

    /** The texts that replaced runs of text, in order. */
    val replacements = mutableListOf<String>()
    var replaceFails = false

    /** The first line of page 0 is a run of text; anything else is not. */
    override suspend fun selectedRunText(page: Int, areas: List<ViewRect>): String? {
        val onFirstLine = areas.any { it.top < 116f && it.bottom > 100f }
        return if (page == 0 && onFirstLine) "Total sales" else null
    }

    override suspend fun replaceText(page: Int, areas: List<ViewRect>, text: String): Boolean {
        if (replaceFails) return false
        replacements += text
        return true
    }

    /** Where continuous-page copies were saved, and whether each trimmed blank space. */
    val continuousCopies = mutableListOf<Pair<String, Boolean>>()

    override suspend fun saveContinuousCopy(address: String, trimBlankSpace: Boolean): SaveResult {
        if (saveFails) return SaveResult.Failed
        continuousCopies += address to trimBlankSpace
        return SaveResult.Saved(0, "second.pdf")
    }

    override suspend fun printCopy(): String? = if (saveFails) null else "/cache/print.pdf"

    override fun close() {
        closed = true
    }
}

private class FakeEngine : PdfEngine {
    val document = FakeDocument()
    val second = FakeDocument("second.pdf")
    var result: (String?) -> OpenResult = { OpenResult.Opened(document) }

    override suspend fun open(address: String, password: String?): OpenResult = when (address) {
        "content://report" -> result(password)
        "content://second" -> OpenResult.Opened(second)
        else -> OpenResult.CannotRead
    }
}

private class FakePasswordStore : PasswordStore {
    override val remembering = MutableStateFlow(false)
    val saved = mutableMapOf<String, String>()

    override suspend fun setRemembering(on: Boolean) {
        remembering.value = on
    }

    override suspend fun password(address: String): String? = saved[address]

    override suspend fun save(address: String, password: String) {
        saved[address] = password
    }

    override suspend fun forget(address: String) {
        saved.remove(address)
    }

    override suspend fun forgetAll() = saved.clear()
}
