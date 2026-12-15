package com.plaintxtoffice.plainopenpdf.feature.reader

import com.plaintxtoffice.plainopenpdf.core.PageWord
import com.plaintxtoffice.plainopenpdf.core.ViewRect
import kotlin.math.max

/** The words the user selected on [page]: where they lie, and their text for copying. */
data class TextSelection(val page: Int, val areas: List<ViewRect>, val text: String)

/**
 * A run of text the user is replacing: the selection it was found from, and its text as the
 * page shows it now.
 */
data class TextReplacement(val page: Int, val areas: List<ViewRect>, val original: String)

/** The rules of selecting words on a page, apart from any screen. */
internal object Selecting {
    /** How far from a word, in points, a touch still counts as on it. */
    const val REACH = 24f

    /**
     * The word at a point of the page: the one that holds it, or else the nearest within
     * [REACH]. Null when no word is that near.
     */
    fun wordAt(words: List<PageWord>, x: Float, y: Float): Int? {
        val inside = words.indexOfFirst { it.area.contains(x, y) }
        if (inside >= 0) return inside
        return words.indices
            .minByOrNull { distance(words[it].area, x, y) }
            ?.takeIf { distance(words[it].area, x, y) <= REACH }
    }

    /** The selection from one word to another, in the order the page is read. */
    fun selection(page: Int, words: List<PageWord>, from: Int, to: Int): TextSelection? {
        if (from !in words.indices || to !in words.indices) return null
        val chosen = words.subList(minOf(from, to), maxOf(from, to) + 1)
        return TextSelection(page, chosen.map { it.area }, text(chosen))
    }

    /** The words as text: a space between words of a line, a line break between lines. */
    fun text(words: List<PageWord>): String = buildString {
        words.forEachIndexed { index, word ->
            if (index > 0) {
                val previous = words[index - 1]
                val sameLine = previous.block == word.block && previous.line == word.line
                append(if (sameLine) ' ' else '\n')
            }
            append(word.text)
        }
    }

    /** How far a point is from a rectangle; 0 inside it. */
    private fun distance(area: ViewRect, x: Float, y: Float): Float {
        val across = max(max(area.left - x, x - area.right), 0f)
        val down = max(max(area.top - y, y - area.bottom), 0f)
        return max(across, down)
    }
}
