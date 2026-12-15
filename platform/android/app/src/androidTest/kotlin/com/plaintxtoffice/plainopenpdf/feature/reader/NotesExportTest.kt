package com.plaintxtoffice.plainopenpdf.feature.reader

import android.net.Uri
import androidx.test.platform.app.InstrumentationRegistry
import java.io.File
import org.junit.After
import org.junit.Assert.assertEquals
import org.junit.Assert.assertFalse
import org.junit.Assert.assertTrue
import org.junit.Test

/** Checks on a device that Export Notes writes the notes as a UTF-8 text file. */
class NotesExportTest {
    private val context = InstrumentationRegistry.getInstrumentation().targetContext
    private val file = File(context.cacheDir, "notes-export-test.txt")

    @After
    fun tearDown() {
        file.delete()
    }

    @Test
    fun writesTheNotesAsUtf8Text() {
        val notes = "Café – page 3\nSecond line"

        assertTrue(writeNotes(context.contentResolver, Uri.fromFile(file), notes))

        assertEquals(notes, file.readText(Charsets.UTF_8))
    }

    @Test
    fun replacesWhatTheFileHeld() {
        file.writeText("an older, much longer export of the notes")

        assertTrue(writeNotes(context.contentResolver, Uri.fromFile(file), "short"))

        assertEquals("short", file.readText(Charsets.UTF_8))
    }

    @Test
    fun reportsAFileThatCannotBeWritten() {
        val missing = Uri.fromFile(File(context.cacheDir, "no-such-folder/notes.txt"))

        assertFalse(writeNotes(context.contentResolver, missing, "notes"))
    }
}
