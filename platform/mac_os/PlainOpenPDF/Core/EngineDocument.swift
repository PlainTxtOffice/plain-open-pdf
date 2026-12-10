import Foundation
import PlainOpenPDFBridge

/// A rectangle of a page's image, in pixels from its top left.
nonisolated struct PixelRegion: Equatable, Hashable, Sendable {
    var left: Int
    var top: Int
    var width: Int
    var height: Int
}

/// An open PDF in the engine. Calls on one document run one at a time and
/// block, so make them off the main actor. The document closes when the last
/// reference to it goes.
nonisolated final class EngineDocument: Sendable {
    private let handle: UInt64

    private init(handle: UInt64) {
        self.handle = handle
    }

    deinit {
        pop_document_close(handle)
    }

    /// Opens a PDF from its bytes.
    static func open(data: Data, password: String? = nil) throws -> EngineDocument {
        var handle: UInt64 = 0
        try EngineBridge.check { error in
            data.withUnsafeBytes { bytes in
                pop_document_open_data(
                    bytes.bindMemory(to: UInt8.self).baseAddress, data.count, password, &handle, error)
            }
        }
        return EngineDocument(handle: handle)
    }

    /// Creates a document without pages.
    static func makeEmpty() throws -> EngineDocument {
        var handle: UInt64 = 0
        try EngineBridge.check { error in pop_document_new(&handle, error) }
        return EngineDocument(handle: handle)
    }

    // MARK: Reading

    func summary() throws -> DocumentSummary {
        try EngineBridge.json(DocumentSummary.self) { out, error in pop_document_summary(handle, out, error) }
    }

    func pages() throws -> [PageInfo] {
        try EngineBridge.json([PageInfo].self) { out, error in pop_document_pages(handle, out, error) }
    }

    /// Every text entry of the information dictionary, by its key, such as
    /// "Title".
    func information() throws -> [String: String] {
        try EngineBridge.json([String: String].self) { out, error in
            pop_document_information(handle, out, error)
        }
    }

    func outline() throws -> [OutlineEntry] {
        try EngineBridge.json([OutlineEntry].self) { out, error in pop_document_outline(handle, out, error) }
    }

    func links(page: Int) throws -> [PageLink] {
        try EngineBridge.json([PageLink].self) { out, error in pop_page_links(handle, page, out, error) }
    }

    func namedDestination(_ name: String) throws -> NamedDestination? {
        try EngineBridge.json(NamedDestination?.self) { out, error in
            pop_document_named_destination(handle, name, out, error)
        }
    }

    func attachments() throws -> [Attachment] {
        try EngineBridge.json([Attachment].self) { out, error in
            pop_document_attachments(handle, out, error)
        }
    }

    func attachmentData(named name: String) throws -> Data? {
        var found: Int32 = 0
        let data = try EngineBridge.data { out, error in
            pop_document_attachment_data(handle, name, &found, out, error)
        }
        return found == 0 ? nil : data
    }

    func text(page: Int) throws -> String {
        try EngineBridge.text { out, error in pop_page_text(handle, page, out, error) }
    }

    func words(page: Int) throws -> [TextWord] {
        try EngineBridge.json([TextWord].self) { out, error in pop_page_words(handle, page, out, error) }
    }

    func spans(page: Int) throws -> [TextSpan] {
        try EngineBridge.json([TextSpan].self) { out, error in pop_page_spans(handle, page, out, error) }
    }

    /// The places text is found on a page, ignoring case: for each, a
    /// rectangle for every line it touches.
    func search(page: Int, for needle: String) throws -> [[PageRect]] {
        try EngineBridge.json([[PageRect]].self) { out, error in
            pop_page_search(handle, page, needle, out, error)
        }
    }

    /// Reads the words of a scanned page with the built-in OCR model.
    func recognize(page: Int, dpi: Double = 300) throws -> [TextWord] {
        try EngineBridge.json([TextWord].self) { out, error in
            pop_page_recognize(handle, page, dpi, out, error)
        }
    }

    func unreadableObjectCount() throws -> Int {
        var count = 0
        try EngineBridge.check { error in pop_document_unreadable_objects(handle, &count, error) }
        return count
    }

    /// Where the engine puts a point of a page on the displayed page.
    func displayPoint(page: Int, pageX: Double, pageY: Double) throws -> CGPoint {
        var shownX = 0.0
        var shownY = 0.0
        try EngineBridge.check { error in
            pop_page_to_view(handle, page, pageX, pageY, &shownX, &shownY, error)
        }
        return CGPoint(x: shownX, y: shownY)
    }

    // MARK: Rendering

    /// Gives the renderer a TrueType font for text whose own font cannot be
    /// drawn. Returns whether the font is usable.
    @discardableResult
    func setFallbackFont(_ font: Data) throws -> Bool {
        var usable: Int32 = 0
        try EngineBridge.check { error in
            font.withUnsafeBytes { bytes in
                pop_document_set_fallback_font(
                    handle, bytes.bindMemory(to: UInt8.self).baseAddress, font.count, &usable, error)
            }
        }
        return usable != 0
    }

    /// Renders a page at `scale` pixels per point: the whole page, or one
    /// rectangle of its image. A rectangle that reaches past the image is cut
    /// to it.
    func render(page: Int, scale: Double, region: PixelRegion? = nil) throws -> RenderedPixels {
        var width = 0
        var height = 0
        let data = try EngineBridge.data { out, error in
            pop_page_render(
                handle, page, scale, region?.left ?? 0, region?.top ?? 0, region?.width ?? 0,
                region?.height ?? 0, &width, &height, out, error)
        }
        return RenderedPixels(width: width, height: height, data: data)
    }

    // MARK: Changing

    func setInformation(_ key: String, to value: String?) throws {
        try EngineBridge.check { error in pop_document_set_information(handle, key, value, error) }
    }

    func xmpMetadata() throws -> String? {
        var found: Int32 = 0
        let text = try EngineBridge.text { out, error in
            pop_document_xmp_metadata(handle, &found, out, error)
        }
        return found == 0 ? nil : text
    }

    func setXMPMetadata(_ xmp: String?) throws {
        try EngineBridge.check { error in pop_document_set_xmp_metadata(handle, xmp, error) }
    }

    /// Replaces the outline; no entries removes it.
    func setOutline(_ entries: [OutlineEntry]) throws {
        try EngineBridge.check { error in pop_outline_begin(handle, error) }
        for entry in entries {
            let view = entry.view
            try EngineBridge.check { error in
                pop_outline_add(
                    handle, entry.level, entry.title, Int64(entry.page ?? -1), view?.fit,
                    view?.left ?? .nan, view?.top ?? .nan, view?.zoom ?? .nan, error)
            }
        }
        try EngineBridge.check { error in pop_outline_commit(handle, error) }
    }

    func addAttachment(named name: String, data: Data, fileName: String?, description: String?) throws {
        try EngineBridge.check { error in
            data.withUnsafeBytes { bytes in
                pop_document_add_attachment(
                    handle, name, bytes.bindMemory(to: UInt8.self).baseAddress, data.count, fileName,
                    description, error)
            }
        }
    }

    /// Removes an embedded file; returns whether there was one.
    @discardableResult
    func removeAttachment(named name: String) throws -> Bool {
        var removed: Int32 = 0
        try EngineBridge.check { error in pop_document_remove_attachment(handle, name, &removed, error) }
        return removed != 0
    }

    /// Sets a page's clockwise display rotation to a multiple of 90 degrees.
    func setRotation(page: Int, degrees: Int) throws {
        try EngineBridge.check { error in pop_page_set_rotation(handle, page, Int32(degrees), error) }
    }

    /// Inserts a blank page before `page`, or at the end when `page` is the
    /// page count.
    func insertBlankPage(at page: Int, width: Double, height: Double) throws {
        try EngineBridge.check { error in
            pop_document_insert_blank_page(handle, page, width, height, error)
        }
    }

    /// Keeps only the pages with the given indexes, in that order.
    func selectPages(_ indexes: [Int]) throws {
        try EngineBridge.check { error in
            indexes.withUnsafeBufferPointer { values in
                pop_document_select_pages(handle, values.baseAddress, values.count, error)
            }
        }
    }

    /// Joins the pages into one tall page, in order from top to bottom.
    /// With `trimmingBlankSpace`, the blank space above and below what each
    /// page shows is left out, as are pages that show nothing. A document
    /// too long for one page of 200 inches becomes several tall pages.
    func joinPages(trimmingBlankSpace: Bool, gap: Double = 12) throws -> JoinedPages {
        var counts = [Int](repeating: 0, count: 3)
        try EngineBridge.check { error in
            counts.withUnsafeMutableBufferPointer { values in
                pop_document_join_pages(handle, trimmingBlankSpace ? 1 : 0, gap, values.baseAddress, error)
            }
        }
        return JoinedPages(pages: counts[0], joined: counts[1], blankLeftOut: counts[2])
    }

    /// Removes what a page shows inside areas. With `removingAnnotations`,
    /// annotations that reach into an area go too, as redaction needs.
    func redact(
        page: Int, areas: [PageRect], fill: RGBColor?, removingAnnotations: Bool
    ) throws -> RedactionResult {
        let values = areas.flatMap { [$0.left, $0.bottom, $0.right, $0.top] }
        return try EngineBridge.json(RedactionResult.self) { out, error in
            values.withUnsafeBufferPointer { numbers in
                pop_page_redact(
                    handle, page, numbers.baseAddress, numbers.count, fill == nil ? 0 : 1, fill?.red ?? 0,
                    fill?.green ?? 0, fill?.blue ?? 0, removingAnnotations ? 1 : 0, out, error)
            }
        }
    }

    /// Shows text on a page in a standard font from the start of its first
    /// baseline; returns the width of its widest line.
    @discardableResult
    func insertText(
        _ text: String, page: Int, originX: Double, originY: Double, font: String = "Helvetica",
        size: Double = 11, color: RGBColor = .black
    ) throws -> Double {
        var width = 0.0
        try EngineBridge.check { error in
            pop_page_insert_text(
                handle, page, originX, originY, text, font, size, color.red, color.green, color.blue, &width,
                error)
        }
        return width
    }

    /// The width in points of text in a standard font at a size.
    static func textWidth(_ text: String, font: String, size: Double) throws -> Double {
        var width = 0.0
        try EngineBridge.check { error in pop_text_width(text, font, size, &width, error) }
        return width
    }

    // MARK: Saving

    /// The document with its changes, as the bytes of a new file. An
    /// encrypted document stays encrypted the way it was.
    func save() throws -> Data {
        try EngineBridge.data { out, error in pop_document_save(handle, out, error) }
    }

    func saveDecrypted() throws -> Data {
        try EngineBridge.data { out, error in pop_document_save_decrypted(handle, out, error) }
    }

    func saveEncrypted(
        userPassword: String, ownerPassword: String, permissions: DocumentPermissions
    ) throws -> Data {
        try EngineBridge.data { out, error in
            pop_document_save_encrypted(handle, userPassword, ownerPassword, permissions.bits, out, error)
        }
    }
}
