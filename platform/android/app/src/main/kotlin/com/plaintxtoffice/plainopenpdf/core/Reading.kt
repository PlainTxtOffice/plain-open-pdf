package com.plaintxtoffice.plainopenpdf.core

/**
 * A rectangle on a page as it is displayed, in points from the page's top left corner. The
 * core gives every position this way, so the app never handles PDF coordinates or rotation.
 */
data class ViewRect(val left: Float, val top: Float, val right: Float, val bottom: Float) {
    /** Whether the point lies inside the rectangle. */
    fun contains(x: Float, y: Float): Boolean = x in left..right && y in top..bottom
}

/** One entry of a document's outline; [page] and [top] say where it leads, when it says. */
data class Bookmark(val level: Int, val title: String, val page: Int?, val top: Float?)

/** Where a link leads. */
sealed interface LinkTarget {
    /** A page of this document, and how far down it in points when the link says. */
    data class Page(val page: Int, val top: Float?) : LinkTarget

    /** An address written as a URI: a web page, an email address, or something else. */
    data class Address(val address: String) : LinkTarget

    /** Another file or a program, which a tablet app does not open; [name] names it. */
    data class Other(val name: String) : LinkTarget
}

/** A link on a page: tapping inside [area] follows it to [target]. */
data class PageLink(val area: ViewRect, val target: LinkTarget)

/** A word on a page, with the block and line the engine read it in. */
data class PageWord(val area: ViewRect, val block: Int, val line: Int, val text: String)

/** One place a search found its text on a page: a rectangle for each line it touches. */
data class SearchPlace(val areas: List<ViewRect>)

/**
 * Readers of the core's text results: one item a line, with tabs between its fields and `-`
 * for a missing number. The formats are written in `tablet_core/core/src/reading.rs`; change
 * both together. A line that does not fit its format is left out.
 */
internal object CoreLines {
    fun bookmarks(text: String): List<Bookmark> = text.lineSequence().mapNotNull { line ->
        val fields = line.split('\t', limit = 4)
        if (fields.size < 4) return@mapNotNull null
        val level = fields[0].toIntOrNull() ?: return@mapNotNull null
        Bookmark(level, fields[3], fields[1].toIntOrNull(), fields[2].toFloatOrNull())
    }.toList()

    fun links(text: String): List<PageLink> = text.lineSequence().mapNotNull { line ->
        val fields = line.split('\t', limit = 8)
        if (fields.size < 8) return@mapNotNull null
        val area = rect(fields, 0) ?: return@mapNotNull null
        val target = when (fields[4]) {
            "page" -> LinkTarget.Page(
                fields[5].toIntOrNull() ?: return@mapNotNull null,
                fields[6].toFloatOrNull(),
            )

            "uri" -> LinkTarget.Address(fields[7])

            "other" -> LinkTarget.Other(fields[7])

            else -> return@mapNotNull null
        }
        PageLink(area, target)
    }.toList()

    fun words(text: String): List<PageWord> = text.lineSequence().mapNotNull { line ->
        val fields = line.split('\t', limit = 7)
        if (fields.size < 7) return@mapNotNull null
        val area = rect(fields, 0) ?: return@mapNotNull null
        val block = fields[4].toIntOrNull() ?: return@mapNotNull null
        val lineNumber = fields[5].toIntOrNull() ?: return@mapNotNull null
        PageWord(area, block, lineNumber, fields[6])
    }.toList()

    fun places(text: String): List<SearchPlace> {
        val byPlace = sortedMapOf<Int, MutableList<ViewRect>>()
        for (line in text.lineSequence()) {
            val fields = line.split('\t')
            if (fields.size < 5) continue
            val place = fields[0].toIntOrNull() ?: continue
            val area = rect(fields, 1) ?: continue
            byPlace.getOrPut(place) { mutableListOf() } += area
        }
        return byPlace.values.map(::SearchPlace)
    }

    private fun rect(fields: List<String>, first: Int): ViewRect? {
        val numbers = (first until first + 4).map { fields[it].toFloatOrNull() ?: return null }
        return ViewRect(numbers[0], numbers[1], numbers[2], numbers[3])
    }
}
