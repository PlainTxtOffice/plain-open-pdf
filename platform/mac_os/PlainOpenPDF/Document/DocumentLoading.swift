import Foundation

/// A PDF that has been opened, with the facts read once at opening.
nonisolated struct LoadedDocument: Sendable {
    var document: EngineDocument
    var summary: DocumentSummary
    var pages: [PageInfo]
    var outline: [OutlineEntry]
    /// A digest of the file's bytes, which names its saved text recognition.
    var fingerprint: String
    /// Text recognized on earlier runs, by page.
    var recognized: [Int: [TextWord]]
    /// The notes kept inside the PDF; empty when it has none.
    var notes: String
}

/// Opens PDF files. A protocol stands in front of the engine so tests and
/// previews can replace it.
nonisolated protocol DocumentLoading: Sendable {
    func load(url: URL, password: String?) async throws -> LoadedDocument
}

/// Opens PDF files with the project's own engine.
nonisolated struct EngineDocumentLoader: DocumentLoading {
    @concurrent
    func load(url: URL, password: String?) async throws -> LoadedDocument {
        // A file the system handed the app outside an open panel needs its
        // access switched on while it is read.
        let scoped = url.startAccessingSecurityScopedResource()
        defer {
            if scoped { url.stopAccessingSecurityScopedResource() }
        }
        let data = try Data(contentsOf: url, options: .mappedIfSafe)
        let document = try EngineDocument.open(data: data, password: password)
        let fingerprint = RecognizedTextStore.fingerprint(of: data)
        if let font = FallbackFont.data {
            _ = try? document.setFallbackFont(font)
        }
        return LoadedDocument(
            document: document,
            summary: try document.summary(),
            pages: try document.pages(),
            // A damaged outline must not keep the document from opening.
            outline: (try? document.outline()) ?? [],
            fingerprint: fingerprint,
            recognized: RecognizedTextStore().load(fingerprint: fingerprint),
            notes: DocumentNotes.read(from: document)
        )
    }
}

/// The font that draws text whose own font is not embedded in the PDF: a
/// system font, so the app bundles none.
nonisolated enum FallbackFont {
    static let data: Data? = {
        let supplemental = ["Arial.ttf", "Arial Unicode.ttf"].map { "/System/Library/Fonts/Supplemental/" + $0 }
        let candidates = supplemental + ["/System/Library/Fonts/Geneva.ttf"]
        for path in candidates {
            if let data = try? Data(contentsOf: URL(fileURLWithPath: path), options: .mappedIfSafe) {
                return data
            }
        }
        return nil
    }()
}
