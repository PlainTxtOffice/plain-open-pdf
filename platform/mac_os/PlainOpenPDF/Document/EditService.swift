import Foundation

/// The notes a PDF carries as an embedded text file, the same way the
/// Windows app keeps them, so a file moves between the two.
nonisolated enum DocumentNotes {
    static let attachmentName = "notes.txt"
    /// The name earlier versions used; read, and removed on the next save.
    static let legacyAttachmentName = "notes.md"
    /// Kept as written by every version, so existing files stay recognizable.
    static let attachmentDescription = "Plain Open PDF document notes"

    static func read(from document: EngineDocument) -> String {
        for name in [attachmentName, legacyAttachmentName] {
            if let data = try? document.attachmentData(named: name), let text = String(bytes: data, encoding: .utf8) {
                return text
            }
        }
        return ""
    }

    /// Puts the notes into the document before it is saved.
    static func write(_ text: String, to document: EngineDocument) throws {
        try document.removeAttachment(named: legacyAttachmentName)
        if text.isEmpty {
            try document.removeAttachment(named: attachmentName)
        } else {
            try document.addAttachment(
                named: attachmentName, data: Data(text.utf8), fileName: attachmentName,
                description: attachmentDescription)
        }
    }
}

/// What a save wrote.
nonisolated struct SaveOutcome: Sendable {
    /// Damaged objects the engine could not read, which the saved file lacks.
    var objectsLeftOut: Int
    var fingerprint: String
}

/// Changes and saves a document off the main actor.
nonisolated enum EditService {
    static let minimumReplacementSize = 4.0
    static let replacementSizeStep = 0.5

    @concurrent
    static func rotateClockwise(document: EngineDocument, page: Int) async throws -> [PageInfo] {
        let pages = try document.pages()
        guard pages.indices.contains(page) else { return pages }
        try document.setRotation(page: page, degrees: (pages[page].rotation + 90) % 360)
        return try document.pages()
    }

    @concurrent
    static func insertBlankPage(document: EngineDocument, at page: Int, size: CGSize) async throws -> [PageInfo] {
        try document.insertBlankPage(at: page, width: size.width, height: size.height)
        return try document.pages()
    }

    /// Keeps the pages with the given indexes, in that order.
    @concurrent
    static func selectPages(document: EngineDocument, order: [Int]) async throws -> [PageInfo] {
        try document.selectPages(order)
        return try document.pages()
    }

    /// Removes what a page shows inside areas, with the annotations that
    /// reach into them, and paints the areas white.
    @concurrent
    static func redact(document: EngineDocument, page: Int, areas: [PageRect]) async throws -> RedactionResult {
        try document.redact(page: page, areas: areas, fill: .white, removingAnnotations: true)
    }

    @concurrent
    static func spans(document: EngineDocument, page: Int) async -> [TextSpan] {
        (try? document.spans(page: page)) ?? []
    }

    /// Erases a run of text and draws `text` on its baseline. It stays on
    /// one line, because a PDF has no reflow: longer text shrinks to fit the
    /// run's width, down to a floor, and may run on if it still does not fit.
    @concurrent
    static func replace(document: EngineDocument, page: Int, span: TextSpan, with text: String) async throws {
        // Annotations stay: a replaced line under a link keeps its link.
        _ = try document.redact(page: page, areas: [span.bounds], fill: .white, removingAnnotations: false)
        guard !text.isEmpty else { return }
        let font = standardFont(for: span.font)
        var size = span.size
        let available = span.bounds.width
        while size > minimumReplacementSize, try EngineDocument.textWidth(text, font: font, size: size) > available {
            size -= replacementSizeStep
        }
        let parts = span.color.map { Double($0) / 255 }
        let color = parts.count == 3 ? RGBColor(red: parts[0], green: parts[1], blue: parts[2]) : .black
        try document.insertText(
            text, page: page, originX: span.originX, originY: span.originY, font: font, size: size, color: color)
    }

    /// A standard font that can show any replacement text, close to a run's
    /// own font.
    static func standardFont(for name: String) -> String {
        let base = (name.split(separator: "+").last.map(String.init) ?? name).lowercased()
        let known = ["tiro": "Times-Roman", "times": "Times-Roman", "cour": "Courier", "symb": "Symbol"]
        if base.hasPrefix("zadb") { return "ZapfDingbats" }
        return known.first { base.hasPrefix($0.key) }?.value ?? "Helvetica"
    }

    @concurrent
    static func setOutline(document: EngineDocument, entries: [OutlineEntry]) async throws -> [OutlineEntry] {
        try document.setOutline(entries)
        return try document.outline()
    }

    @concurrent
    static func information(document: EngineDocument) async -> [String: String] {
        (try? document.information()) ?? [:]
    }

    /// Sets information entries; an empty value removes the entry.
    @concurrent
    static func setInformation(document: EngineDocument, values: [String: String]) async throws {
        for (key, value) in values {
            try document.setInformation(key, to: value.isEmpty ? nil : value)
        }
    }

    /// Writes a copy of the document with its pages joined into one tall
    /// page. The open document keeps its pages: they are joined in a second
    /// copy held in memory, which includes the unsaved changes.
    @concurrent
    static func saveContinuousPage(
        document: EngineDocument, notes: String, password: String?, trimmingBlankSpace: Bool, to url: URL
    ) async throws -> JoinedPages {
        try DocumentNotes.write(notes, to: document)
        let copy = try EngineDocument.open(data: document.save(), password: password)
        // Trimming looks at what each page draws, which needs the font.
        if let font = FallbackFont.data {
            _ = try? copy.setFallbackFont(font)
        }
        let joined = try copy.joinPages(trimmingBlankSpace: trimmingBlankSpace)
        let data = try copy.save()
        let scoped = url.startAccessingSecurityScopedResource()
        defer {
            if scoped { url.stopAccessingSecurityScopedResource() }
        }
        try data.write(to: url)
        return joined
    }

    /// Writes the document, with its notes, to a file the user chose. The
    /// file is written in place: a sandboxed app may not create a temporary
    /// file beside it.
    @concurrent
    static func save(document: EngineDocument, notes: String, to url: URL) async throws -> SaveOutcome {
        try DocumentNotes.write(notes, to: document)
        let leftOut = (try? document.unreadableObjectCount()) ?? 0
        let data = try document.save()
        let scoped = url.startAccessingSecurityScopedResource()
        defer {
            if scoped { url.stopAccessingSecurityScopedResource() }
        }
        try data.write(to: url)
        return SaveOutcome(objectsLeftOut: leftOut, fingerprint: RecognizedTextStore.fingerprint(of: data))
    }
}
