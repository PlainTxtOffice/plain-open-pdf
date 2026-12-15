package com.plaintxtoffice.plainopenpdf.feature.reader

import android.content.ClipData
import android.content.Context
import android.print.PrintManager
import androidx.activity.compose.rememberLauncherForActivityResult
import androidx.activity.result.contract.ActivityResultContracts
import androidx.compose.foundation.horizontalScroll
import androidx.compose.foundation.layout.Arrangement
import androidx.compose.foundation.layout.Box
import androidx.compose.foundation.layout.Column
import androidx.compose.foundation.layout.Row
import androidx.compose.foundation.layout.RowScope
import androidx.compose.foundation.layout.fillMaxHeight
import androidx.compose.foundation.layout.fillMaxSize
import androidx.compose.foundation.layout.fillMaxWidth
import androidx.compose.foundation.layout.navigationBarsPadding
import androidx.compose.foundation.layout.padding
import androidx.compose.foundation.layout.width
import androidx.compose.foundation.layout.widthIn
import androidx.compose.foundation.layout.windowInsetsPadding
import androidx.compose.foundation.lazy.LazyListState
import androidx.compose.foundation.lazy.rememberLazyListState
import androidx.compose.foundation.rememberScrollState
import androidx.compose.foundation.text.input.TextFieldLineLimits
import androidx.compose.foundation.text.input.rememberTextFieldState
import androidx.compose.material.icons.Icons
import androidx.compose.material.icons.filled.Close
import androidx.compose.material.icons.filled.KeyboardArrowDown
import androidx.compose.material.icons.filled.KeyboardArrowUp
import androidx.compose.material.icons.filled.MoreVert
import androidx.compose.material.icons.filled.Search
import androidx.compose.material3.AlertDialog
import androidx.compose.material3.Button
import androidx.compose.material3.Checkbox
import androidx.compose.material3.CircularProgressIndicator
import androidx.compose.material3.DropdownMenu
import androidx.compose.material3.DropdownMenuItem
import androidx.compose.material3.HorizontalDivider
import androidx.compose.material3.Icon
import androidx.compose.material3.IconButton
import androidx.compose.material3.LinearProgressIndicator
import androidx.compose.material3.MaterialTheme
import androidx.compose.material3.OutlinedButton
import androidx.compose.material3.Scaffold
import androidx.compose.material3.SecureTextField
import androidx.compose.material3.SnackbarHost
import androidx.compose.material3.SnackbarHostState
import androidx.compose.material3.Surface
import androidx.compose.material3.Text
import androidx.compose.material3.TextButton
import androidx.compose.material3.TextField
import androidx.compose.material3.TopAppBar
import androidx.compose.material3.TopAppBarDefaults
import androidx.compose.material3.VerticalDivider
import androidx.compose.runtime.Composable
import androidx.compose.runtime.LaunchedEffect
import androidx.compose.runtime.getValue
import androidx.compose.runtime.mutableStateOf
import androidx.compose.runtime.remember
import androidx.compose.runtime.rememberCoroutineScope
import androidx.compose.runtime.rememberUpdatedState
import androidx.compose.runtime.saveable.rememberSaveable
import androidx.compose.runtime.setValue
import androidx.compose.runtime.snapshotFlow
import androidx.compose.ui.Alignment
import androidx.compose.ui.Modifier
import androidx.compose.ui.focus.FocusRequester
import androidx.compose.ui.focus.focusRequester
import androidx.compose.ui.platform.ClipEntry
import androidx.compose.ui.platform.LocalClipboard
import androidx.compose.ui.platform.LocalContext
import androidx.compose.ui.platform.LocalUriHandler
import androidx.compose.ui.platform.testTag
import androidx.compose.ui.res.pluralStringResource
import androidx.compose.ui.res.stringResource
import androidx.compose.ui.text.style.TextOverflow
import androidx.compose.ui.tooling.preview.Preview
import androidx.compose.ui.unit.dp
import androidx.hilt.lifecycle.viewmodel.compose.hiltViewModel
import androidx.lifecycle.compose.collectAsStateWithLifecycle
import com.plaintxtoffice.plainopenpdf.BuildConfig
import com.plaintxtoffice.plainopenpdf.R
import com.plaintxtoffice.plainopenpdf.core.Bookmark
import com.plaintxtoffice.plainopenpdf.core.PageSize
import com.plaintxtoffice.plainopenpdf.ui.theme.PlainOpenPDFTheme
import java.io.File
import kotlinx.coroutines.Dispatchers
import kotlinx.coroutines.launch
import kotlinx.coroutines.withContext

/** How much memory the page images and the small page images may take. */
private const val PAGE_IMAGES_MEGABYTES = 160
private const val THUMBNAIL_MEGABYTES = 16

private val SidebarWidth = 220.dp

/** The label Android shows for text this app put on the clipboard. */
private const val CLIP_LABEL = "PlainOpenPDF"

/** What the user can do on the reader screen. */
class ReaderActions(
    val open: () -> Unit = {},
    val switchTab: (Int) -> Unit = {},
    val closeTab: (Int) -> Unit = {},
    val toggleSidebar: (Sidebar) -> Unit = {},
    val goTo: (Int) -> Unit = {},
    val followBookmark: (Bookmark) -> Unit = {},
    val startSearch: () -> Unit = {},
    val endSearch: () -> Unit = {},
    val search: (String) -> Unit = {},
    val nextMatch: () -> Unit = {},
    val previousMatch: () -> Unit = {},
    val submitPassword: (String) -> Unit = {},
    val cancelPassword: () -> Unit = {},
    val copySelection: () -> Unit = {},
    val replaceSelection: () -> Unit = {},
    val replaceText: (String) -> Unit = {},
    val cancelReplacement: () -> Unit = {},
    val editNotes: (String) -> Unit = {},
    val save: () -> Unit = {},
    val saveAs: () -> Unit = {},
    val saveContinuous: (trimBlankSpace: Boolean) -> Unit = {},
    val exportNotes: () -> Unit = {},
    val print: () -> Unit = {},
    val recognizePage: () -> Unit = {},
    val recognizeDocument: () -> Unit = {},
    val stopRecognition: () -> Unit = {},
    val cancelClose: () -> Unit = {},
    val discardAndClose: () -> Unit = {},
    val saveAndClose: () -> Unit = {},
    val setSinglePage: (Boolean) -> Unit = {},
    val setRememberPasswords: (Boolean) -> Unit = {},
    val forgetSavedPasswords: () -> Unit = {},
    val sendFeedback: () -> Unit = {},
    val about: () -> Unit = {},
    val pages: PageListActions = PageListActions(),
)

/** The reader screen, connected to its view model, the file picker and the system browser. */
@Composable
fun ReaderRoute(
    onSendFeedback: () -> Unit,
    onAbout: () -> Unit,
    modifier: Modifier = Modifier,
    viewModel: ReaderViewModel = hiltViewModel(),
) {
    val state by viewModel.state.collectAsStateWithLifecycle()
    val picker = rememberLauncherForActivityResult(ActivityResultContracts.OpenDocument()) { uri ->
        if (uri != null) viewModel.open(uri.toString())
    }
    val saver = rememberLauncherForActivityResult(
        ActivityResultContracts.CreateDocument("application/pdf"),
    ) { uri ->
        if (uri != null) viewModel.saveAs(uri.toString())
    }
    var trimming by rememberSaveable { mutableStateOf(false) }
    val continuousSaver = rememberLauncherForActivityResult(
        ActivityResultContracts.CreateDocument("application/pdf"),
    ) { uri ->
        if (uri != null) viewModel.saveContinuousCopy(uri.toString(), trimming)
    }
    val clipboard = LocalClipboard.current
    val scope = rememberCoroutineScope()
    val resolver = LocalContext.current.contentResolver
    val notesSaver = rememberLauncherForActivityResult(
        ActivityResultContracts.CreateDocument(NOTES_FILE_TYPE),
    ) { uri ->
        if (uri != null) {
            // The notes as typed, saved or not.
            val notes = viewModel.state.value.notes
            scope.launch {
                val worked = withContext(Dispatchers.IO) { writeNotes(resolver, uri, notes) }
                viewModel.notesExportFinished(worked)
            }
        }
    }
    val sendFeedback by rememberUpdatedState(onSendFeedback)
    val about by rememberUpdatedState(onAbout)
    val actions = remember {
        ReaderActions(
            sendFeedback = { sendFeedback() },
            about = { about() },
            copySelection = {
                viewModel.state.value.selection?.let { selection ->
                    scope.launch {
                        val clip = ClipData.newPlainText(CLIP_LABEL, selection.text)
                        clipboard.setClipEntry(ClipEntry(clip))
                        viewModel.clearSelection()
                    }
                }
            },
            replaceSelection = viewModel::beginReplacingSelection,
            replaceText = viewModel::replaceText,
            cancelReplacement = viewModel::cancelReplacement,
            open = { picker.launch(arrayOf("application/pdf")) },
            editNotes = viewModel::editNotes,
            save = viewModel::save,
            saveAs = { saver.launch(viewModel.state.value.name) },
            saveContinuous = { trimBlankSpace ->
                trimming = trimBlankSpace
                continuousSaver.launch(viewModel.continuousName)
            },
            exportNotes = { notesSaver.launch(viewModel.state.value.notesExportName) },
            print = viewModel::print,
            recognizePage = viewModel::recognizePage,
            recognizeDocument = viewModel::recognizeDocument,
            stopRecognition = viewModel::stopRecognition,
            cancelClose = viewModel::cancelClose,
            discardAndClose = viewModel::discardAndClose,
            saveAndClose = viewModel::saveAndClose,
            setSinglePage = viewModel::setSinglePage,
            setRememberPasswords = viewModel::setRememberPasswords,
            forgetSavedPasswords = viewModel::forgetSavedPasswords,
            switchTab = viewModel::switchTab,
            closeTab = viewModel::closeTab,
            toggleSidebar = viewModel::toggleSidebar,
            goTo = { page -> viewModel.goTo(page) },
            followBookmark = viewModel::follow,
            startSearch = viewModel::startSearch,
            endSearch = viewModel::endSearch,
            search = viewModel::search,
            nextMatch = viewModel::nextMatch,
            previousMatch = viewModel::previousMatch,
            submitPassword = viewModel::submitPassword,
            cancelPassword = viewModel::cancelPassword,
            pages = PageListActions(
                zoomBy = viewModel::zoomBy,
                setZoom = viewModel::setZoom,
                doubleTap = viewModel::doubleTap,
                followLink = viewModel::follow,
                selectWord = viewModel::selectWord,
                extendSelection = viewModel::extendSelection,
                clearSelection = viewModel::clearSelection,
                pageShown = viewModel::pageShown,
                pageLinks = viewModel::pageLinks,
            ),
        )
    }
    // New images for each document: the old document's pages must not show in the new one.
    val images = remember(state.documentNumber) {
        PageImages(PAGE_IMAGES_MEGABYTES, viewModel::renderPage)
    }
    val thumbnails = remember(state.documentNumber) {
        PageImages(THUMBNAIL_MEGABYTES, viewModel::renderPage)
    }
    // The edited page is drawn again; the others keep their images.
    LaunchedEffect(state.contentVersion) {
        if (state.contentVersion > 0) {
            images.forget(state.editedPage)
            thumbnails.forget(state.editedPage)
        }
    }
    // Each open document keeps its place in its pages while another is shown.
    val listStates = remember { mutableMapOf<Int, LazyListState>() }
    val open = state.tabs.map { it.id }
    listStates.keys.retainAll { it in open }
    val listState = listStates.getOrPut(state.documentNumber) { LazyListState() }
    val snackbars = remember { SnackbarHostState() }

    val uriHandler = LocalUriHandler.current
    LaunchedEffect(state.addressToOpen) {
        val address = state.addressToOpen ?: return@LaunchedEffect
        try {
            uriHandler.openUri(address)
            viewModel.addressOpened()
        } catch (_: IllegalArgumentException) {
            // No app on the tablet opens this address.
            viewModel.addressNotOpened(address)
        }
    }
    val context = LocalContext.current
    LaunchedEffect(state.printJob) {
        val job = state.printJob ?: return@LaunchedEffect
        viewModel.printStarted()
        val service = context.getSystemService(Context.PRINT_SERVICE) as? PrintManager
        service?.print(job.name, PdfPrintAdapter(File(job.path), job.name), null)
    }
    val notice = state.notice
    val noticeText = when (notice) {
        is ReaderNotice.LinkNotOpened -> stringResource(
            R.string.reader_link_not_opened,
            notice.name,
        )

        ReaderNotice.PasswordsForgotten -> stringResource(R.string.reader_passwords_forgotten)

        is ReaderNotice.Saved -> stringResource(R.string.reader_saved, notice.name)

        is ReaderNotice.SavedWithPartsLeftOut ->
            pluralStringResource(
                R.plurals.reader_saved_left_out_parts,
                notice.count,
                notice.count,
            )

        ReaderNotice.SaveFailed -> stringResource(R.string.reader_save_failed)

        ReaderNotice.PrintFailed -> stringResource(R.string.reader_print_failed)

        ReaderNotice.ContinuousCopyFailed -> stringResource(R.string.reader_continuous_failed)

        ReaderNotice.NoEditableText -> stringResource(R.string.reader_no_editable_text)

        ReaderNotice.ReplaceFailed -> stringResource(R.string.reader_replace_failed)

        ReaderNotice.NotesExported -> stringResource(R.string.reader_notes_exported)

        ReaderNotice.NotesExportFailed -> stringResource(R.string.reader_notes_export_failed)

        is ReaderNotice.TextRecognized -> pluralStringResource(
            R.plurals.reader_text_recognized,
            notice.pages,
            notice.pages,
            notice.words,
        )

        ReaderNotice.NothingToRecognize -> stringResource(R.string.reader_nothing_to_recognize)

        null -> null
    }
    LaunchedEffect(notice) {
        if (noticeText != null) {
            viewModel.noticeShown()
            snackbars.showSnackbar(noticeText)
        }
    }

    ReaderScreen(
        state = state,
        actions = actions,
        images = images,
        thumbnails = thumbnails,
        appVersion = BuildConfig.VERSION_NAME,
        modifier = modifier,
        listState = listState,
        snackbars = snackbars,
    )
}

/** One open document: its pages, a panel beside them, zoom and search. */
@Composable
fun ReaderScreen(
    state: ReaderUiState,
    actions: ReaderActions,
    images: PageImages,
    thumbnails: PageImages,
    appVersion: String,
    modifier: Modifier = Modifier,
    listState: LazyListState = rememberLazyListState(),
    snackbars: SnackbarHostState = remember { SnackbarHostState() },
) {
    val ready = state.phase == ReaderPhase.Ready
    Scaffold(
        modifier = modifier,
        topBar = {
            Column {
                if (ready && state.search.active) {
                    SearchBar(state.search, actions)
                } else {
                    TopAppBar(
                        title = {
                            Text(
                                text = if (ready) state.name else stringResource(R.string.app_name),
                                maxLines = 1,
                                overflow = TextOverflow.Ellipsis,
                            )
                        },
                        actions = {
                            if (ready) DocumentActions(state, actions)
                            TextButton(onClick = actions.open) {
                                Text(stringResource(R.string.reader_open))
                            }
                            MoreMenu(state, actions)
                        },
                    )
                }
                if (state.tabs.isNotEmpty()) {
                    TabStrip(state.tabs, state.documentNumber, actions.switchTab, actions.closeTab)
                }
            }
        },
        bottomBar = {
            val recognition = state.recognition
            if (ready && state.selection != null) {
                SelectionBar(
                    onCopy = actions.copySelection,
                    onReplace = actions.replaceSelection,
                    onCancel = actions.pages.clearSelection,
                )
            } else if (ready && recognition != null) {
                RecognitionBar(recognition, actions.stopRecognition)
            }
        },
        snackbarHost = { SnackbarHost(snackbars) },
    ) { innerPadding ->
        Box(
            modifier = Modifier
                .padding(innerPadding)
                .fillMaxSize(),
            contentAlignment = Alignment.Center,
        ) {
            when (state.phase) {
                ReaderPhase.Empty -> Column(
                    horizontalAlignment = Alignment.CenterHorizontally,
                    verticalArrangement = Arrangement.spacedBy(16.dp),
                ) {
                    Message(stringResource(R.string.reader_empty_state), appVersion)
                    OutlinedButton(
                        onClick = actions.sendFeedback,
                        modifier = Modifier.testTag("homeSendFeedback"),
                    ) { Text(stringResource(R.string.feedback_title)) }
                }

                ReaderPhase.Opening -> Column(horizontalAlignment = Alignment.CenterHorizontally) {
                    CircularProgressIndicator()
                    Text(
                        text = stringResource(R.string.reader_opening),
                        modifier = Modifier.padding(top = 16.dp),
                    )
                }

                ReaderPhase.Ready -> Document(state, actions, images, thumbnails, listState)

                ReaderPhase.CannotRead ->
                    Message(stringResource(R.string.reader_cannot_read), appVersion)

                ReaderPhase.NotAPdf ->
                    Message(stringResource(R.string.reader_not_a_pdf), appVersion)
            }
        }
    }
    if (state.confirmClose != null) {
        AlertDialog(
            onDismissRequest = actions.cancelClose,
            title = { Text(stringResource(R.string.reader_unsaved_title)) },
            text = { Text(stringResource(R.string.reader_unsaved_message, state.name)) },
            confirmButton = {
                TextButton(onClick = actions.saveAndClose) {
                    Text(stringResource(R.string.reader_save))
                }
            },
            dismissButton = {
                Row {
                    TextButton(onClick = actions.cancelClose) {
                        Text(stringResource(R.string.reader_cancel))
                    }
                    TextButton(onClick = actions.discardAndClose) {
                        Text(stringResource(R.string.reader_discard))
                    }
                }
            },
        )
    }
    state.replacement?.let { replacement ->
        ReplaceTextDialog(
            original = replacement.original,
            onReplace = actions.replaceText,
            onCancel = actions.cancelReplacement,
        )
    }
    if (state.password != PasswordPrompt.None) {
        PasswordDialog(
            wrong = state.password == PasswordPrompt.Wrong,
            onSubmit = actions.submitPassword,
            onCancel = actions.cancelPassword,
        )
    }
}

@Composable
private fun RowScope.DocumentActions(state: ReaderUiState, actions: ReaderActions) {
    TextButton(onClick = { actions.toggleSidebar(Sidebar.Pages) }) {
        Text(stringResource(R.string.reader_pages))
    }
    TextButton(onClick = { actions.toggleSidebar(Sidebar.Bookmarks) }) {
        Text(stringResource(R.string.reader_bookmarks))
    }
    TextButton(onClick = { actions.toggleSidebar(Sidebar.Notes) }) {
        Text(stringResource(R.string.reader_notes))
    }
    if (state.zoom != 1f) {
        TextButton(onClick = { actions.pages.setZoom(1f) }) {
            Text(stringResource(R.string.reader_fit_width))
        }
    }
    IconButton(onClick = actions.startSearch) {
        Icon(Icons.Default.Search, contentDescription = stringResource(R.string.reader_search))
    }
}

/** The settings that are not about one document. */
@Composable
private fun MoreMenu(state: ReaderUiState, actions: ReaderActions) {
    val singlePage = state.singlePage
    val rememberPasswords = state.rememberPasswords
    val ready = state.phase == ReaderPhase.Ready
    Box {
        var shown by remember { mutableStateOf(false) }
        var confirming by remember { mutableStateOf(false) }
        var choosingContinuous by remember { mutableStateOf(false) }
        IconButton(onClick = { shown = true }) {
            Icon(Icons.Default.MoreVert, contentDescription = stringResource(R.string.reader_more))
        }
        DropdownMenu(expanded = shown, onDismissRequest = { shown = false }) {
            if (ready) {
                DropdownMenuItem(
                    text = { Text(stringResource(R.string.reader_save)) },
                    onClick = {
                        shown = false
                        actions.save()
                    },
                    enabled = state.unsavedChanges && !state.saving,
                )
                DropdownMenuItem(
                    text = { Text(stringResource(R.string.reader_save_as)) },
                    onClick = {
                        shown = false
                        actions.saveAs()
                    },
                    enabled = !state.saving,
                )
                DropdownMenuItem(
                    text = { Text(stringResource(R.string.reader_save_continuous)) },
                    onClick = {
                        shown = false
                        choosingContinuous = true
                    },
                    enabled = !state.saving,
                    modifier = Modifier.testTag("menuSaveContinuous"),
                )
                DropdownMenuItem(
                    text = { Text(stringResource(R.string.reader_print)) },
                    onClick = {
                        shown = false
                        actions.print()
                    },
                )
                DropdownMenuItem(
                    text = { Text(stringResource(R.string.reader_export_notes)) },
                    onClick = {
                        shown = false
                        actions.exportNotes()
                    },
                    enabled = state.canExportNotes,
                )
                HorizontalDivider()
                DropdownMenuItem(
                    text = { Text(stringResource(R.string.reader_recognize_page)) },
                    onClick = {
                        shown = false
                        actions.recognizePage()
                    },
                    enabled = state.recognition == null,
                )
                DropdownMenuItem(
                    text = { Text(stringResource(R.string.reader_recognize_document)) },
                    onClick = {
                        shown = false
                        actions.recognizeDocument()
                    },
                    enabled = state.recognition == null,
                )
                HorizontalDivider()
            }
            DropdownMenuItem(
                text = { Text(stringResource(R.string.reader_single_page)) },
                onClick = {
                    shown = false
                    actions.setSinglePage(!singlePage)
                },
                trailingIcon = {
                    Checkbox(checked = singlePage, onCheckedChange = null)
                },
            )
            DropdownMenuItem(
                text = { Text(stringResource(R.string.reader_remember_passwords)) },
                onClick = {
                    shown = false
                    actions.setRememberPasswords(!rememberPasswords)
                },
                trailingIcon = {
                    Checkbox(checked = rememberPasswords, onCheckedChange = null)
                },
            )
            DropdownMenuItem(
                text = { Text(stringResource(R.string.reader_forget_passwords)) },
                onClick = {
                    shown = false
                    confirming = true
                },
            )
            HorizontalDivider()
            DropdownMenuItem(
                text = { Text(stringResource(R.string.feedback_title)) },
                onClick = {
                    shown = false
                    actions.sendFeedback()
                },
                modifier = Modifier.testTag("menuSendFeedback"),
            )
            DropdownMenuItem(
                text = { Text(stringResource(R.string.about_menu)) },
                onClick = {
                    shown = false
                    actions.about()
                },
                modifier = Modifier.testTag("menuAbout"),
            )
        }
        if (choosingContinuous) {
            AlertDialog(
                onDismissRequest = { choosingContinuous = false },
                title = { Text(stringResource(R.string.reader_continuous_title)) },
                text = { Text(stringResource(R.string.reader_continuous_message)) },
                confirmButton = {
                    TextButton(
                        onClick = {
                            choosingContinuous = false
                            actions.saveContinuous(true)
                        },
                    ) {
                        Text(stringResource(R.string.reader_continuous_trim))
                    }
                },
                dismissButton = {
                    Row {
                        TextButton(onClick = { choosingContinuous = false }) {
                            Text(stringResource(R.string.reader_cancel))
                        }
                        TextButton(
                            onClick = {
                                choosingContinuous = false
                                actions.saveContinuous(false)
                            },
                        ) {
                            Text(stringResource(R.string.reader_continuous_keep))
                        }
                    }
                },
            )
        }
        if (confirming) {
            AlertDialog(
                onDismissRequest = { confirming = false },
                title = { Text(stringResource(R.string.reader_forget_passwords_title)) },
                text = { Text(stringResource(R.string.reader_forget_passwords_message)) },
                confirmButton = {
                    TextButton(
                        onClick = {
                            confirming = false
                            actions.forgetSavedPasswords()
                        },
                    ) {
                        Text(stringResource(R.string.reader_forget_passwords_confirm))
                    }
                },
                dismissButton = {
                    TextButton(onClick = { confirming = false }) {
                        Text(stringResource(R.string.reader_cancel))
                    }
                },
            )
        }
    }
}

/** How far reading text from page images has come, and the button that stops it. */
@Composable
private fun RecognitionBar(progress: RecognitionProgress, onStop: () -> Unit) {
    Surface(color = MaterialTheme.colorScheme.surfaceContainer) {
        Row(
            modifier = Modifier
                .fillMaxWidth()
                .navigationBarsPadding()
                .padding(horizontal = 16.dp, vertical = 4.dp),
            verticalAlignment = Alignment.CenterVertically,
            horizontalArrangement = Arrangement.spacedBy(16.dp),
        ) {
            Text(
                text = stringResource(
                    R.string.reader_recognizing,
                    progress.done + 1,
                    progress.total,
                ),
                style = MaterialTheme.typography.bodyMedium,
            )
            LinearProgressIndicator(
                progress = { progress.done / progress.total.coerceAtLeast(1).toFloat() },
                modifier = Modifier.weight(1f),
            )
            TextButton(onClick = onStop) { Text(stringResource(R.string.reader_stop)) }
        }
    }
}

/** What to do with the selected words. */
@Composable
private fun SelectionBar(onCopy: () -> Unit, onReplace: () -> Unit, onCancel: () -> Unit) {
    Surface(color = MaterialTheme.colorScheme.surfaceContainer) {
        Row(
            modifier = Modifier
                .fillMaxWidth()
                .navigationBarsPadding()
                .padding(horizontal = 16.dp, vertical = 4.dp),
            horizontalArrangement = Arrangement.spacedBy(8.dp, Alignment.End),
        ) {
            OutlinedButton(onClick = onCancel) { Text(stringResource(R.string.reader_cancel)) }
            OutlinedButton(
                onClick = onReplace,
                modifier = Modifier.testTag("replaceSelection"),
            ) { Text(stringResource(R.string.reader_replace_text_action)) }
            Button(onClick = onCopy) { Text(stringResource(R.string.reader_copy)) }
        }
    }
}

/** The open documents: tapping one shows it, and its cross closes it. */
@Composable
private fun TabStrip(
    tabs: List<ReaderTab>,
    shown: Int,
    onSelect: (Int) -> Unit,
    onClose: (Int) -> Unit,
) {
    Row(
        modifier = Modifier
            .fillMaxWidth()
            .horizontalScroll(rememberScrollState())
            .padding(horizontal = 8.dp),
        horizontalArrangement = Arrangement.spacedBy(4.dp),
    ) {
        for (tab in tabs) {
            val selected = tab.id == shown
            Surface(
                selected = selected,
                onClick = { onSelect(tab.id) },
                shape = MaterialTheme.shapes.small,
                color = if (selected) {
                    MaterialTheme.colorScheme.secondaryContainer
                } else {
                    MaterialTheme.colorScheme.surface
                },
            ) {
                Row(verticalAlignment = Alignment.CenterVertically) {
                    Text(
                        text = tab.name,
                        modifier = Modifier
                            .padding(start = 12.dp)
                            .widthIn(max = 220.dp),
                        maxLines = 1,
                        overflow = TextOverflow.Ellipsis,
                        style = MaterialTheme.typography.labelLarge,
                    )
                    IconButton(onClick = { onClose(tab.id) }) {
                        Icon(
                            Icons.Default.Close,
                            contentDescription = stringResource(
                                R.string.reader_close_tab,
                                tab.name,
                            ),
                        )
                    }
                }
            }
        }
    }
}

@Composable
private fun SearchBar(search: SearchState, actions: ReaderActions) {
    val field = rememberTextFieldState(search.query)
    val focus = remember { FocusRequester() }
    LaunchedEffect(field) {
        snapshotFlow { field.text.toString() }.collect(actions.search)
    }
    LaunchedEffect(Unit) { focus.requestFocus() }
    Surface(color = MaterialTheme.colorScheme.surfaceContainer) {
        Row(
            modifier = Modifier
                .fillMaxWidth()
                .windowInsetsPadding(TopAppBarDefaults.windowInsets)
                .padding(horizontal = 8.dp, vertical = 4.dp),
            verticalAlignment = Alignment.CenterVertically,
            horizontalArrangement = Arrangement.spacedBy(4.dp),
        ) {
            TextField(
                state = field,
                modifier = Modifier
                    .weight(1f)
                    .focusRequester(focus),
                placeholder = { Text(stringResource(R.string.reader_search_hint)) },
                lineLimits = TextFieldLineLimits.SingleLine,
            )
            Text(
                text = when {
                    search.matches.isNotEmpty() -> stringResource(
                        R.string.reader_match_of,
                        search.current + 1,
                        search.matches.size,
                    )

                    search.running -> stringResource(R.string.reader_searching)

                    search.query.isBlank() -> ""

                    else -> stringResource(R.string.reader_no_matches)
                },
                modifier = Modifier.padding(horizontal = 8.dp),
                style = MaterialTheme.typography.bodyMedium,
            )
            IconButton(onClick = actions.previousMatch, enabled = search.matches.isNotEmpty()) {
                Icon(
                    Icons.Default.KeyboardArrowUp,
                    contentDescription = stringResource(R.string.reader_previous_match),
                )
            }
            IconButton(onClick = actions.nextMatch, enabled = search.matches.isNotEmpty()) {
                Icon(
                    Icons.Default.KeyboardArrowDown,
                    contentDescription = stringResource(R.string.reader_next_match),
                )
            }
            IconButton(onClick = actions.endSearch) {
                Icon(
                    Icons.Default.Close,
                    contentDescription = stringResource(R.string.reader_close_search),
                )
            }
        }
    }
}

@Composable
private fun Document(
    state: ReaderUiState,
    actions: ReaderActions,
    images: PageImages,
    thumbnails: PageImages,
    listState: LazyListState,
) {
    Row(modifier = Modifier.fillMaxSize()) {
        if (state.sidebar != Sidebar.None) {
            val panel = Modifier
                .width(SidebarWidth)
                .fillMaxHeight()
            when (state.sidebar) {
                Sidebar.Pages -> PagesPanel(state.pages, thumbnails, actions.goTo, panel)

                Sidebar.Bookmarks -> BookmarksPanel(state.bookmarks, actions.followBookmark, panel)

                Sidebar.Notes ->
                    NotesPanel(state.notes, state.notesVersion, actions.editNotes, panel)

                Sidebar.None -> Unit
            }
            VerticalDivider()
        }
        PageList(
            state = state,
            images = images,
            listState = listState,
            actions = actions.pages,
            modifier = Modifier
                .weight(1f)
                .fillMaxHeight(),
        )
    }
}

@Composable
private fun Message(text: String, appVersion: String) {
    Column(
        modifier = Modifier.padding(24.dp),
        verticalArrangement = Arrangement.spacedBy(8.dp),
        horizontalAlignment = Alignment.CenterHorizontally,
    ) {
        Text(text = text, style = MaterialTheme.typography.titleLarge)
        Text(
            text = stringResource(R.string.reader_app_version, appVersion),
            style = MaterialTheme.typography.bodyMedium,
            color = MaterialTheme.colorScheme.onSurfaceVariant,
        )
    }
}

/** The field where the user types the text that replaces a run of text. */
@Composable
private fun ReplaceTextDialog(
    original: String,
    onReplace: (String) -> Unit,
    onCancel: () -> Unit,
) {
    val typed = rememberTextFieldState(original)
    AlertDialog(
        onDismissRequest = onCancel,
        title = { Text(stringResource(R.string.reader_replace_text_title)) },
        text = {
            Column(verticalArrangement = Arrangement.spacedBy(12.dp)) {
                Text(stringResource(R.string.reader_replace_text_message))
                TextField(
                    state = typed,
                    modifier = Modifier.testTag("replacementText"),
                    label = { Text(stringResource(R.string.reader_replace_text_label)) },
                    lineLimits = TextFieldLineLimits.SingleLine,
                )
            }
        },
        confirmButton = {
            TextButton(onClick = { onReplace(typed.text.toString()) }) {
                Text(stringResource(R.string.reader_replace))
            }
        },
        dismissButton = {
            TextButton(onClick = onCancel) { Text(stringResource(R.string.reader_cancel)) }
        },
    )
}

@Composable
private fun PasswordDialog(wrong: Boolean, onSubmit: (String) -> Unit, onCancel: () -> Unit) {
    val password = rememberTextFieldState()
    AlertDialog(
        onDismissRequest = onCancel,
        title = { Text(stringResource(R.string.reader_password_title)) },
        text = {
            Column(verticalArrangement = Arrangement.spacedBy(12.dp)) {
                Text(
                    stringResource(
                        if (wrong) {
                            R.string.reader_password_wrong
                        } else {
                            R.string.reader_password_message
                        },
                    ),
                )
                SecureTextField(
                    state = password,
                    label = { Text(stringResource(R.string.reader_password_label)) },
                    isError = wrong,
                )
            }
        },
        confirmButton = {
            TextButton(onClick = { onSubmit(password.text.toString()) }) {
                Text(stringResource(R.string.reader_password_open))
            }
        },
        dismissButton = {
            TextButton(onClick = onCancel) { Text(stringResource(R.string.reader_cancel)) }
        },
    )
}

private val PreviewImages = PageImages(1) { _, _ -> null }

@Preview(showBackground = true, widthDp = 1280, heightDp = 800)
@Composable
private fun ReaderEmptyPreview() {
    PlainOpenPDFTheme {
        ReaderScreen(ReaderUiState(), ReaderActions(), PreviewImages, PreviewImages, "0.1.0")
    }
}

@Preview(showBackground = true, widthDp = 1280, heightDp = 800)
@Composable
private fun ReaderBookmarksDarkPreview() {
    PlainOpenPDFTheme(darkTheme = true) {
        ReaderScreen(
            state = ReaderUiState(
                phase = ReaderPhase.Ready,
                name = "Annual Report.pdf",
                pages = List(12) { PageSize(612.0, 792.0) },
                sidebar = Sidebar.Bookmarks,
                bookmarks = listOf(
                    Bookmark(1, "Summary", 0, null),
                    Bookmark(2, "Results by Region", 3, 120f),
                    Bookmark(1, "Outlook", 9, null),
                ),
            ),
            actions = ReaderActions(),
            images = PreviewImages,
            thumbnails = PreviewImages,
            appVersion = "0.1.0",
        )
    }
}

@Preview(showBackground = true, widthDp = 800, heightDp = 1280)
@Composable
private fun ReaderSearchPreview() {
    PlainOpenPDFTheme {
        ReaderScreen(
            state = ReaderUiState(
                phase = ReaderPhase.Ready,
                name = "Annual Report.pdf",
                pages = List(12) { PageSize(612.0, 792.0) },
                search = SearchState(active = true, query = "revenue", running = true),
            ),
            actions = ReaderActions(),
            images = PreviewImages,
            thumbnails = PreviewImages,
            appVersion = "0.1.0",
        )
    }
}

@Preview(showBackground = true, widthDp = 1280, heightDp = 800)
@Composable
private fun ReaderPasswordPreview() {
    PlainOpenPDFTheme {
        ReaderScreen(
            state = ReaderUiState(password = PasswordPrompt.Wrong),
            actions = ReaderActions(),
            images = PreviewImages,
            thumbnails = PreviewImages,
            appVersion = "0.1.0",
        )
    }
}
