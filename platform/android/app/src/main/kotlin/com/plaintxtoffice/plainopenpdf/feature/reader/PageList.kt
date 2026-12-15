package com.plaintxtoffice.plainopenpdf.feature.reader

import androidx.compose.foundation.Canvas
import androidx.compose.foundation.Image
import androidx.compose.foundation.background
import androidx.compose.foundation.gestures.awaitEachGesture
import androidx.compose.foundation.gestures.awaitFirstDown
import androidx.compose.foundation.gestures.calculateZoom
import androidx.compose.foundation.gestures.detectDragGesturesAfterLongPress
import androidx.compose.foundation.gestures.detectTapGestures
import androidx.compose.foundation.gestures.scrollBy
import androidx.compose.foundation.horizontalScroll
import androidx.compose.foundation.layout.Arrangement
import androidx.compose.foundation.layout.Box
import androidx.compose.foundation.layout.BoxWithConstraints
import androidx.compose.foundation.layout.PaddingValues
import androidx.compose.foundation.layout.fillMaxHeight
import androidx.compose.foundation.layout.fillMaxSize
import androidx.compose.foundation.layout.padding
import androidx.compose.foundation.layout.size
import androidx.compose.foundation.layout.width
import androidx.compose.foundation.lazy.LazyColumn
import androidx.compose.foundation.lazy.LazyListState
import androidx.compose.foundation.lazy.itemsIndexed
import androidx.compose.foundation.pager.HorizontalPager
import androidx.compose.foundation.pager.rememberPagerState
import androidx.compose.foundation.rememberScrollState
import androidx.compose.foundation.verticalScroll
import androidx.compose.material3.MaterialTheme
import androidx.compose.material3.Surface
import androidx.compose.material3.Text
import androidx.compose.runtime.Composable
import androidx.compose.runtime.LaunchedEffect
import androidx.compose.runtime.derivedStateOf
import androidx.compose.runtime.getValue
import androidx.compose.runtime.produceState
import androidx.compose.runtime.remember
import androidx.compose.runtime.withFrameNanos
import androidx.compose.ui.Alignment
import androidx.compose.ui.Modifier
import androidx.compose.ui.geometry.Offset
import androidx.compose.ui.geometry.Size
import androidx.compose.ui.graphics.Color
import androidx.compose.ui.input.pointer.PointerEventPass
import androidx.compose.ui.input.pointer.pointerInput
import androidx.compose.ui.layout.ContentScale
import androidx.compose.ui.platform.LocalDensity
import androidx.compose.ui.res.stringResource
import androidx.compose.ui.semantics.contentDescription
import androidx.compose.ui.semantics.semantics
import androidx.compose.ui.unit.dp
import com.plaintxtoffice.plainopenpdf.R
import com.plaintxtoffice.plainopenpdf.core.PageLink
import com.plaintxtoffice.plainopenpdf.core.PageSize
import com.plaintxtoffice.plainopenpdf.core.ViewRect
import kotlin.math.roundToInt

/** The colors search matches are marked with; the current one stands out. */
private val MatchColor = Color(0x66FFD54F)
private val CurrentMatchColor = Color(0x99FF9800)

/** The color selected words are marked with. */
private val SelectionColor = Color(0x552979FF)

private val PageGap = 12.dp
private val PageMargin = 16.dp

/** What the page list needs besides the state. */
class PageListActions(
    val zoomBy: (Float) -> Unit = {},
    val setZoom: (Float) -> Unit = {},
    val doubleTap: (page: Int, across: Float, down: Float) -> Unit = { _, _, _ -> },
    val followLink: (PageLink) -> Unit = {},
    val selectWord: (page: Int, x: Float, y: Float) -> Unit = { _, _, _ -> },
    val extendSelection: (x: Float, y: Float) -> Unit = { _, _ -> },
    val clearSelection: () -> Unit = {},
    val pageShown: (Int) -> Unit = {},
    val pageLinks: suspend (Int) -> List<PageLink> = { emptyList() },
)

/**
 * The pages, pinched to zoom and tapped to follow links: one under another and scrolled, or
 * one at a time and swiped, as the user chose.
 */
@Composable
fun PageList(
    state: ReaderUiState,
    images: PageImages,
    listState: LazyListState,
    actions: PageListActions,
    modifier: Modifier = Modifier,
) {
    BoxWithConstraints(modifier = modifier) {
        val density = LocalDensity.current
        val fitWidth = maxWidth - PageMargin * 2
        val pageWidth = fitWidth * state.zoom
        val widthPixels = with(density) { pageWidth.roundToPx() }
        val marginPixels = with(density) { PageMargin.toPx() }
        val viewWidth = constraints.maxWidth.toFloat()
        val viewHeight = constraints.maxHeight.toFloat()
        val pagerState = rememberPagerState(
            initialPage = listState.firstVisibleItemIndex,
            pageCount = { state.pages.size },
        )

        LaunchedEffect(state.jump, state.singlePage) {
            val jump = state.jump ?: return@LaunchedEffect
            val size = state.pages.getOrNull(jump.page) ?: return@LaunchedEffect
            if (state.singlePage) {
                pagerState.scrollToPage(jump.page)
            } else {
                val pixelsAPoint = widthPixels / size.width.toFloat()
                listState.scrollToItem(jump.page, (jump.top * pixelsAPoint).toInt())
            }
        }

        val current by remember(listState, pagerState, state.singlePage) {
            derivedStateOf {
                if (state.singlePage) pagerState.currentPage else listState.firstVisibleItemIndex
            }
        }
        LaunchedEffect(current) { actions.pageShown(current) }

        if (state.singlePage) {
            HorizontalPager(
                state = pagerState,
                modifier = Modifier
                    .fillMaxSize()
                    .pinchToZoom(actions.zoomBy),
                key = { it },
            ) { index ->
                val downScroll = rememberScrollState()
                val acrossScroll = rememberScrollState()
                // Brings the place double tapped on this page to the middle of the screen.
                LaunchedEffect(state.zoomFocus) {
                    val focus =
                        state.zoomFocus?.takeIf { it.page == index } ?: return@LaunchedEffect
                    val size = state.pages.getOrNull(index) ?: return@LaunchedEffect
                    val pixelsAPoint = widthPixels / size.width.toFloat()
                    withFrameNanos { } // The page takes its new size first.
                    acrossScroll.scrollTo(
                        (marginPixels + focus.across * pixelsAPoint - viewWidth / 2).roundToInt(),
                    )
                    downScroll.scrollTo(
                        (marginPixels + focus.down * pixelsAPoint - viewHeight / 2).roundToInt(),
                    )
                }
                // A page taller or wider than the screen scrolls inside its own space.
                Box(
                    modifier = Modifier
                        .fillMaxSize()
                        .verticalScroll(downScroll)
                        .horizontalScroll(acrossScroll)
                        .padding(PageMargin),
                ) {
                    PageItem(
                        index = index,
                        size = state.pages[index],
                        widthPixels = widthPixels,
                        images = images,
                        matches = state.search.matchesOn(index),
                        selected = state.selection?.takeIf { it.page == index }?.areas.orEmpty(),
                        selecting = state.selection != null,
                        actions = actions,
                    )
                }
            }
        } else {
            val acrossScroll = rememberScrollState()
            // Brings the place double tapped to the middle of the screen.
            LaunchedEffect(state.zoomFocus) {
                val focus = state.zoomFocus ?: return@LaunchedEffect
                val size = state.pages.getOrNull(focus.page) ?: return@LaunchedEffect
                val pixelsAPoint = widthPixels / size.width.toFloat()
                withFrameNanos { } // The pages take their new size first.
                acrossScroll.scrollTo(
                    (marginPixels + focus.across * pixelsAPoint - viewWidth / 2).roundToInt(),
                )
                listState.scrollToItem(focus.page)
                listState.scrollBy(focus.down * pixelsAPoint - viewHeight / 2)
            }
            Box(
                modifier = Modifier
                    .fillMaxSize()
                    .pinchToZoom(actions.zoomBy)
                    .horizontalScroll(acrossScroll),
            ) {
                LazyColumn(
                    state = listState,
                    modifier = Modifier
                        .width(pageWidth + PageMargin * 2)
                        .fillMaxHeight(),
                    contentPadding = PaddingValues(PageMargin),
                    verticalArrangement = Arrangement.spacedBy(PageGap),
                ) {
                    itemsIndexed(state.pages, key = { index, _ -> index }) { index, size ->
                        PageItem(
                            index = index,
                            size = size,
                            widthPixels = widthPixels,
                            images = images,
                            matches = state.search.matchesOn(index),
                            selected =
                                state.selection?.takeIf { it.page == index }?.areas.orEmpty(),
                            selecting = state.selection != null,
                            actions = actions,
                        )
                    }
                }
            }
        }

        if (state.pages.isNotEmpty()) {
            Surface(
                modifier = Modifier
                    .align(Alignment.BottomCenter)
                    .padding(12.dp),
                shape = MaterialTheme.shapes.small,
                color = MaterialTheme.colorScheme.inverseSurface.copy(alpha = 0.8f),
                contentColor = MaterialTheme.colorScheme.inverseOnSurface,
            ) {
                Text(
                    text = stringResource(R.string.reader_page_of, current + 1, state.pages.size),
                    modifier = Modifier.padding(horizontal = 12.dp, vertical = 4.dp),
                    style = MaterialTheme.typography.labelLarge,
                )
            }
        }
    }
}

/** A match's rectangles on one page, and whether it is the one the reader is at. */
private class PageMatch(val areas: List<ViewRect>, val current: Boolean)

private fun SearchState.matchesOn(page: Int): List<PageMatch> =
    matches.mapIndexedNotNull { index, match ->
        if (match.page == page) PageMatch(match.areas, index == current) else null
    }

/** Two fingers moving apart or together change the zoom; one finger is left to scrolling. */
private fun Modifier.pinchToZoom(zoomBy: (Float) -> Unit): Modifier = pointerInput(zoomBy) {
    awaitEachGesture {
        awaitFirstDown(requireUnconsumed = false)
        do {
            val event = awaitPointerEvent(PointerEventPass.Initial)
            if (event.changes.count { it.pressed } >= 2) {
                val zoom = event.calculateZoom()
                if (zoom != 1f) zoomBy(zoom)
                event.changes.forEach { it.consume() }
            }
        } while (event.changes.any { it.pressed })
    }
}

@Composable
private fun PageItem(
    index: Int,
    size: PageSize,
    widthPixels: Int,
    images: PageImages,
    matches: List<PageMatch>,
    selected: List<ViewRect>,
    selecting: Boolean,
    actions: PageListActions,
    modifier: Modifier = Modifier,
) {
    val density = LocalDensity.current
    val pixelsAPoint = widthPixels / size.width.toFloat()
    val heightPixels = (size.height * pixelsAPoint).toInt()
    val image by produceState(images.held(index), images, index, widthPixels, images.version) {
        value = images.at(index, widthPixels)
    }
    val links by produceState(emptyList(), actions, index) {
        value = actions.pageLinks(index)
    }
    val description = stringResource(R.string.reader_page_description, index + 1)

    Box(
        modifier = modifier
            .size(with(density) { widthPixels.toDp() }, with(density) { heightPixels.toDp() })
            .background(Color.White)
            .semantics { contentDescription = description }
            .pointerInput(links, pixelsAPoint, selecting) {
                detectTapGestures(
                    // Zooms in at the place tapped, or back out to the fitting width.
                    onDoubleTap = { position ->
                        actions.doubleTap(
                            index,
                            position.x / pixelsAPoint,
                            position.y / pixelsAPoint,
                        )
                    },
                    onTap = { position ->
                        val x = position.x / pixelsAPoint
                        val y = position.y / pixelsAPoint
                        if (selecting) {
                            actions.clearSelection()
                        } else {
                            links.firstOrNull { it.area.contains(x, y) }?.let(actions.followLink)
                        }
                    },
                )
            }
            // Press and hold selects a word; moving the finger then stretches the selection.
            .pointerInput(index, pixelsAPoint) {
                detectDragGesturesAfterLongPress(
                    onDragStart = { position ->
                        actions.selectWord(
                            index,
                            position.x / pixelsAPoint,
                            position.y / pixelsAPoint,
                        )
                    },
                    onDrag = { change, _ ->
                        change.consume()
                        actions.extendSelection(
                            change.position.x / pixelsAPoint,
                            change.position.y / pixelsAPoint,
                        )
                    },
                )
            },
    ) {
        image?.let { drawn ->
            Image(
                bitmap = drawn,
                contentDescription = null,
                modifier = Modifier.fillMaxSize(),
                contentScale = ContentScale.FillBounds,
            )
        }
        if (matches.isNotEmpty() || selected.isNotEmpty()) {
            Canvas(modifier = Modifier.fillMaxSize()) {
                for (area in selected) {
                    drawRect(
                        color = SelectionColor,
                        topLeft = Offset(area.left * pixelsAPoint, area.top * pixelsAPoint),
                        size = Size(
                            (area.right - area.left) * pixelsAPoint,
                            (area.bottom - area.top) * pixelsAPoint,
                        ),
                    )
                }
                for (match in matches) {
                    for (area in match.areas) {
                        drawRect(
                            color = if (match.current) CurrentMatchColor else MatchColor,
                            topLeft = Offset(area.left * pixelsAPoint, area.top * pixelsAPoint),
                            size = Size(
                                (area.right - area.left) * pixelsAPoint,
                                (area.bottom - area.top) * pixelsAPoint,
                            ),
                        )
                    }
                }
            }
        }
    }
}
