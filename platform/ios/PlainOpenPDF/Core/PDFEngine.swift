import CoreGraphics
import Foundation
import PlainOpenPDFCore

/// The width and height of a page as it is displayed, in points.
nonisolated struct PageSize: Equatable, Sendable {
    var width: Double
    var height: Double
}

/// A drawn page.
nonisolated struct PageImage: Sendable {
    var image: CGImage
    var width: Int
    var height: Int
}

/// Why a PDF did not open.
nonisolated enum OpenFailure: Error, Equatable, Sendable {
    /// The document is protected and no password was given.
    case passwordRequired
    /// The document is protected and the password is wrong.
    case wrongPassword
    /// The file could not be read.
    case cannotRead
    /// The file is not a PDF the engine can open.
    case invalid
}

/// What saving a PDF gave.
nonisolated enum SaveOutcome: Equatable, Sendable {
    /// The file was written. `leftOut` damaged parts of the original could
    /// not be read and are not in it.
    case saved(leftOut: Int)
    /// The file could not be written. The changes are still in the open document.
    case failed
}

/// A checked copy of a document, written for the user to place somewhere.
nonisolated struct SavedCopy: Equatable, Sendable {
    var url: URL
    var leftOut: Int
}

/// A copy of a document with its pages joined into one tall page, written
/// for the user to place somewhere.
nonisolated struct ContinuousCopy: Equatable, Sendable {
    var url: URL
    /// How many pages the copy has: one, or more for a very long document.
    var pages: Int
    /// How many of the document's pages were placed.
    var joined: Int
    /// How many pages were left out because they show nothing.
    var blankLeftOut: Int
}

/// An open PDF. Its functions run off the main actor.
nonisolated protocol PDFDocumentHandle: Sendable {
    /// The file's display name.
    var name: String { get }
    /// The size of every page, in document order.
    var pageSizes: [PageSize] { get }
    /// Draws a page at `scale` pixels for each point, or nil when it cannot be drawn.
    func render(page: Int, scale: Double) async -> PageImage?
    /// Reads the text on a page's image with the built-in OCR, or nil when it cannot.
    func recognize(page: Int) async -> String?
    /// The document's outline in reading order; empty when it has none.
    func bookmarks() async -> [Bookmark]
    /// The links on a page.
    func links(page: Int) async -> [PageLink]
    /// The words on a page, in the order the engine reads them.
    func words(page: Int) async -> [PageWord]
    /// The places `needle` is found on a page, ignoring case.
    func search(page: Int, for needle: String) async -> [SearchPlace]
    /// Reads a page's image with the built-in OCR and keeps its words, so
    /// that `words` and `search` include them. Returns how many words were
    /// read, or nil when it cannot.
    func recognizeWords(page: Int) async -> Int?
    /// Whether reading the page's image would add text: it has none and was not read.
    func needsRecognition(page: Int) async -> Bool
    /// The text of the run of text the selected areas cover most, to show
    /// where the user types its replacement; nil when they cover no text the
    /// page itself shows, such as text read from a scanned page.
    func selectedRunText(page: Int, areas: [ViewRect]) async -> String?
    /// Replaces the run of text the selected areas cover most with `text`,
    /// on its one line, made smaller when longer. The file changes only when
    /// it is saved. Returns whether it worked.
    func replaceText(page: Int, areas: [ViewRect], with text: String) async -> Bool
    /// The notes kept inside the PDF; empty when it has none.
    func notes() async -> String
    /// Puts `text` in the document as its notes. The file changes only when it is saved.
    func setNotes(_ text: String) async -> Bool
    /// Writes the document, with its changes, over the file it was opened from.
    func save() async -> SaveOutcome
    /// Writes a checked copy named `name` in the temporary folder, for Save As
    /// to move where the user chooses, or nil when it cannot be written.
    func writeCopy(named name: String) async -> SavedCopy?
    /// Writes a checked copy named `name` in the temporary folder with the
    /// pages joined into one tall page, leaving out blank space above and
    /// below each page when `trimmingBlankSpace`. The open document keeps
    /// its pages. Nil when it cannot be written.
    func writeContinuousCopy(named name: String, trimmingBlankSpace: Bool) async -> ContinuousCopy?
    /// Writes a copy for printing, without password protection, or nil when
    /// it cannot be written. Delete the file when printing is done.
    func printCopy() async -> URL?
}

/// Opens PDFs with the project's own engine.
nonisolated protocol PDFEngine: Sendable {
    /// Opens the PDF at `url`; `password` is nil for none.
    func open(url: URL, password: String?) async -> Result<any PDFDocumentHandle, OpenFailure>
}

/// `PDFEngine` backed by the Rust tablet core (`platform/tablet_core`). The
/// core reads the file itself, so a large PDF is held once, by the engine,
/// and never as `Data` in the app.
nonisolated struct NativePDFEngine: PDFEngine {
    @concurrent
    func open(url: URL, password: String?) async -> Result<any PDFDocumentHandle, OpenFailure> {
        // Text read from page images is kept in the cache, which the system may empty.
        if let caches = FileManager.default.urls(for: .cachesDirectory, in: .userDomainMask).first {
            pop_core_set_cache_folder(caches.appendingPathComponent("ocr", isDirectory: true).path)
        }
        // A file from the system picker is readable only inside this scope.
        // The core reads all of it while opening, so the scope can end here.
        let scoped = url.startAccessingSecurityScopedResource()
        defer {
            if scoped { url.stopAccessingSecurityScopedResource() }
        }
        var document: UInt64 = 0
        let code = pop_document_open_file(url.path, password, &document)
        switch code {
        case 0:
            break
        case POP_ERROR_PASSWORD_REQUIRED:
            return .failure(.passwordRequired)
        case POP_ERROR_WRONG_PASSWORD:
            return .failure(.wrongPassword)
        case POP_ERROR_FILE_UNREADABLE:
            return .failure(.cannotRead)
        default:
            return .failure(.invalid)
        }
        var buffer = PopBuffer(data: nil, length: 0)
        guard pop_document_page_sizes(document, &buffer) == 0 else {
            pop_document_close(document)
            return .failure(.invalid)
        }
        let numbers = CoreBytes.take(buffer).withUnsafeBytes { raw in
            Array(raw.bindMemory(to: Double.self))
        }
        let sizes = stride(from: 0, to: numbers.count - 1, by: 2).map { index in
            PageSize(width: numbers[index], height: numbers[index + 1])
        }
        let opened = NativePDFDocument(id: document, name: url.lastPathComponent, pageSizes: sizes, source: url)
        return .success(opened)
    }
}

/// Copies a buffer the core lent and gives it back.
nonisolated private enum CoreBytes {
    static func take(_ buffer: PopBuffer) -> Data {
        defer { pop_buffer_free(buffer) }
        guard let data = buffer.data, buffer.length > 0 else { return Data() }
        return Data(bytes: data, count: buffer.length)
    }
}

/// A document open in the tablet core, named by a number. The core frees it
/// when this object goes away.
nonisolated private final class NativePDFDocument: PDFDocumentHandle {
    let name: String
    let pageSizes: [PageSize]
    private let id: UInt64
    /// The file the document was opened from.
    private let source: URL

    init(id: UInt64, name: String, pageSizes: [PageSize], source: URL) {
        self.id = id
        self.name = name
        self.pageSizes = pageSizes
        self.source = source
    }

    deinit {
        pop_document_close(id)
    }

    @concurrent
    func render(page: Int, scale: Double) async -> PageImage? {
        var width: UInt32 = 0
        var height: UInt32 = 0
        var buffer = PopBuffer(data: nil, length: 0)
        guard
            let page = UInt32(exactly: page),
            pop_document_render_page(id, page, scale, &width, &height, &buffer) == 0
        else { return nil }
        let pixels = CoreBytes.take(buffer)
        // The core's pixels are red, green, blue, alpha; a page is opaque.
        guard
            let provider = CGDataProvider(data: pixels as CFData),
            let image = CGImage(
                width: Int(width),
                height: Int(height),
                bitsPerComponent: 8,
                bitsPerPixel: 32,
                bytesPerRow: Int(width) * 4,
                space: CGColorSpace(name: CGColorSpace.sRGB) ?? CGColorSpaceCreateDeviceRGB(),
                bitmapInfo: CGBitmapInfo(rawValue: CGImageAlphaInfo.noneSkipLast.rawValue),
                provider: provider,
                decode: nil,
                shouldInterpolate: true,
                intent: .defaultIntent
            )
        else { return nil }
        return PageImage(image: image, width: Int(width), height: Int(height))
    }

    @concurrent
    func recognize(page: Int) async -> String? {
        var buffer = PopBuffer(data: nil, length: 0)
        guard
            let page = UInt32(exactly: page),
            pop_document_recognize_page(id, page, &buffer) == 0
        else { return nil }
        return String(data: CoreBytes.take(buffer), encoding: .utf8)
    }

    @concurrent
    func bookmarks() async -> [Bookmark] {
        CoreLines.bookmarks(text { pop_document_outline(id, $0) })
    }

    @concurrent
    func links(page: Int) async -> [PageLink] {
        guard let page = UInt32(exactly: page) else { return [] }
        return CoreLines.links(text { pop_document_links(id, page, $0) })
    }

    @concurrent
    func words(page: Int) async -> [PageWord] {
        guard let page = UInt32(exactly: page) else { return [] }
        return CoreLines.words(text { pop_document_words(id, page, $0) })
    }

    @concurrent
    func search(page: Int, for needle: String) async -> [SearchPlace] {
        guard let page = UInt32(exactly: page) else { return [] }
        return CoreLines.places(text { pop_document_search(id, page, needle, $0) })
    }

    @concurrent
    func recognizeWords(page: Int) async -> Int? {
        var words: UInt32 = 0
        guard let page = UInt32(exactly: page), pop_document_recognize_words(id, page, &words) == 0
        else { return nil }
        return Int(words)
    }

    @concurrent
    func needsRecognition(page: Int) async -> Bool {
        guard let page = UInt32(exactly: page) else { return false }
        return pop_document_needs_recognition(id, page) == 1
    }

    @concurrent
    func selectedRunText(page: Int, areas: [ViewRect]) async -> String? {
        guard let page = UInt32(exactly: page), let count = UInt32(exactly: areas.count) else { return nil }
        let numbers = Self.numbers(of: areas)
        var buffer = PopBuffer(data: nil, length: 0)
        let code = numbers.withUnsafeBufferPointer { pointer in
            pop_document_selected_text_run(id, page, pointer.baseAddress, count, &buffer)
        }
        guard code == 0 else { return nil }
        return String(data: CoreBytes.take(buffer), encoding: .utf8)
    }

    @concurrent
    func replaceText(page: Int, areas: [ViewRect], with text: String) async -> Bool {
        guard let page = UInt32(exactly: page), let count = UInt32(exactly: areas.count) else { return false }
        let numbers = Self.numbers(of: areas)
        return numbers.withUnsafeBufferPointer { pointer in
            pop_document_replace_text(id, page, pointer.baseAddress, count, text)
        } == 0
    }

    /// Areas as the core takes them: left, top, right and bottom of each in turn.
    private static func numbers(of areas: [ViewRect]) -> [Double] {
        areas.flatMap { [$0.left, $0.top, $0.right, $0.bottom] }
    }

    @concurrent
    func notes() async -> String {
        text { pop_document_notes(id, $0) }
    }

    @concurrent
    func setNotes(_ text: String) async -> Bool {
        pop_document_set_notes(id, text) == 0
    }

    /// The core writes a new file and checks that it opens; only then does it
    /// take the original's place, in one step, so a failed save loses nothing.
    @concurrent
    func save() async -> SaveOutcome {
        guard let copy = await writeCopy(named: name) else { return .failed }
        let scoped = source.startAccessingSecurityScopedResource()
        defer {
            if scoped { source.stopAccessingSecurityScopedResource() }
        }
        do {
            _ = try FileManager.default.replaceItemAt(source, withItemAt: copy.url)
            return .saved(leftOut: copy.leftOut)
        } catch {
            try? FileManager.default.removeItem(at: copy.url)
            return .failed
        }
    }

    @concurrent
    func writeCopy(named name: String) async -> SavedCopy? {
        guard let folder = Self.temporaryFolder("save") else { return nil }
        let url = folder.appendingPathComponent(name)
        var leftOut: UInt32 = 0
        guard pop_document_save_file(id, url.path, &leftOut) == 0 else { return nil }
        return SavedCopy(url: url, leftOut: Int(leftOut))
    }

    @concurrent
    func writeContinuousCopy(named name: String, trimmingBlankSpace: Bool) async -> ContinuousCopy? {
        guard let folder = Self.temporaryFolder("continuous") else { return nil }
        let url = folder.appendingPathComponent(name)
        var counts: [UInt32] = [0, 0, 0]
        let code = counts.withUnsafeMutableBufferPointer { buffer in
            pop_document_save_continuous_file(id, url.path, trimmingBlankSpace ? 1 : 0, buffer.baseAddress)
        }
        guard code == 0 else {
            try? FileManager.default.removeItem(at: folder)
            return nil
        }
        return ContinuousCopy(url: url, pages: Int(counts[0]), joined: Int(counts[1]), blankLeftOut: Int(counts[2]))
    }

    @concurrent
    func printCopy() async -> URL? {
        guard let folder = Self.temporaryFolder("print") else { return nil }
        let url = folder.appendingPathComponent(name)
        return pop_document_print_file(id, url.path) == 0 ? url : nil
    }

    /// A new folder of its own in the temporary folder, so a file in it can keep its name.
    private static func temporaryFolder(_ purpose: String) -> URL? {
        let folder = FileManager.default.temporaryDirectory
            .appendingPathComponent("\(purpose)-\(UUID().uuidString)", isDirectory: true)
        do {
            try FileManager.default.createDirectory(at: folder, withIntermediateDirectories: true)
            return folder
        } catch {
            return nil
        }
    }

    /// The text a core function writes into a buffer, or nothing when it fails.
    private func text(_ call: (UnsafeMutablePointer<PopBuffer>) -> Int32) -> String {
        var buffer = PopBuffer(data: nil, length: 0)
        guard call(&buffer) == 0 else { return "" }
        return String(data: CoreBytes.take(buffer), encoding: .utf8) ?? ""
    }
}
