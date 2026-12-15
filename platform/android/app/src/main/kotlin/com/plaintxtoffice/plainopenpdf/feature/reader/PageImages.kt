package com.plaintxtoffice.plainopenpdf.feature.reader

import android.util.LruCache
import androidx.compose.runtime.getValue
import androidx.compose.runtime.mutableIntStateOf
import androidx.compose.runtime.setValue
import androidx.compose.ui.graphics.ImageBitmap
import androidx.compose.ui.graphics.asImageBitmap
import androidx.core.graphics.createBitmap
import com.plaintxtoffice.plainopenpdf.core.PageImage
import kotlinx.coroutines.delay

/**
 * The page images the screen is showing or showed lately, one for each page, at most
 * [megabytes] of them. The least recently used are dropped first, so memory stays bounded
 * however long the document is.
 */
class PageImages(
    megabytes: Int,
    private val render: suspend (page: Int, width: Int) -> PageImage?,
) {
    private class Entry(val width: Int, val image: ImageBitmap, val kilobytes: Int)

    private val cache = object : LruCache<Int, Entry>(megabytes * 1024) {
        override fun sizeOf(key: Int, value: Entry): Int = value.kilobytes
    }

    /** Pages whose content changed since their image was drawn. */
    private val stale = mutableSetOf<Int>()

    /** Goes up when a page's content changes, so the pages shown ask for images again. */
    var version by mutableIntStateOf(0)
        private set

    /** The image held for a page, at whatever width it was last drawn, if any. */
    fun held(page: Int): ImageBitmap? = cache.get(page)?.image

    /**
     * The page drawn [width] pixels wide: the held image when it has that width, otherwise a
     * new one. While another width is held the new one waits a moment, so a pinch that is
     * still moving does not draw every width it passes through.
     */
    suspend fun at(page: Int, width: Int): ImageBitmap? {
        val held = cache.get(page)
        val current = page !in stale
        if (held != null && held.width == width && current) return held.image
        if (held != null && current) delay(REDRAW_PAUSE_MILLIS)
        stale.remove(page)
        val drawn = render(page, width) ?: return held?.image
        // The page's red, green, blue and alpha bytes are the byte order of this bitmap.
        val bitmap = createBitmap(drawn.width, drawn.height)
        bitmap.copyPixelsFromBuffer(drawn.rgba.duplicate())
        val image = bitmap.asImageBitmap()
        cache.put(page, Entry(width, image, bitmap.byteCount / 1024))
        return image
    }

    /**
     * Marks a page's image as out of date, so that the next request draws it again: its
     * content changed. The old image is still shown until the new one is drawn.
     */
    fun forget(page: Int) {
        stale.add(page)
        version++
    }

    private companion object {
        const val REDRAW_PAUSE_MILLIS = 150L
    }
}
