package com.plaintxtoffice.plainopenpdf.core

import android.net.Uri
import androidx.test.platform.app.InstrumentationRegistry
import kotlinx.coroutines.Dispatchers
import kotlinx.coroutines.runBlocking
import org.junit.Assert.assertEquals
import org.junit.Assert.assertTrue
import org.junit.Assume.assumeTrue
import org.junit.Test

/**
 * Checks on a device that a scanned page, a picture of text without text of its own,
 * becomes searchable and selectable once it is read. The scan is not in the repository:
 * push a PDF made of page images to the app's `scans` folder first,
 *
 *     adb push <scan>.pdf /sdcard/Android/data/com.plaintxtoffice.plainopenpdf/files/scans/
 *
 * Without one the test is skipped. The word searched for is "the".
 */
class ScannedPageTest {
    @Test
    fun aScannedPageIsSearchableAfterItIsRead() = runBlocking {
        val context = InstrumentationRegistry.getInstrumentation().targetContext
        val scan = context.getExternalFilesDir("scans")
            ?.listFiles { file -> file.extension.equals("pdf", ignoreCase = true) }
            ?.minByOrNull { it.name }
        assumeTrue("no scanned PDF in the scans folder", scan != null)
        val engine = NativePdfEngine(context, Dispatchers.Default)
        val opened = engine.open(Uri.fromFile(scan).toString(), null)
        assertTrue("the scan did not open: $opened", opened is OpenResult.Opened)
        val document = (opened as OpenResult.Opened).document

        assertEquals(emptyList<PageWord>(), document.words(0))
        assertEquals(emptyList<SearchPlace>(), document.search(0, WORD))
        assertTrue(document.needsRecognition(0))

        val read = document.recognizeWords(0)

        assertTrue("read $read words", read != null && read > 50)
        assertTrue(document.words(0).size > 50)
        assertTrue(document.search(0, WORD).isNotEmpty())
        assertTrue(!document.needsRecognition(0))
        document.close()

        // Opened again, the file has its read text without being read again.
        val again = (engine.open(Uri.fromFile(scan).toString(), null) as OpenResult.Opened).document
        assertTrue(again.search(0, WORD).isNotEmpty())
        again.close()
    }

    private companion object {
        const val WORD = "the"
    }
}
