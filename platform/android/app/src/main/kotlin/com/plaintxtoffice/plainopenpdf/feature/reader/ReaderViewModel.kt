package com.plaintxtoffice.plainopenpdf.feature.reader

import androidx.lifecycle.ViewModel
import androidx.lifecycle.viewModelScope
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
import com.plaintxtoffice.plainopenpdf.core.ViewRect
import dagger.hilt.android.lifecycle.HiltViewModel
import javax.inject.Inject
import kotlin.math.abs
import kotlinx.coroutines.Job
import kotlinx.coroutines.delay
import kotlinx.coroutines.flow.MutableStateFlow
import kotlinx.coroutines.flow.StateFlow
import kotlinx.coroutines.flow.asStateFlow
import kotlinx.coroutines.flow.first
import kotlinx.coroutines.flow.update
import kotlinx.coroutines.launch

/** Where the reader is in opening a document. */
enum class ReaderPhase {
    /** No document is open. */
    Empty,

    /** A file is being read and opened. */
    Opening,

    /** A document is open. */
    Ready,

    /** The chosen file could not be read. */
    CannotRead,

    /** The chosen file is not a PDF the engine can open. */
    NotAPdf,
}

/** The password prompt for a protected document. */
enum class PasswordPrompt {
    /** No prompt. */
    None,

    /** Ask for the password. */
    Needed,

    /** Ask again: the last password was wrong. */
    Wrong,
}

/** The panel beside the pages. */
enum class Sidebar {
    /** No panel. */
    None,

    /** Small images of the pages. */
    Pages,

    /** The document's outline. */
    Bookmarks,

    /** The notes kept inside the document. */
    Notes,
}

/** One place the search found its text: on [page], covering [areas]. */
data class SearchMatch(val page: Int, val areas: List<ViewRect>)

/** The search for text in the document. */
data class SearchState(
    /** Whether the search bar is shown. */
    val active: Boolean = false,
    val query: String = "",
    /** Whether pages are still being searched. */
    val running: Boolean = false,
    val matches: List<SearchMatch> = emptyList(),
    /** The match the reader is at, or -1 before any is chosen. */
    val current: Int = -1,
)

/** A request to scroll to [page], [top] points down it. A new [token] is a new request. */
data class PageJump(val page: Int, val top: Float, val token: Int)

/**
 * A request to bring the place [across] and [down] points into [page] to the middle of the screen,
 * after a double tap changed the zoom. A new [token] is a new request.
 */
data class ZoomFocus(val page: Int, val across: Float, val down: Float, val token: Int)

/** Something to tell the user once. */
sealed interface ReaderNotice {
    /** A link the app does not open; [name] is its address or file. */
    data class LinkNotOpened(val name: String) : ReaderNotice

    /** Every saved password was deleted. */
    data object PasswordsForgotten : ReaderNotice

    /** The document was saved as [name]. */
    data class Saved(val name: String) : ReaderNotice

    /** The document was saved, without [count] damaged parts that could not be read. */
    data class SavedWithPartsLeftOut(val count: Int) : ReaderNotice

    /** The document could not be saved; the changes are still open. */
    data object SaveFailed : ReaderNotice

    /** The document could not be prepared for printing. */
    data object PrintFailed : ReaderNotice

    /** The continuous-page copy could not be written; the open document is unchanged. */
    data object ContinuousCopyFailed : ReaderNotice

    /** The selection covers no text the page itself shows, so it cannot be replaced. */
    data object NoEditableText : ReaderNotice

    /** The text could not be replaced; the page is unchanged. */
    data object ReplaceFailed : ReaderNotice

    /** The notes were written to the text file the user chose. */
    data object NotesExported : ReaderNotice

    /** The notes could not be written to the text file the user chose. */
    data object NotesExportFailed : ReaderNotice

    /** Text was read from [pages] page images, [words] words in all. */
    data class TextRecognized(val pages: Int, val words: Int) : ReaderNotice

    /** No page needed reading: every page has text already. */
    data object NothingToRecognize : ReaderNotice
}

/** Reading text from page images: [done] of [total] pages are read. */
data class RecognitionProgress(val done: Int, val total: Int)

/** A copy of a document to hand to the system's print service: the file at [path]. */
data class PrintJob(val path: String, val name: String)

/** An open document's tab: [id] names it for as long as it is open. */
data class ReaderTab(val id: Int, val name: String)

/** Everything the reader screen shows. */
data class ReaderUiState(
    val phase: ReaderPhase = ReaderPhase.Empty,
    val password: PasswordPrompt = PasswordPrompt.None,
    /** The open documents, in the order of their tabs. */
    val tabs: List<ReaderTab> = emptyList(),
    /**
     * The id of the tab that is shown, or 0 when none is. Every document opened gets a new
     * one, so the screen can tell what it drew for another document.
     */
    val documentNumber: Int = 0,
    val name: String = "",
    val pages: List<PageSize> = emptyList(),
    /** The width of a page as a multiple of the width that fits the screen. */
    val zoom: Float = 1f,
    val sidebar: Sidebar = Sidebar.None,
    val bookmarks: List<Bookmark> = emptyList(),
    val search: SearchState = SearchState(),
    /** The words the user selected, if any. */
    val selection: TextSelection? = null,
    /** The run of text the user is replacing, while its field is shown. */
    val replacement: TextReplacement? = null,
    /** Goes up each time a page's content changes, so the screen draws it again. */
    val contentVersion: Int = 0,
    /** The page whose content changed last. */
    val editedPage: Int = 0,
    val jump: PageJump? = null,
    /** The place a double tap zoomed in or out at, to keep in view. */
    val zoomFocus: ZoomFocus? = null,
    /** A web or email address to hand to the system, once. */
    val addressToOpen: String? = null,
    val notice: ReaderNotice? = null,
    /** Whether the user turned on remembering the passwords of protected PDFs. */
    val rememberPasswords: Boolean = false,
    /** Whether one page is shown at a time instead of all of them one under another. */
    val singlePage: Boolean = false,
    /** The notes kept inside the document, as the user last typed them. */
    val notes: String = "",
    /** Goes up when the notes are replaced from the file, so the notes field starts over. */
    val notesVersion: Int = 0,
    /** Whether the document has changes that are not saved. */
    val unsavedChanges: Boolean = false,
    /** Whether the document is being saved. */
    val saving: Boolean = false,
    /** The tab the user asked to close while it has unsaved changes, to ask about. */
    val confirmClose: Int? = null,
    /** A copy of the document to print, once. */
    val printJob: PrintJob? = null,
    /** How far reading text from page images has come, while it runs. */
    val recognition: RecognitionProgress? = null,
) {
    /** Whether there are notes to export as a text file. */
    val canExportNotes: Boolean get() = phase == ReaderPhase.Ready && notes.isNotBlank()

    /** The file name suggested for the exported notes of the shown document. */
    val notesExportName: String get() = notesFileName(name)
}

/** The name of the text file for the notes of the PDF named [pdf]: `Report.pdf` gives `Report_notes.txt`. */
fun notesFileName(pdf: String): String {
    val base = (if (pdf.endsWith(".pdf", ignoreCase = true)) pdf.dropLast(4) else pdf).trim()
    return if (base.isEmpty()) "notes.txt" else "${base}_notes.txt"
}

/**
 * Holds the reader's state: the open documents, and for the one shown its sidebar, zoom and
 * search. Each document keeps its own zoom while another is shown.
 */
@HiltViewModel
class ReaderViewModel @Inject constructor(
    private val engine: PdfEngine,
    private val openRequests: OpenRequests,
    private val passwords: PasswordStore,
) : ViewModel() {
    private val _state = MutableStateFlow(ReaderUiState())

    /** The reader's state. */
    val state: StateFlow<ReaderUiState> = _state.asStateFlow()

    /** A document that is open, and what the reader showed of it when it was last put aside. */
    private class OpenTab(
        val id: Int,
        var address: String,
        val document: PdfDocument,
        var view: ReaderUiState = ReaderUiState(),
        /** The notes as they are in the file. */
        var savedNotes: String = "",
        /** Whether a page's content was changed since the file was last saved. */
        var contentEdited: Boolean = false,
        /** The name of the file, which Save As changes. */
        var name: String = document.name,
    )

    private val openTabs = mutableListOf<OpenTab>()
    private var tabIds = 0

    /** The document that is shown. */
    private var document: PdfDocument? = null
    private var pending: String? = null
    private var searching: Job? = null
    private var recognizing: Job? = null
    private var jumps = 0

    /** The words of the page a selection is on, and the word it started at. */
    private var selectionWords: List<PageWord> = emptyList()
    private var selectionStart = 0

    /** The page the screen shows, as it last reported. */
    private var shownPage = 0

    init {
        viewModelScope.launch {
            passwords.remembering.collect { on ->
                _state.update { it.copy(rememberPasswords = on) }
            }
        }
        viewModelScope.launch {
            openRequests.addresses.collect { address ->
                openRequests.taken()
                open(address)
            }
        }
    }

    /**
     * Opens the file the user chose; [address] is its content URI as text. A file that is
     * already open is shown again instead of being opened twice.
     */
    fun open(address: String) {
        openTabs.firstOrNull { it.address == address }?.let { tab ->
            switchTab(tab.id)
            return
        }
        _state.update { it.copy(phase = ReaderPhase.Opening, password = PasswordPrompt.None) }
        viewModelScope.launch { open(address, password = null) }
    }

    /** Tries the password the user typed for the protected file. */
    fun submitPassword(password: String) {
        val address = pending ?: return
        _state.update { it.copy(password = PasswordPrompt.None) }
        viewModelScope.launch { open(address, password) }
    }

    /** Turns remembering the passwords of protected PDFs on or off. */
    fun setRememberPasswords(on: Boolean) {
        viewModelScope.launch { passwords.setRemembering(on) }
    }

    /** Deletes every saved password, after the user confirmed. */
    fun forgetSavedPasswords() {
        viewModelScope.launch {
            passwords.forgetAll()
            notify(ReaderNotice.PasswordsForgotten)
        }
    }

    /** Gives up opening the protected file. */
    fun cancelPassword() {
        pending = null
        _state.update {
            it.copy(
                phase = phaseWithoutNewDocument(ReaderPhase.Empty),
                password = PasswordPrompt.None,
            )
        }
    }

    /** Shows another open document. */
    fun switchTab(id: Int) {
        if (id == _state.value.documentNumber) return
        val tab = openTabs.firstOrNull { it.id == id } ?: return
        putActiveAside()
        show(tab)
    }

    /**
     * Closes an open document. One with unsaved changes is shown and asked about first.
     * Closing the one shown shows its neighbor.
     */
    fun closeTab(id: Int) {
        val tab = openTabs.firstOrNull { it.id == id } ?: return
        val shown = id == _state.value.documentNumber
        val unsaved = if (shown) _state.value.unsavedChanges else tab.view.unsavedChanges
        if (unsaved) {
            switchTab(id)
            _state.update { it.copy(confirmClose = id) }
        } else {
            closeNow(id)
        }
    }

    /** Leaves the document with unsaved changes open. */
    fun cancelClose() = _state.update { it.copy(confirmClose = null) }

    /** Closes the document the user was asked about, without saving its changes. */
    fun discardAndClose() {
        val id = _state.value.confirmClose ?: return
        _state.update { it.copy(confirmClose = null) }
        closeNow(id)
    }

    /** Saves the document the user was asked about, and closes it if that worked. */
    fun saveAndClose() {
        val id = _state.value.confirmClose ?: return
        _state.update { it.copy(confirmClose = null) }
        viewModelScope.launch {
            if (save(address = null) && _state.value.documentNumber == id) closeNow(id)
        }
    }

    /** Reads the text on the image of the page shown, so it can be searched and selected. */
    fun recognizePage() = recognize(only = shownPage)

    /** Reads the text on every page image that has no text yet. */
    fun recognizeDocument() = recognize(only = null)

    /** Stops reading page images. What was read so far stays. */
    fun stopRecognition() {
        recognizing?.cancel()
        recognizing = null
        _state.update { it.copy(recognition = null) }
    }

    private fun recognize(only: Int?) {
        val tab = activeTab() ?: return
        if (recognizing?.isActive == true) return
        recognizing = viewModelScope.launch {
            val pages = if (only != null) {
                listOf(only)
            } else {
                tab.document.pageSizes.indices.filter { tab.document.needsRecognition(it) }
            }
            if (pages.isEmpty()) {
                notify(ReaderNotice.NothingToRecognize)
                return@launch
            }
            var read = 0
            var words = 0
            for (page in pages) {
                _state.update { it.copy(recognition = RecognitionProgress(read, pages.size)) }
                words += tab.document.recognizeWords(page) ?: 0
                read += 1
            }
            _state.update {
                it.copy(
                    recognition = null,
                    notice = ReaderNotice.TextRecognized(read, words),
                )
            }
            // A search that is showing now also finds the text just read.
            val query = _state.value.search.query
            if (query.isNotBlank() && _state.value.documentNumber == tab.id) {
                _state.update { it.copy(search = it.search.copy(query = "")) }
                search(query)
            }
        }
    }

    /** The user typed in the notes. */
    fun editNotes(text: String) {
        val tab = activeTab() ?: return
        if (text == _state.value.notes) return
        _state.update {
            it.copy(notes = text, unsavedChanges = tab.contentEdited || text != tab.savedNotes)
        }
    }

    /** Saves the document over the file it was opened from. */
    fun save() {
        viewModelScope.launch { save(address = null) }
    }

    /** Saves the document as the file the user chose, which it then is. */
    fun saveAs(address: String) {
        viewModelScope.launch { save(address) }
    }

    /** The file name suggested for a continuous-page copy of the shown document. */
    val continuousName: String get() = continuousName(_state.value.name)

    /**
     * Saves a copy with the pages joined into one tall page, including unsaved notes, as the
     * file the user chose at [address], which then opens in a tab of its own. The shown
     * document is not changed.
     */
    fun saveContinuousCopy(address: String, trimBlankSpace: Boolean) {
        val tab = activeTab() ?: return
        viewModelScope.launch {
            _state.update { it.copy(saving = true) }
            val result = if (tab.document.setNotes(_state.value.notes)) {
                tab.document.saveContinuousCopy(address, trimBlankSpace)
            } else {
                SaveResult.Failed
            }
            _state.update { it.copy(saving = false) }
            if (result is SaveResult.Saved) {
                open(
                    address,
                )
            } else {
                notify(ReaderNotice.ContinuousCopyFailed)
            }
        }
    }

    /** The screen wrote the notes to the text file the user chose, or could not. */
    fun notesExportFinished(worked: Boolean) =
        notify(if (worked) ReaderNotice.NotesExported else ReaderNotice.NotesExportFailed)

    /** Prepares a copy of the document for the system's print service. */
    fun print() {
        val tab = activeTab() ?: return
        viewModelScope.launch {
            // Print what is on screen, including notes not yet saved.
            tab.document.setNotes(_state.value.notes)
            val path = tab.document.printCopy()
            if (path == null) {
                notify(ReaderNotice.PrintFailed)
            } else {
                _state.update { it.copy(printJob = PrintJob(path, tab.name)) }
            }
        }
    }

    /** The screen handed the print copy to the print service. */
    fun printStarted() = _state.update { it.copy(printJob = null) }

    private fun activeTab(): OpenTab? =
        openTabs.firstOrNull { it.id == _state.value.documentNumber }

    /** Writes the shown document; returns whether it worked. */
    private suspend fun save(address: String?): Boolean {
        val tab = activeTab() ?: return false
        val notes = _state.value.notes
        _state.update { it.copy(saving = true) }
        val result = if (tab.document.setNotes(notes)) {
            tab.document.save(address)
        } else {
            SaveResult.Failed
        }
        val shown = _state.value.documentNumber == tab.id
        when (result) {
            is SaveResult.Saved -> {
                tab.savedNotes = notes
                tab.contentEdited = false
                if (address != null) {
                    tab.address = address
                    tab.name = result.name
                }
                val notice = if (result.leftOut > 0) {
                    ReaderNotice.SavedWithPartsLeftOut(result.leftOut)
                } else {
                    ReaderNotice.Saved(tab.name)
                }
                _state.update {
                    if (shown) {
                        it.copy(
                            saving = false,
                            unsavedChanges = it.notes != notes,
                            name = tab.name,
                            tabs = tabTitles(),
                            notice = notice,
                        )
                    } else {
                        it.copy(saving = false, tabs = tabTitles(), notice = notice)
                    }
                }
                if (!shown) tab.view = tab.view.copy(unsavedChanges = false)
            }

            SaveResult.Failed ->
                _state.update { it.copy(saving = false, notice = ReaderNotice.SaveFailed) }
        }
        return result is SaveResult.Saved
    }

    private fun closeNow(id: Int) {
        val index = openTabs.indexOfFirst { it.id == id }
        if (index < 0) return
        val closed = openTabs.removeAt(index)
        closed.document.close()
        if (id != _state.value.documentNumber) {
            _state.update { it.copy(tabs = tabTitles()) }
            return
        }
        searching?.cancel()
        recognizing?.cancel()
        document = null
        selectionWords = emptyList()
        val next = openTabs.getOrNull(index) ?: openTabs.lastOrNull()
        if (next == null) {
            _state.update {
                ReaderUiState(
                    sidebar = it.sidebar,
                    rememberPasswords = it.rememberPasswords,
                    singlePage = it.singlePage,
                )
            }
        } else {
            show(next)
        }
    }

    private fun tabTitles(): List<ReaderTab> = openTabs.map { ReaderTab(it.id, it.name) }

    /** Keeps what the reader shows of the active document, to show again later. */
    private fun putActiveAside() {
        searching?.cancel()
        recognizing?.cancel()
        val shown = _state.value
        openTabs.firstOrNull { it.id == shown.documentNumber }?.view = shown.copy(
            // A search that was stopped half way would show only part of its matches.
            search = if (shown.search.running) SearchState() else shown.search,
            selection = null,
            replacement = null,
            recognition = null,
            jump = null,
            zoomFocus = null,
            addressToOpen = null,
            notice = null,
        )
    }

    private fun show(tab: OpenTab) {
        document = tab.document
        selectionWords = emptyList()
        _state.update {
            tab.view.copy(
                phase = ReaderPhase.Ready,
                password = PasswordPrompt.None,
                tabs = tabTitles(),
                documentNumber = tab.id,
                name = tab.name,
                saving = false,
                confirmClose = null,
                printJob = null,
                pages = tab.document.pageSizes,
                // The panel beside the pages is the reader's, not a document's.
                sidebar = it.sidebar,
                notesVersion = it.notesVersion + 1,
                rememberPasswords = it.rememberPasswords,
                singlePage = it.singlePage,
            )
        }
    }

    /**
     * Draws a page [widthPixels] wide, or null when it cannot be drawn. The screen keeps the
     * images; nothing drawn is held here.
     */
    suspend fun renderPage(page: Int, widthPixels: Int): PageImage? {
        val open = document ?: return null
        val size = open.pageSizes.getOrNull(page) ?: return null
        if (widthPixels <= 0 || size.width <= 0) return null
        return open.render(page, widthPixels / size.width)
    }

    /** The links on a page; empty when there are none or the document is gone. */
    suspend fun pageLinks(page: Int): List<PageLink> = document?.links(page).orEmpty()

    /** Selects the word the user pressed and held on, at a point of a page in points. */
    fun selectWord(page: Int, x: Float, y: Float) {
        val open = document ?: return
        viewModelScope.launch {
            val words = open.words(page)
            if (document !== open) return@launch
            val word = Selecting.wordAt(words, x, y)
            if (word == null) {
                clearSelection()
                return@launch
            }
            selectionWords = words
            selectionStart = word
            _state.update { it.copy(selection = Selecting.selection(page, words, word, word)) }
        }
    }

    /** Stretches the selection to the word under the finger, on the page it started on. */
    fun extendSelection(x: Float, y: Float) {
        val page = _state.value.selection?.page ?: return
        val word = Selecting.wordAt(selectionWords, x, y) ?: return
        _state.update {
            it.copy(selection = Selecting.selection(page, selectionWords, selectionStart, word))
        }
    }

    /** Puts the selection away. */
    fun clearSelection() {
        selectionWords = emptyList()
        _state.update { it.copy(selection = null) }
    }

    /**
     * Asks to replace the selected text: shows the run it is in, for the user to change, or
     * says that the selection covers no editable text.
     */
    fun beginReplacingSelection() {
        val open = document ?: return
        val selection = _state.value.selection ?: return
        viewModelScope.launch {
            val text = open.selectedRunText(selection.page, selection.areas)
            if (document !== open) return@launch
            if (text == null) {
                notify(ReaderNotice.NoEditableText)
            } else {
                _state.update {
                    it.copy(replacement = TextReplacement(selection.page, selection.areas, text))
                }
            }
        }
    }

    /** Replaces the run being changed with [text]. Unchanged text changes nothing. */
    fun replaceText(text: String) {
        val request = _state.value.replacement ?: return
        val tab = activeTab() ?: return
        _state.update { it.copy(replacement = null) }
        if (text == request.original) return
        viewModelScope.launch {
            if (!tab.document.replaceText(request.page, request.areas, text)) {
                notify(ReaderNotice.ReplaceFailed)
                return@launch
            }
            tab.contentEdited = true
            selectionWords = emptyList()
            _state.update {
                it.copy(
                    selection = null,
                    unsavedChanges = true,
                    editedPage = request.page,
                    contentVersion = it.contentVersion + 1,
                )
            }
        }
    }

    /** The user closed the replacement without changing the text. */
    fun cancelReplacement() = _state.update { it.copy(replacement = null) }

    /** Shows or hides a panel beside the pages. Choosing the one shown hides it. */
    fun toggleSidebar(sidebar: Sidebar) = _state.update {
        it.copy(sidebar = if (it.sidebar == sidebar) Sidebar.None else sidebar)
    }

    /** Makes the pages wider or narrower by [factor], within the zoom limits. */
    fun zoomBy(factor: Float) = setZoom(_state.value.zoom * factor)

    /** Sets the page width as a multiple of the width that fits the screen. */
    fun setZoom(zoom: Float) = _state.update {
        it.copy(zoom = zoom.coerceIn(MINIMUM_ZOOM, MAXIMUM_ZOOM))
    }

    /**
     * Zooms in at a place the user double tapped, [across] and [down] points into [page]; a page zoomed
     * in or out by any amount goes back to the fitting width instead. Either way the place is
     * kept in view.
     */
    fun doubleTap(page: Int, across: Float, down: Float) {
        if (page !in _state.value.pages.indices) return
        val zoom = _state.value.zoom
        setZoom(if (abs(zoom - 1f) < 0.05f) DOUBLE_TAP_ZOOM else 1f)
        jumps += 1
        _state.update { it.copy(zoomFocus = ZoomFocus(page, across, down, jumps)) }
    }

    /** The screen shows this page now; kept to come back to when the view changes. */
    fun pageShown(page: Int) {
        shownPage = page
    }

    /** Shows one page at a time, or all of them one under another, staying on the page. */
    fun setSinglePage(on: Boolean) {
        if (on == _state.value.singlePage) return
        val page = shownPage
        _state.update { it.copy(singlePage = on) }
        goTo(page)
    }

    /** Scrolls to a page, [top] points down it. */
    fun goTo(page: Int, top: Float = 0f) {
        val count = _state.value.pages.size
        if (page !in 0 until count) return
        jumps += 1
        _state.update { it.copy(jump = PageJump(page, top.coerceAtLeast(0f), jumps)) }
    }

    /** Follows a bookmark, when it leads to a page. */
    fun follow(bookmark: Bookmark) {
        bookmark.page?.let { goTo(it, bookmark.top ?: 0f) }
    }

    /** Follows a link the user tapped. Only web and email addresses leave the app. */
    fun follow(link: PageLink) {
        when (val target = link.target) {
            is LinkTarget.Page -> goTo(target.page, target.top ?: 0f)

            is LinkTarget.Address ->
                if (opensOutside(target.address)) {
                    _state.update { it.copy(addressToOpen = target.address) }
                } else {
                    notify(ReaderNotice.LinkNotOpened(target.address))
                }

            is LinkTarget.Other -> notify(ReaderNotice.LinkNotOpened(target.name))
        }
    }

    /** The screen handed the address to the system. */
    fun addressOpened() = _state.update { it.copy(addressToOpen = null) }

    /** The system had nothing to open the address with. */
    fun addressNotOpened(address: String) = _state.update {
        it.copy(addressToOpen = null, notice = ReaderNotice.LinkNotOpened(address))
    }

    /** The screen showed the notice. */
    fun noticeShown() = _state.update { it.copy(notice = null) }

    /** Shows the search bar. */
    fun startSearch() = _state.update { it.copy(search = it.search.copy(active = true)) }

    /** Hides the search bar and clears what was found. */
    fun endSearch() {
        searching?.cancel()
        _state.update { it.copy(search = SearchState()) }
    }

    /** Searches the document for [query] as the user types it. */
    fun search(query: String) {
        if (query == _state.value.search.query) return
        searching?.cancel()
        val open = document
        if (open == null || query.isBlank()) {
            _state.update { it.copy(search = SearchState(active = true, query = query)) }
            return
        }
        _state.update {
            it.copy(search = SearchState(active = true, query = query, running = true))
        }
        searching = viewModelScope.launch {
            // Wait for a pause in typing before reading every page.
            delay(SEARCH_PAUSE_MILLIS)
            for (page in open.pageSizes.indices) {
                val found = open.search(page, query).map { SearchMatch(page, it.areas) }
                if (found.isEmpty()) continue
                _state.update { current ->
                    val search = current.search
                    val first = search.matches.isEmpty()
                    val next = search.copy(
                        matches = search.matches + found,
                        current = if (first) 0 else search.current,
                    )
                    // Show the first match as soon as it is found.
                    if (first) {
                        jumps += 1
                        current.copy(search = next, jump = jumpTo(found.first()))
                    } else {
                        current.copy(search = next)
                    }
                }
            }
            _state.update { it.copy(search = it.search.copy(running = false)) }
        }
    }

    /** Goes to the next match, from the last back to the first. */
    fun nextMatch() = stepMatch(1)

    /** Goes to the previous match, from the first back to the last. */
    fun previousMatch() = stepMatch(-1)

    private fun stepMatch(step: Int) {
        val search = _state.value.search
        if (search.matches.isEmpty()) return
        val index = (search.current + step).mod(search.matches.size)
        jumps += 1
        _state.update {
            it.copy(search = it.search.copy(current = index), jump = jumpTo(search.matches[index]))
        }
    }

    /** A jump that leaves a little of the page above the match in view. */
    private fun jumpTo(match: SearchMatch): PageJump {
        val top = match.areas.minOfOrNull { it.top } ?: 0f
        return PageJump(match.page, (top - MATCH_MARGIN_POINTS).coerceAtLeast(0f), jumps)
    }

    private fun notify(notice: ReaderNotice) = _state.update { it.copy(notice = notice) }

    private suspend fun open(address: String, password: String?) {
        // A saved password is tried before the user is asked for one.
        val remembering = passwords.remembering.first()
        val saved = if (password == null && remembering) passwords.password(address) else null
        var result = engine.open(address, password ?: saved)
        if (saved != null && result == OpenResult.WrongPassword) {
            // The file's password changed since it was saved.
            passwords.forget(address)
            result = OpenResult.PasswordRequired
        }
        when (result) {
            is OpenResult.Opened -> {
                if (password != null && remembering) passwords.save(address, password)
                pending = null
                putActiveAside()
                tabIds += 1
                val tab = OpenTab(tabIds, address, result.document)
                openTabs += tab
                show(tab)
                val bookmarks = result.document.bookmarks()
                val notes = result.document.notes()
                tab.savedNotes = notes
                if (document === result.document) {
                    _state.update {
                        it.copy(
                            bookmarks = bookmarks,
                            notes = notes,
                            notesVersion = it.notesVersion + 1,
                        )
                    }
                } else {
                    // The user went to another tab meanwhile.
                    tab.view = tab.view.copy(bookmarks = bookmarks, notes = notes)
                }
            }

            OpenResult.PasswordRequired -> askForPassword(address, PasswordPrompt.Needed)

            OpenResult.WrongPassword -> askForPassword(address, PasswordPrompt.Wrong)

            OpenResult.CannotRead -> {
                pending = null
                _state.update { it.copy(phase = phaseWithoutNewDocument(ReaderPhase.CannotRead)) }
            }

            OpenResult.Invalid -> {
                pending = null
                _state.update { it.copy(phase = phaseWithoutNewDocument(ReaderPhase.NotAPdf)) }
            }
        }
    }

    private fun askForPassword(address: String, prompt: PasswordPrompt) {
        pending = address
        _state.update {
            it.copy(phase = phaseWithoutNewDocument(ReaderPhase.Empty), password = prompt)
        }
    }

    /** A document that is already open stays on screen when another fails to open. */
    private fun phaseWithoutNewDocument(otherwise: ReaderPhase): ReaderPhase =
        if (document != null) ReaderPhase.Ready else otherwise

    override fun onCleared() {
        openTabs.forEach { it.document.close() }
        openTabs.clear()
        document = null
    }

    companion object {
        /** The narrowest and widest a page gets, as multiples of the fitting width. */
        const val MINIMUM_ZOOM = 0.5f
        const val MAXIMUM_ZOOM = 5f

        /** The zoom a double tap at the fitting width goes to. */
        const val DOUBLE_TAP_ZOOM = 2f

        /** The file name suggested for a continuous-page copy, as the desktop apps name it. */
        fun continuousName(name: String): String {
            val stem = name.substringBeforeLast('.', name).ifEmpty { name }
            return "$stem - continuous.pdf"
        }

        private const val SEARCH_PAUSE_MILLIS = 250L
        private const val MATCH_MARGIN_POINTS = 48f

        /**
         * Whether a link's address may be handed to the system: web pages and email only. A
         * PDF can carry any address, such as one that dials a number or opens another app.
         */
        fun opensOutside(address: String): Boolean {
            val scheme = address.substringBefore(':', "").lowercase()
            return scheme == "http" || scheme == "https" || scheme == "mailto"
        }
    }
}
