package com.plaintxtoffice.plainopenpdf.feature.reader

import com.plaintxtoffice.plainopenpdf.core.PageWord
import com.plaintxtoffice.plainopenpdf.core.ViewRect
import org.junit.Assert.assertEquals
import org.junit.Assert.assertNull
import org.junit.Test

class SelectingTest {
    private val words = listOf(
        PageWord(ViewRect(72f, 100f, 100f, 112f), 0, 0, "Total"),
        PageWord(ViewRect(104f, 100f, 130f, 112f), 0, 0, "sales"),
        PageWord(ViewRect(72f, 120f, 96f, 132f), 0, 1, "rose"),
        PageWord(ViewRect(72f, 200f, 120f, 212f), 1, 0, "Outlook"),
    )

    @Test
    fun findsTheWordThatHoldsThePoint() {
        assertEquals(1, Selecting.wordAt(words, 110f, 105f))
    }

    @Test
    fun findsTheNearestWordWithinReach() {
        assertEquals(2, Selecting.wordAt(words, 100f, 140f))
        assertNull(Selecting.wordAt(words, 400f, 400f))
        assertNull(Selecting.wordAt(emptyList(), 80f, 105f))
    }

    @Test
    fun joinsWordsWithSpacesAndLinesWithLineBreaks() {
        assertEquals("Total sales\nrose\nOutlook", Selecting.text(words))
    }

    @Test
    fun selectsFromOneWordToAnotherInEitherDirection() {
        val forward = Selecting.selection(page = 4, words, from = 1, to = 2)
        val backward = Selecting.selection(page = 4, words, from = 2, to = 1)

        assertEquals("sales\nrose", forward?.text)
        assertEquals(forward, backward)
        assertEquals(4, forward?.page)
        assertEquals(listOf(words[1].area, words[2].area), forward?.areas)
        assertNull(Selecting.selection(page = 4, words, from = 0, to = 9))
    }
}
