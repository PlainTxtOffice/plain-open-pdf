package com.plaintxtoffice.plainopenpdf.core

import android.content.Context
import android.provider.OpenableColumns
import androidx.core.net.toUri
import dagger.hilt.android.qualifiers.ApplicationContext
import java.io.File
import java.io.IOException
import java.nio.ByteBuffer
import javax.inject.Inject
import javax.inject.Singleton
import kotlinx.coroutines.CoroutineDispatcher
import kotlinx.coroutines.withContext

/** The width and height of a page as it is displayed, in points. */
data class PageSize(val width: Double, val height: Double)

/**
 * A drawn page: [width] by [height] pixels in [rgba], four bytes each, red, green, blue and
 * alpha, row by row from the top.
 */
class PageImage(val width: Int, val height: Int, val rgba: ByteBuffer)

/** What opening a PDF gave. */
sealed interface OpenResult {
    /** The document is open; close it when done. */
    data class Opened(val document: PdfDocument) : OpenResult

    /** The document is protected and no password was given. */
    data object PasswordRequired : OpenResult

    /** The document is protected and the password is wrong. */
    data object WrongPassword : OpenResult

    /** The file could not be read. */
    data object CannotRead : OpenResult

    /** The file is not a PDF the engine can open. */
    data object Invalid : OpenResult
}

/** What saving a PDF gave. */
sealed interface SaveResult {
    /**
     * The file was written. [leftOut] damaged parts of the original could not be read and
     * are not in it. [name] is the name of the file written.
     */
    data class Saved(val leftOut: Int, val name: String) : SaveResult

    /** The file could not be written. The changes are still in the open document. */
    data object Failed : SaveResult
}

/** An open PDF. Its functions suspend and run off the main thread. */
interface PdfDocument {
    /** The file's display name. */
    val name: String

    /** The size of every page, in document order. */
    val pageSizes: List<PageSize>

    /** Draws a page at [scale] pixels for each point, or null when it cannot be drawn. */
    suspend fun render(page: Int, scale: Double): PageImage?

    /** Reads the text on a page's image with the built-in OCR, or null when it cannot. */
    suspend fun recognize(page: Int): String?

    /** The document's outline in reading order; empty when it has none. */
    suspend fun bookmarks(): List<Bookmark>

    /** The links on a page. */
    suspend fun links(page: Int): List<PageLink>

    /** The words on a page, in the order the engine reads them. */
    suspend fun words(page: Int): List<PageWord>

    /** The places [needle] is found on a page, ignoring case. */
    suspend fun search(page: Int, needle: String): List<SearchPlace>

    /**
     * Reads a page's image with the built-in OCR and keeps its words, so that [words] and
     * [search] include them. Returns how many words were read, or null when it cannot.
     */
    suspend fun recognizeWords(page: Int): Int?

    /** Whether reading the page's image would add text: it has none and was not read. */
    suspend fun needsRecognition(page: Int): Boolean

    /**
     * The text of the run of text the selected [areas] cover most, to show where the user
     * types its replacement; null when they cover no text the page itself shows, such as
     * text read from a scanned page.
     */
    suspend fun selectedRunText(page: Int, areas: List<ViewRect>): String?

    /**
     * Replaces the run of text the selected [areas] cover most with [text], on its one line,
     * made smaller when longer. The file changes only when it is saved. Returns whether it
     * worked.
     */
    suspend fun replaceText(page: Int, areas: List<ViewRect>, text: String): Boolean

    /** The notes kept inside the PDF; empty when it has none. */
    suspend fun notes(): String

    /** Puts [text] in the document as its notes. The file changes only when it is saved. */
    suspend fun setNotes(text: String): Boolean

    /**
     * Writes the document, with its changes, to the file at [address], or over the file it
     * was opened from when [address] is null.
     */
    suspend fun save(address: String?): SaveResult

    /**
     * Writes a copy with the pages joined into one tall page to the file at [address],
     * leaving out blank space above and below each page when [trimBlankSpace]. The open
     * document keeps its pages.
     */
    suspend fun saveContinuousCopy(address: String, trimBlankSpace: Boolean): SaveResult

    /**
     * Writes a copy for printing, without password protection, and returns its path, or
     * null when it cannot be written. Delete the file when printing is done.
     */
    suspend fun printCopy(): String?

    /** Frees the document. */
    fun close()
}

/** Opens PDFs with the project's own engine. */
interface PdfEngine {
    /**
     * Opens the PDF at [address], a content or file URI as text; [password] is null for none.
     */
    suspend fun open(address: String, password: String?): OpenResult
}

// The numbers of the core's errors; see `CoreError::code` in tablet_core.
private const val ERROR_PASSWORD_REQUIRED = 3L
private const val ERROR_WRONG_PASSWORD = 4L
private const val ERROR_FILE_UNREADABLE = 8L

/**
 * [PdfEngine] backed by the Rust tablet core. The core reads the file through a file
 * descriptor, so a large PDF is held once, by the engine, and never in a Java array.
 */
@Singleton
class NativePdfEngine @Inject constructor(
    @param:ApplicationContext private val context: Context,
    @param:CoreDispatcher private val dispatcher: CoroutineDispatcher,
) : PdfEngine {
    private val cacheFolder: Unit by lazy {
        NativeCore.setCacheFolder(File(context.cacheDir, "ocr").path)
    }

    override suspend fun open(address: String, password: String?): OpenResult =
        withContext(dispatcher) {
            val uri = address.toUri()
            val resolver = context.contentResolver
            try {
                // Text read from page images is kept in the cache, which the system may empty.
                cacheFolder
                val handle = resolver.openFileDescriptor(uri, "r")?.use { descriptor ->
                    NativeCore.openDescriptor(descriptor.fd, password)
                } ?: return@withContext OpenResult.CannotRead
                when {
                    handle > 0 -> {
                        val name = resolver
                            .query(uri, arrayOf(OpenableColumns.DISPLAY_NAME), null, null, null)
                            ?.use { if (it.moveToFirst()) it.getString(0) else null }
                        opened(handle, name ?: uri.lastPathSegment.orEmpty(), address)
                    }

                    -handle == ERROR_PASSWORD_REQUIRED -> OpenResult.PasswordRequired

                    -handle == ERROR_WRONG_PASSWORD -> OpenResult.WrongPassword

                    -handle == ERROR_FILE_UNREADABLE -> OpenResult.CannotRead

                    else -> OpenResult.Invalid
                }
            } catch (_: IOException) {
                OpenResult.CannotRead
            } catch (_: SecurityException) {
                // Access to the file was withdrawn after it was chosen.
                OpenResult.CannotRead
            } catch (_: UnsatisfiedLinkError) {
                // The library is missing from this build.
                OpenResult.Invalid
            }
        }

    private fun opened(handle: Long, name: String, address: String): OpenResult {
        val numbers = NativeCore.pageSizes(handle)
        if (numbers == null) {
            NativeCore.close(handle)
            return OpenResult.Invalid
        }
        val sizes = List(numbers.size / 2) { PageSize(numbers[it * 2], numbers[it * 2 + 1]) }
        val source = NativePdfDocument.Source(context, address)
        return OpenResult.Opened(NativePdfDocument(handle, name, sizes, dispatcher, source))
    }
}

private class NativePdfDocument(
    private val handle: Long,
    override val name: String,
    override val pageSizes: List<PageSize>,
    private val dispatcher: CoroutineDispatcher,
    private val source: Source,
) : PdfDocument {
    /** Where the document came from, and the means to write files. */
    class Source(val context: Context, val address: String)

    override suspend fun render(page: Int, scale: Double): PageImage? = withContext(dispatcher) {
        val bytes = NativeCore.renderPage(handle, page, scale) ?: return@withContext null
        val buffer = ByteBuffer.wrap(bytes)
        val width = buffer.getInt()
        val height = buffer.getInt()
        PageImage(width, height, buffer.slice())
    }

    override suspend fun recognize(page: Int): String? = withContext(dispatcher) {
        NativeCore.recognizePage(handle, page)
    }

    override suspend fun bookmarks(): List<Bookmark> = withContext(dispatcher) {
        CoreLines.bookmarks(NativeCore.outline(handle).orEmpty())
    }

    override suspend fun links(page: Int): List<PageLink> = withContext(dispatcher) {
        CoreLines.links(NativeCore.links(handle, page).orEmpty())
    }

    override suspend fun words(page: Int): List<PageWord> = withContext(dispatcher) {
        CoreLines.words(NativeCore.words(handle, page).orEmpty())
    }

    override suspend fun search(page: Int, needle: String): List<SearchPlace> =
        withContext(dispatcher) {
            CoreLines.places(NativeCore.search(handle, page, needle).orEmpty())
        }

    override suspend fun recognizeWords(page: Int): Int? = withContext(dispatcher) {
        NativeCore.recognizeWords(handle, page).takeIf { it >= 0 }
    }

    override suspend fun needsRecognition(page: Int): Boolean = withContext(dispatcher) {
        NativeCore.needsRecognition(handle, page)
    }

    override suspend fun selectedRunText(page: Int, areas: List<ViewRect>): String? =
        withContext(dispatcher) {
            NativeCore.selectedTextRun(handle, page, numbers(areas))
        }

    override suspend fun replaceText(page: Int, areas: List<ViewRect>, text: String): Boolean =
        withContext(dispatcher) {
            NativeCore.replaceText(handle, page, numbers(areas), text) == 0
        }

    /** Areas as the core takes them: left, top, right and bottom of each in turn. */
    private fun numbers(areas: List<ViewRect>): DoubleArray = areas
        .flatMap { listOf(it.left, it.top, it.right, it.bottom) }
        .map(Float::toDouble)
        .toDoubleArray()

    override suspend fun notes(): String = withContext(dispatcher) {
        NativeCore.notes(handle).orEmpty()
    }

    override suspend fun setNotes(text: String): Boolean = withContext(dispatcher) {
        NativeCore.setNotes(handle, text)
    }

    /**
     * The core writes a new file in the app's cache and checks that it opens; only then is it
     * copied over the destination. A destination reached through a content URI cannot be
     * replaced in one step, so if that copy fails the destination may be incomplete; the
     * open document still holds everything, to save again or elsewhere.
     */
    override suspend fun save(address: String?): SaveResult = withContext(dispatcher) {
        val written = File(source.context.cacheDir, "save-$handle.pdf")
        try {
            val leftOut = NativeCore.saveToFile(handle, written.path)
            if (leftOut < 0) return@withContext SaveResult.Failed
            val uri = (address ?: source.address).toUri()
            val resolver = source.context.contentResolver
            val output = resolver.openOutputStream(uri, "wt")
                ?: return@withContext SaveResult.Failed
            output.use { written.inputStream().use { input -> input.copyTo(it) } }
            val name = resolver
                .query(uri, arrayOf(OpenableColumns.DISPLAY_NAME), null, null, null)
                ?.use { if (it.moveToFirst()) it.getString(0) else null }
            SaveResult.Saved(leftOut, name ?: uri.lastPathSegment.orEmpty())
        } catch (_: IOException) {
            SaveResult.Failed
        } catch (_: SecurityException) {
            // The file was opened for reading only; Save As writes elsewhere.
            SaveResult.Failed
        } finally {
            written.delete()
        }
    }

    /** As [save]: the core writes and checks the copy in the app's cache, then it is copied. */
    override suspend fun saveContinuousCopy(address: String, trimBlankSpace: Boolean): SaveResult =
        withContext(dispatcher) {
            val written = File(source.context.cacheDir, "continuous-$handle.pdf")
            try {
                NativeCore.saveContinuousToFile(handle, written.path, trimBlankSpace)
                    ?: return@withContext SaveResult.Failed
                val uri = address.toUri()
                val resolver = source.context.contentResolver
                val output = resolver.openOutputStream(uri, "wt")
                    ?: return@withContext SaveResult.Failed
                output.use { written.inputStream().use { input -> input.copyTo(it) } }
                val name = resolver
                    .query(uri, arrayOf(OpenableColumns.DISPLAY_NAME), null, null, null)
                    ?.use { if (it.moveToFirst()) it.getString(0) else null }
                SaveResult.Saved(0, name ?: uri.lastPathSegment.orEmpty())
            } catch (_: IOException) {
                SaveResult.Failed
            } catch (_: SecurityException) {
                SaveResult.Failed
            } finally {
                written.delete()
            }
        }

    override suspend fun printCopy(): String? = withContext(dispatcher) {
        val folder = File(source.context.cacheDir, "print").apply { mkdirs() }
        val copy = File(folder, "print-$handle.pdf")
        if (NativeCore.printToFile(handle, copy.path)) copy.path else null
    }

    override fun close() = NativeCore.close(handle)
}
