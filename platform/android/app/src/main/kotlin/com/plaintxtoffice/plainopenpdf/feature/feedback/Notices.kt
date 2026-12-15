package com.plaintxtoffice.plainopenpdf.feature.feedback

import android.content.Context
import androidx.compose.foundation.layout.WindowInsets
import androidx.compose.foundation.layout.consumeWindowInsets
import androidx.compose.foundation.layout.fillMaxSize
import androidx.compose.foundation.layout.padding
import androidx.compose.foundation.layout.safeDrawing
import androidx.compose.foundation.lazy.LazyColumn
import androidx.compose.foundation.lazy.itemsIndexed
import androidx.compose.material.icons.Icons
import androidx.compose.material.icons.automirrored.filled.ArrowBack
import androidx.compose.material3.ExperimentalMaterial3Api
import androidx.compose.material3.Icon
import androidx.compose.material3.IconButton
import androidx.compose.material3.MaterialTheme
import androidx.compose.material3.Scaffold
import androidx.compose.material3.Text
import androidx.compose.material3.TopAppBar
import androidx.compose.runtime.Composable
import androidx.compose.runtime.getValue
import androidx.compose.ui.Modifier
import androidx.compose.ui.platform.testTag
import androidx.compose.ui.res.stringResource
import androidx.compose.ui.text.font.FontFamily
import androidx.compose.ui.tooling.preview.PreviewLightDark
import androidx.compose.ui.unit.dp
import androidx.hilt.lifecycle.viewmodel.compose.hiltViewModel
import androidx.lifecycle.ViewModel
import androidx.lifecycle.compose.collectAsStateWithLifecycle
import androidx.lifecycle.viewModelScope
import com.plaintxtoffice.plainopenpdf.R
import com.plaintxtoffice.plainopenpdf.core.CoreDispatcher
import com.plaintxtoffice.plainopenpdf.core.EngineInfo
import com.plaintxtoffice.plainopenpdf.ui.theme.PlainOpenPDFTheme
import dagger.hilt.android.lifecycle.HiltViewModel
import dagger.hilt.android.qualifiers.ApplicationContext
import javax.inject.Inject
import kotlinx.coroutines.CoroutineDispatcher
import kotlinx.coroutines.flow.SharingStarted
import kotlinx.coroutines.flow.StateFlow
import kotlinx.coroutines.flow.flow
import kotlinx.coroutines.flow.flowOn
import kotlinx.coroutines.flow.stateIn

/** How many lines of the notices make one item of the list. */
private const val LINES_PER_BLOCK = 40

/** The notices cut into blocks of lines, so a long text is laid out a screen at a time. */
fun noticeBlocks(text: String): List<String> =
    text.trimEnd().lines().chunked(LINES_PER_BLOCK).map { it.joinToString("\n") }

/** Loads the licence notices: the core's, then the Android app's own libraries. */
@HiltViewModel
class NoticesViewModel @Inject constructor(
    engineInfo: EngineInfo,
    @ApplicationContext context: Context,
    @CoreDispatcher dispatcher: CoroutineDispatcher,
) : ViewModel() {
    /** The notices in blocks; empty until they are loaded. */
    val blocks: StateFlow<List<String>> = flow {
        val android = context.resources.openRawResource(R.raw.android_notices)
            .bufferedReader().use { it.readText() }
        emit(noticeBlocks(engineInfo.notices().orEmpty() + "\n" + android))
    }.flowOn(dispatcher).stateIn(viewModelScope, SharingStarted.WhileSubscribed(5_000), emptyList())
}

/** The licence notices of what the app includes. */
@Composable
fun NoticesRoute(
    onBack: () -> Unit,
    modifier: Modifier = Modifier,
    viewModel: NoticesViewModel = hiltViewModel(),
) {
    val blocks by viewModel.blocks.collectAsStateWithLifecycle()
    NoticesScreen(blocks = blocks, onBack = onBack, modifier = modifier)
}

@OptIn(ExperimentalMaterial3Api::class)
@Composable
fun NoticesScreen(blocks: List<String>, onBack: () -> Unit, modifier: Modifier = Modifier) {
    Scaffold(
        modifier = modifier,
        topBar = {
            TopAppBar(
                title = { Text(stringResource(R.string.about_notices)) },
                navigationIcon = {
                    IconButton(onClick = onBack) {
                        Icon(
                            Icons.AutoMirrored.Filled.ArrowBack,
                            contentDescription = stringResource(R.string.feedback_back),
                        )
                    }
                },
            )
        },
        contentWindowInsets = WindowInsets.safeDrawing,
    ) { padding ->
        LazyColumn(
            modifier = Modifier
                .fillMaxSize()
                .padding(padding)
                .consumeWindowInsets(padding)
                .padding(horizontal = 24.dp)
                .testTag("noticesText"),
        ) {
            itemsIndexed(blocks, key = { index, _ -> index }) { _, block ->
                Text(
                    text = block,
                    style = MaterialTheme.typography.bodySmall,
                    fontFamily = FontFamily.Monospace,
                )
            }
        }
    }
}

@PreviewLightDark
@Composable
private fun NoticesScreenPreview() {
    PlainOpenPDFTheme {
        NoticesScreen(blocks = listOf("PlainOpenPDF Licence Notices\n\nMIT License"), onBack = {})
    }
}
