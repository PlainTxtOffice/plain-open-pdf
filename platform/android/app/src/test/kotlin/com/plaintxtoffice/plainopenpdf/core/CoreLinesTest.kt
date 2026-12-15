package com.plaintxtoffice.plainopenpdf.core

import org.junit.Assert.assertEquals
import org.junit.Test

class CoreLinesTest {
    @Test
    fun readsBookmarksWithAndWithoutATarget() {
        val text = "1\t0\t100.00\tStart here\n2\t1\t-\tSecond Page\n1\t-\t-\tNowhere\n"

        assertEquals(
            listOf(
                Bookmark(1, "Start here", 0, 100f),
                Bookmark(2, "Second Page", 1, null),
                Bookmark(1, "Nowhere", null, null),
            ),
            CoreLines.bookmarks(text),
        )
    }

    @Test
    fun readsLinksOfEveryKind() {
        val text = "72.00\t172.00\t172.00\t192.00\tpage\t1\t0.00\t\n" +
            "1.00\t2.00\t3.00\t4.00\turi\t-\t-\thttps://plaintxtoffice.com/\n" +
            "1.00\t2.00\t3.00\t4.00\tother\t-\t-\tother.pdf\n"

        assertEquals(
            listOf(
                PageLink(ViewRect(72f, 172f, 172f, 192f), LinkTarget.Page(1, 0f)),
                PageLink(
                    ViewRect(1f, 2f, 3f, 4f),
                    LinkTarget.Address("https://plaintxtoffice.com/"),
                ),
                PageLink(ViewRect(1f, 2f, 3f, 4f), LinkTarget.Other("other.pdf")),
            ),
            CoreLines.links(text),
        )
    }

    @Test
    fun readsWords() {
        val text = "72.00\t75.00\t130.00\t97.00\t0\t0\tPlain\n" +
            "140.00\t75.00\t200.00\t97.00\t0\t0\tOpen\n"

        assertEquals(
            listOf(
                PageWord(ViewRect(72f, 75f, 130f, 97f), 0, 0, "Plain"),
                PageWord(ViewRect(140f, 75f, 200f, 97f), 0, 0, "Open"),
            ),
            CoreLines.words(text),
        )
    }

    @Test
    fun groupsSearchRectanglesByPlace() {
        val text = "0\t1.00\t2.00\t3.00\t4.00\n" +
            "1\t5.00\t6.00\t7.00\t8.00\n" +
            "1\t1.00\t9.00\t3.00\t11.00\n"

        assertEquals(
            listOf(
                SearchPlace(listOf(ViewRect(1f, 2f, 3f, 4f))),
                SearchPlace(listOf(ViewRect(5f, 6f, 7f, 8f), ViewRect(1f, 9f, 3f, 11f))),
            ),
            CoreLines.places(text),
        )
    }

    @Test
    fun leavesOutLinesThatDoNotFit() {
        assertEquals(emptyList<Bookmark>(), CoreLines.bookmarks("\nnot\ta bookmark\n"))
        assertEquals(emptyList<PageLink>(), CoreLines.links("1\t2\t3\t4\tmystery\t-\t-\tx\n"))
        assertEquals(emptyList<PageWord>(), CoreLines.words("a\tb\tc\td\t0\t0\tword\n"))
        assertEquals(emptyList<SearchPlace>(), CoreLines.places(""))
    }

    @Test
    fun aRectangleContainsItsEdges() {
        val area = ViewRect(10f, 20f, 30f, 40f)

        assertEquals(true, area.contains(10f, 20f))
        assertEquals(true, area.contains(30f, 40f))
        assertEquals(false, area.contains(31f, 30f))
        assertEquals(false, area.contains(20f, 19f))
    }
}
