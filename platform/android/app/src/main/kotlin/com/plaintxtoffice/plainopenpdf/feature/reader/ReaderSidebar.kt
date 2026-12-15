package com.plaintxtoffice.plainopenpdf.feature.reader

import androidx.compose.foundation.Image
import androidx.compose.foundation.background
import androidx.compose.foundation.border
import androidx.compose.foundation.clickable
import androidx.compose.foundation.layout.Arrangement
import androidx.compose.foundation.layout.Box
import androidx.compose.foundation.layout.Column
import androidx.compose.foundation.layout.PaddingValues
import androidx.compose.foundation.layout.aspectRatio
import androidx.compose.foundation.layout.fillMaxSize
import androidx.compose.foundation.layout.fillMaxWidth
import androidx.compose.foundation.layout.padding
import androidx.compose.foundation.layout.width
import androidx.compose.foundation.lazy.LazyColumn
import androidx.compose.foundation.lazy.itemsIndexed
import androidx.compose.foundation.text.input.rememberTextFieldState
import androidx.compose.material3.MaterialTheme
import androidx.compose.material3.Text
import androidx.compose.material3.TextField
import androidx.compose.runtime.Composable
import androidx.compose.runtime.LaunchedEffect
import androidx.compose.runtime.getValue
import androidx.compose.runtime.key
import androidx.compose.runtime.produceState
import androidx.compose.runtime.snapshotFlow
import androidx.compose.ui.Alignment
import androidx.compose.ui.Modifier
import androidx.compose.ui.graphics.Color
import androidx.compose.ui.layout.ContentScale
import androidx.compose.ui.platform.LocalDensity
import androidx.compose.ui.res.stringResource
import androidx.compose.ui.semantics.Role
import androidx.compose.ui.text.style.TextOverflow
import androidx.compose.ui.unit.dp
import com.plaintxtoffice.plainopenpdf.R
import com.plaintxtoffice.plainopenpdf.core.Bookmark
import com.plaintxtoffice.plainopenpdf.core.PageSize

private val ThumbnailWidth = 132.dp

/** Small images of the pages; tapping one goes to it. */
@Composable
fun PagesPanel(
    pages: List<PageSize>,
    thumbnails: PageImages,
    onPageClick: (Int) -> Unit,
    modifier: Modifier = Modifier,
) {
    val widthPixels = with(LocalDensity.current) { ThumbnailWidth.roundToPx() }
    LazyColumn(
        modifier = modifier,
        contentPadding = PaddingValues(vertical = 12.dp),
        verticalArrangement = Arrangement.spacedBy(12.dp),
        horizontalAlignment = Alignment.CenterHorizontally,
    ) {
        itemsIndexed(pages, key = { index, _ -> index }) { index, size ->
            val image by produceState(
                thumbnails.held(index),
                thumbnails,
                index,
                thumbnails.version,
            ) {
                value = thumbnails.at(index, widthPixels)
            }
            Column(
                modifier = Modifier.clickable(
                    onClickLabel = stringResource(R.string.reader_go_to_page, index + 1),
                    role = Role.Button,
                ) { onPageClick(index) },
                horizontalAlignment = Alignment.CenterHorizontally,
            ) {
                Box(
                    modifier = Modifier
                        .width(ThumbnailWidth)
                        .aspectRatio((size.width / size.height).toFloat().coerceIn(0.2f, 5f))
                        .background(Color.White)
                        .border(1.dp, MaterialTheme.colorScheme.outlineVariant),
                ) {
                    image?.let { drawn ->
                        Image(
                            bitmap = drawn,
                            contentDescription = null,
                            modifier = Modifier.fillMaxSize(),
                            contentScale = ContentScale.FillBounds,
                        )
                    }
                }
                Text(
                    text = (index + 1).toString(),
                    modifier = Modifier.padding(top = 4.dp),
                    style = MaterialTheme.typography.labelMedium,
                )
            }
        }
    }
}

/** The document's outline; tapping an entry goes where it leads. */
@Composable
fun BookmarksPanel(
    bookmarks: List<Bookmark>,
    onBookmarkClick: (Bookmark) -> Unit,
    modifier: Modifier = Modifier,
) {
    if (bookmarks.isEmpty()) {
        Box(modifier = modifier.padding(16.dp), contentAlignment = Alignment.Center) {
            Text(
                text = stringResource(R.string.reader_no_bookmarks),
                color = MaterialTheme.colorScheme.onSurfaceVariant,
            )
        }
        return
    }
    LazyColumn(modifier = modifier, contentPadding = PaddingValues(vertical = 8.dp)) {
        itemsIndexed(bookmarks) { _, bookmark ->
            Text(
                text = bookmark.title,
                modifier = Modifier
                    .fillMaxWidth()
                    .clickable(enabled = bookmark.page != null, role = Role.Button) {
                        onBookmarkClick(bookmark)
                    }
                    .padding(
                        start = 16.dp * bookmark.level.coerceIn(1, 6),
                        end = 16.dp,
                        top = 12.dp,
                        bottom = 12.dp,
                    ),
                maxLines = 2,
                overflow = TextOverflow.Ellipsis,
                style = MaterialTheme.typography.bodyMedium,
            )
        }
    }
}

/** The notes kept inside the PDF. They are written to the file when it is saved. */
@Composable
fun NotesPanel(
    notes: String,
    version: Int,
    onNotesChange: (String) -> Unit,
    modifier: Modifier = Modifier,
) {
    // A new field for each document, and when its notes arrive from the file.
    key(version) {
        val field = rememberTextFieldState(notes)
        LaunchedEffect(field) {
            snapshotFlow { field.text.toString() }.collect(onNotesChange)
        }
        TextField(
            state = field,
            modifier = modifier.padding(8.dp),
            placeholder = { Text(stringResource(R.string.reader_notes_hint)) },
        )
    }
}
