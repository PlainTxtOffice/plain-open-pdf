package com.plaintxtoffice.plainopenpdf.core

/**
 * The tablet core, the Rust library shared with the iPad app
 * (`platform/tablet_core`). Its functions are in `ffi_jni/src/lib.rs`; change
 * both together. Reach it only through [EngineInfo], [PdfEngine] and the
 * other types in this package.
 */
internal object NativeCore {
    init {
        System.loadLibrary("plain_open_pdf_core")
    }

    /** The core's version, such as `0.1.0`, or null when it cannot be given. */
    external fun version(): String?

    /** The licence notices of everything built into the library, or null. */
    external fun notices(): String?

    /** Whether the PDF and OCR engines work in this build. */
    external fun selfCheck(): Boolean

    /** Opens a PDF. Returns its number, which is positive, or an error number made negative. */
    external fun open(bytes: ByteArray, password: String?): Long

    /**
     * Opens the PDF behind an open file descriptor, which the caller keeps and closes. The
     * core reads the file itself. Returns as [open] does.
     */
    external fun openDescriptor(descriptor: Int, password: String?): Long

    /** Forgets a document. */
    external fun close(handle: Long)

    /** Two numbers a page, width then height in points, or null for an unknown document. */
    external fun pageSizes(handle: Long): DoubleArray?

    /**
     * Draws a page: the width and height as two big-endian 32-bit numbers, then red, green,
     * blue and alpha bytes, row by row from the top. Null when the page cannot be drawn.
     */
    external fun renderPage(handle: Long, page: Int, scale: Double): ByteArray?

    /** Reads the text on a page's image, or null when the page cannot be read. */
    external fun recognizePage(handle: Long, page: Int): String?

    /** The outline as lines for [CoreLines.bookmarks], or null for an unknown document. */
    external fun outline(handle: Long): String?

    /** A page's links as lines for [CoreLines.links], or null when it cannot be read. */
    external fun links(handle: Long, page: Int): String?

    /** A page's words as lines for [CoreLines.words], or null when it cannot be read. */
    external fun words(handle: Long, page: Int): String?

    /** Where [needle] is found on a page, as lines for [CoreLines.places], or null. */
    external fun search(handle: Long, page: Int, needle: String): String?

    /** Tells the core where to keep what it reads from page images: the cache folder. */
    external fun setCacheFolder(folder: String)

    /**
     * Reads a page's image with the OCR model and keeps its words, so that [words] and
     * [search] include them. Returns how many words were read, or -1 when it cannot.
     */
    external fun recognizeWords(handle: Long, page: Int): Int

    /** Whether reading the page's image would add text: it has none and was not read. */
    external fun needsRecognition(handle: Long, page: Int): Boolean

    /**
     * The text of the run of text the selected [areas] cover most, four numbers a rectangle
     * (left, top, right, bottom in points from the shown page's top left); null when they
     * cover no text the page itself shows.
     */
    external fun selectedTextRun(handle: Long, page: Int, areas: DoubleArray): String?

    /**
     * Replaces the run of text the selected [areas] cover most with [text]; empty text
     * removes it. Returns 0 when it worked, or the core's error number.
     */
    external fun replaceText(handle: Long, page: Int, areas: DoubleArray, text: String): Int

    /** The notes kept inside the document, or null for an unknown document. */
    external fun notes(handle: Long): String?

    /** Puts [text] in the document as its notes; empty text removes them. */
    external fun setNotes(handle: Long, text: String): Boolean

    /**
     * Writes the document, with its changes, to a new file at [path] and checks that it
     * opens. Returns how many damaged parts were left out, or -1 when it could not be written.
     */
    external fun saveToFile(handle: Long, path: String): Int

    /**
     * Writes a copy to a new file at [path] with the pages joined into one tall page and checks
     * that it opens; [trimBlankSpace] leaves out blank space above and below each page, and
     * blank pages. The open document keeps its pages. Returns the copy's pages, the pages
     * placed, and the blank pages left out, or null when it could not be written.
     */
    external fun saveContinuousToFile(
        handle: Long,
        path: String,
        trimBlankSpace: Boolean,
    ): IntArray?

    /** Writes a copy for printing, without password protection, to a file at [path]. */
    external fun printToFile(handle: Long, path: String): Boolean
}
