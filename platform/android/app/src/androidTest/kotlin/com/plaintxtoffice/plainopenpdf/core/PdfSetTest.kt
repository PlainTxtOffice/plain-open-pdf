package com.plaintxtoffice.plainopenpdf.core

import android.graphics.Bitmap
import android.net.Uri
import android.os.Debug
import android.util.Log
import androidx.core.graphics.createBitmap
import androidx.test.platform.app.InstrumentationRegistry
import java.io.File
import kotlin.time.measureTimedValue
import kotlinx.coroutines.Dispatchers
import kotlinx.coroutines.runBlocking
import org.junit.Assert.assertTrue
import org.junit.Assume.assumeTrue
import org.junit.Test

/**
 * Opens, draws and reads a set of real PDFs on the device and records how long each step
 * takes. The PDFs are not in the repository: push them to the app's `pdf-set` folder first,
 *
 *     adb push <folder>/. /sdcard/Android/data/com.plaintxtoffice.plainopenpdf/files/pdf-set/
 *
 * and read the results from `results.tsv` in that folder or from the log tag `PdfSet`. Each
 * file's first page is saved as a PNG in `pages`, to compare with the iPad's by eye.
 * Without any PDF there the test is skipped.
 */
class PdfSetTest {
    @Test
    fun opensDrawsAndReadsEveryPdfInTheSet() {
        val context = InstrumentationRegistry.getInstrumentation().targetContext
        val folder = context.getExternalFilesDir("pdf-set")
        val files = folder?.listFiles { file -> file.extension.equals("pdf", ignoreCase = true) }
            ?.sortedBy { it.name }
            .orEmpty()
        assumeTrue("no PDFs in $folder", files.isNotEmpty())
        val engine = NativePdfEngine(context, Dispatchers.Default)
        val lines = mutableListOf(
            "file\tMB\tpages\topen ms\tnative MB\tpage\tdraw ms\tpixels\tOCR ms\tOCR characters",
        )
        var failures = 0

        for (file in files) {
            val megabytes = file.length() / 1_000_000
            val (result, opening) = measureTimedValue {
                runBlocking { engine.open(Uri.fromFile(file).toString(), null) }
            }
            if (result !is OpenResult.Opened) {
                failures++
                lines += "${file.name}\t$megabytes\t\t\t\t\t$result"
                continue
            }
            val document = result.document
            val native = Debug.getNativeHeapAllocatedSize() / 1_000_000
            val last = document.pageSizes.lastIndex
            for (page in listOf(0, last / 2, last).distinct()) {
                val (image, drawing) = measureTimedValue {
                    runBlocking { document.render(page, RENDER_SCALE) }
                }
                val (text, reading) = measureTimedValue {
                    runBlocking { document.recognize(page) }
                }
                if (image == null) failures++
                if (page == 0 && image != null) savePng(image, File(folder, "pages"), file)
                lines += listOf(
                    file.name,
                    megabytes,
                    document.pageSizes.size,
                    opening.inWholeMilliseconds,
                    native,
                    page + 1,
                    if (image == null) "failed" else drawing.inWholeMilliseconds,
                    image?.let { "${it.width}x${it.height}" }.orEmpty(),
                    if (text == null) "failed" else reading.inWholeMilliseconds,
                    text?.length ?: "",
                ).joinToString("\t")
            }
            document.close()
        }

        lines.forEach { Log.i("PdfSet", it) }
        File(folder, "results.tsv").writeText(lines.joinToString("\n", postfix = "\n"))
        assertTrue("$failures pages or files failed; see results.tsv", failures == 0)
    }

    private fun savePng(image: PageImage, pages: File, source: File) {
        pages.mkdirs()
        val bitmap = createBitmap(image.width, image.height)
        bitmap.copyPixelsFromBuffer(image.rgba.duplicate())
        File(pages, "${source.nameWithoutExtension}.png").outputStream().use { stream ->
            bitmap.compress(Bitmap.CompressFormat.PNG, 100, stream)
        }
    }

    private companion object {
        /** The scale the viewer draws at. */
        const val RENDER_SCALE = 2.0
    }
}
