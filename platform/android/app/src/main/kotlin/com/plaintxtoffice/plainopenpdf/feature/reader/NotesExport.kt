package com.plaintxtoffice.plainopenpdf.feature.reader

import android.content.ContentResolver
import android.net.Uri
import java.io.IOException

/** The kind of file Export Notes writes. */
const val NOTES_FILE_TYPE = "text/plain"

/**
 * Writes [notes] as UTF-8 text to the file at [uri], replacing what it held. Returns whether it
 * worked. Call it off the main thread.
 */
fun writeNotes(resolver: ContentResolver, uri: Uri, notes: String): Boolean = try {
    val stream = resolver.openOutputStream(uri, "wt")
    stream?.use { it.write(notes.toByteArray(Charsets.UTF_8)) }
    stream != null
} catch (_: IOException) {
    false
} catch (_: SecurityException) {
    false
}
