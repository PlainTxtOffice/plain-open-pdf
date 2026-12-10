import CoreGraphics
import Foundation

/// A rectangle in a page's own space: points from the bottom left of the
/// unrotated page.
nonisolated struct PageRect: Equatable, Sendable, Decodable {
    var left: Double
    var bottom: Double
    var right: Double
    var top: Double

    init(left: Double, bottom: Double, right: Double, top: Double) {
        self.left = left
        self.bottom = bottom
        self.right = right
        self.top = top
    }

    /// The engine writes a rectangle as [left, bottom, right, top].
    init(from decoder: Decoder) throws {
        var values = try decoder.unkeyedContainer()
        left = try values.decode(Double.self)
        bottom = try values.decode(Double.self)
        right = try values.decode(Double.self)
        top = try values.decode(Double.self)
    }

    var width: Double { right - left }
    var height: Double { top - bottom }
}

/// What an encrypted document lets its user do.
nonisolated struct DocumentPermissions: Equatable, Sendable, Decodable {
    var print: Bool
    var modify: Bool
    var copy: Bool
    var annotate: Bool
    var fillForms: Bool
    var extractForAccessibility: Bool
    var assemble: Bool
    var printHighQuality: Bool

    enum CodingKeys: String, CodingKey {
        case print, modify, copy, annotate, assemble
        case fillForms = "fill_forms"
        case extractForAccessibility = "extract_for_accessibility"
        case printHighQuality = "print_high_quality"
    }

    /// The bits `pop_document_save_encrypted` takes.
    var bits: UInt32 {
        let flags = [print, modify, copy, annotate, fillForms, extractForAccessibility, assemble, printHighQuality]
        return flags.enumerated().reduce(0) { bits, flag in
            flag.element ? bits | (1 << UInt32(flag.offset)) : bits
        }
    }
}

/// A document's header facts.
nonisolated struct DocumentSummary: Equatable, Sendable, Decodable {
    var version: String
    var pageCount: Int
    /// How the document is encrypted, or nil when it is not.
    var encryption: String?
    /// Nil when the document is not encrypted.
    var permissions: DocumentPermissions?

    enum CodingKeys: String, CodingKey {
        case version, encryption, permissions
        case pageCount = "page_count"
    }
}

/// One page's geometry.
nonisolated struct PageInfo: Equatable, Sendable, Decodable {
    var mediaBox: PageRect
    var cropBox: PageRect
    /// Clockwise display rotation in degrees: 0, 90, 180 or 270.
    var rotation: Int
    /// The size of the page as displayed, in points.
    var width: Double
    var height: Double

    enum CodingKeys: String, CodingKey {
        case rotation, width, height
        case mediaBox = "media_box"
        case cropBox = "crop_box"
    }

    var size: CGSize { CGSize(width: width, height: height) }
}

/// How a viewer shows the page a link or a bookmark leads to.
nonisolated struct DestinationView: Equatable, Sendable, Decodable {
    /// "XYZ", "Fit", "FitH", "FitV", "FitR", "FitB", "FitBH" or "FitBV".
    var fit: String
    var left: Double?
    var top: Double?
    /// Magnification, where 1 is 100 percent.
    var zoom: Double?
    var area: PageRect?
}

/// One entry of the outline (bookmarks).
nonisolated struct OutlineEntry: Equatable, Sendable, Decodable {
    /// Nesting depth; top-level entries are level 1.
    var level: Int
    var title: String
    /// Zero-based page index, or nil for an entry that leads nowhere.
    var page: Int?
    var view: DestinationView?

    /// Whether the entry is a bookmark Microsoft Word keeps for itself, which
    /// some exports carry into the PDF's outline: `_GoBack`, the place of the
    /// last edit, and the numbered `_Toc`, `_Ref`, `_Hlk` and `_Hlt` marks.
    /// They name no part of the document, so the app does not list them.
    var isWordHiddenBookmark: Bool {
        let name = title.trimmingCharacters(in: .whitespaces)
        if name == "_GoBack" { return true }
        for prefix in ["_Toc", "_Ref", "_Hlk", "_Hlt"] where name.hasPrefix(prefix) {
            let number = name.dropFirst(prefix.count)
            if !number.isEmpty, number.allSatisfy(\.isNumber) { return true }
        }
        return false
    }
}

/// A clickable region of a page and where it leads.
nonisolated struct PageLink: Equatable, Sendable, Decodable {
    enum Kind: String, Sendable, Decodable {
        case page, uri, remote, launch, named
    }

    var rectangle: PageRect
    var kind: Kind
    var page: Int?
    var uri: String?
    var file: String?
    var name: String?
    var view: DestinationView?
}

/// A named destination's target.
nonisolated struct NamedDestination: Equatable, Sendable, Decodable {
    var page: Int
    var view: DestinationView?
}

/// A file embedded in the document.
nonisolated struct Attachment: Equatable, Sendable, Decodable {
    var name: String
    var fileName: String?
    var description: String?

    enum CodingKeys: String, CodingKey {
        case name, description
        case fileName = "file_name"
    }
}

/// A word of a page, from the page's own text or from text recognition.
nonisolated struct TextWord: Equatable, Sendable, Codable {
    var bounds: PageRect
    var text: String
    var block: Int
    var line: Int
    var word: Int
    /// From 0 to 1 for a recognized word; nil for the page's own text.
    var confidence: Double?

    init(bounds: PageRect, text: String, block: Int, line: Int, word: Int, confidence: Double? = nil) {
        self.bounds = bounds
        self.text = text
        self.block = block
        self.line = line
        self.word = word
        self.confidence = confidence
    }

    /// The engine writes a word as [left, bottom, right, top, text, block,
    /// line, word] and adds the confidence for a recognized one.
    init(from decoder: Decoder) throws {
        var values = try decoder.unkeyedContainer()
        let left = try values.decode(Double.self)
        let bottom = try values.decode(Double.self)
        let right = try values.decode(Double.self)
        let top = try values.decode(Double.self)
        bounds = PageRect(left: left, bottom: bottom, right: right, top: top)
        text = try values.decode(String.self)
        block = try values.decode(Int.self)
        line = try values.decode(Int.self)
        word = try values.decode(Int.self)
        confidence = values.isAtEnd ? nil : try values.decode(Double.self)
    }

    func encode(to encoder: Encoder) throws {
        var values = encoder.unkeyedContainer()
        try values.encode(bounds.left)
        try values.encode(bounds.bottom)
        try values.encode(bounds.right)
        try values.encode(bounds.top)
        try values.encode(text)
        try values.encode(block)
        try values.encode(line)
        try values.encode(word)
        if let confidence { try values.encode(confidence) }
    }
}

/// A run of text that shares a line, a font, a size and a color.
nonisolated struct TextSpan: Equatable, Sendable, Decodable {
    var text: String
    var bounds: PageRect
    /// The start of the baseline.
    var originX: Double
    var originY: Double
    var font: String
    var size: Double
    /// Red, green and blue from 0 to 255.
    var color: [Int]

    enum CodingKeys: String, CodingKey {
        case text, bounds, font, size, color
        case originX = "x"
        case originY = "y"
    }
}

/// A color with parts from 0 to 1.
/// What joining a document's pages into one tall page produced.
nonisolated struct JoinedPages: Equatable, Sendable {
    /// Pages the copy has: more than one only for a document too long for
    /// a single page.
    var pages: Int
    /// Original pages placed.
    var joined: Int
    /// Original pages left out for showing nothing.
    var blankLeftOut: Int
}

nonisolated struct RGBColor: Equatable, Sendable {
    var red: Double
    var green: Double
    var blue: Double

    static let black = RGBColor(red: 0, green: 0, blue: 0)
    static let white = RGBColor(red: 1, green: 1, blue: 1)
}

/// What a redaction removed and what it had to leave.
nonisolated struct RedactionResult: Equatable, Sendable, Decodable {
    var glyphs: Int
    var images: Int
    var graphics: Int
    /// Images partly inside an area that were left as they were.
    var keptImages: Int
    /// Images and forms taken off the page that stay in the file because
    /// something else still draws them.
    var stillUsed: Int
    var annotations: Int
    /// Forms left unread because they are nested too deeply or too many.
    var keptForms: Int

    enum CodingKeys: String, CodingKey {
        case glyphs, images, graphics, annotations
        case keptImages = "kept_images"
        case stillUsed = "still_used"
        case keptForms = "kept_forms"
    }
}

/// Pixels of a rendered page region: RGBA rows from the top.
nonisolated struct RenderedPixels: Sendable {
    var width: Int
    var height: Int
    var data: Data

    /// The pixels as an image, or nil when they do not fit their size.
    func makeImage() -> CGImage? {
        guard width > 0, height > 0, data.count == width * height * 4,
            let provider = CGDataProvider(data: data as CFData)
        else { return nil }
        return CGImage(
            width: width,
            height: height,
            bitsPerComponent: 8,
            bitsPerPixel: 32,
            bytesPerRow: width * 4,
            space: CGColorSpaceCreateDeviceRGB(),
            bitmapInfo: CGBitmapInfo(rawValue: CGImageAlphaInfo.premultipliedLast.rawValue),
            provider: provider,
            decode: nil,
            shouldInterpolate: true,
            intent: .defaultIntent
        )
    }
}
