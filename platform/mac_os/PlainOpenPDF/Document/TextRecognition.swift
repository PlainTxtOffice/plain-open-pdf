import CryptoKit
import Foundation

/// Keeps recognized text between runs, in the app's cache folder, one file
/// for each document and OCR model. A document is named by a digest of its
/// bytes, so a renamed or moved file keeps its text and a changed file does
/// not get another file's.
nonisolated struct RecognizedTextStore: Sendable {
    /// The folder name the app has used for its data since the first port.
    static let folderName = "Plain Open PDF"

    var directory: URL

    init(directory: URL? = nil) {
        if let directory {
            self.directory = directory
        } else {
            let caches =
                FileManager.default.urls(for: .cachesDirectory, in: .userDomainMask).first
                ?? FileManager.default.temporaryDirectory
            self.directory = caches.appendingPathComponent(Self.folderName).appendingPathComponent("ocr")
        }
    }

    static func fingerprint(of data: Data) -> String {
        SHA256.hash(data: data).map { String(format: "%02x", $0) }.joined()
    }

    private func file(fingerprint: String) -> URL? {
        guard let model = try? EngineBridge.ocrModelIdentifier() else { return nil }
        return directory.appendingPathComponent("\(fingerprint)-\(model).json")
    }

    /// The text saved for a document, by page; empty when there is none.
    func load(fingerprint: String) -> [Int: [TextWord]] {
        guard let file = file(fingerprint: fingerprint), let data = try? Data(contentsOf: file),
            let saved = try? JSONDecoder().decode([String: [TextWord]].self, from: data)
        else { return [:] }
        var pages: [Int: [TextWord]] = [:]
        for (key, words) in saved {
            if let page = Int(key) { pages[page] = words }
        }
        return pages
    }

    func save(_ pages: [Int: [TextWord]], fingerprint: String) throws {
        guard let file = file(fingerprint: fingerprint) else { return }
        try FileManager.default.createDirectory(at: directory, withIntermediateDirectories: true)
        var saved: [String: [TextWord]] = [:]
        for (page, words) in pages {
            saved[String(page)] = words
        }
        try JSONEncoder().encode(saved).write(to: file, options: .atomic)
    }
}

/// Reads page text off the main actor.
nonisolated enum TextService {
    /// A page's own words; empty for a scanned page or one that fails.
    @concurrent
    static func words(document: EngineDocument, page: Int) async -> [TextWord] {
        (try? document.words(page: page)) ?? []
    }

    /// The words the built-in OCR model reads on a page's image.
    @concurrent
    static func recognize(document: EngineDocument, page: Int) async throws -> [TextWord] {
        try document.recognize(page: page)
    }

    @concurrent
    static func save(_ pages: [Int: [TextWord]], fingerprint: String) async {
        try? RecognizedTextStore().save(pages, fingerprint: fingerprint)
    }

    /// The text of words in reading order: a space between words of a line
    /// and a line break where the line changes.
    static func text(of words: some Sequence<TextWord>) -> String {
        var parts: [String] = []
        var previous: (block: Int, line: Int)?
        for word in words {
            if let previous {
                parts.append(previous == (word.block, word.line) ? " " : "\n")
            }
            parts.append(word.text)
            previous = (word.block, word.line)
        }
        return parts.joined()
    }
}

/// One place a search found its text.
nonisolated struct SearchHit: Equatable, Sendable {
    var page: Int
    /// A rectangle for each line the place touches.
    var rects: [PageRect]
}

/// Finds text in a document off the main actor.
nonisolated enum TextSearch {
    /// The places `needle` is found on some pages, in page order. A page
    /// without text of its own is searched in its recognized text.
    @concurrent
    static func hits(
        document: EngineDocument, pages: Range<Int>, needle: String, recognized: [Int: [TextWord]]
    ) async -> [SearchHit] {
        var found: [SearchHit] = []
        for page in pages {
            if Task.isCancelled { break }
            let own = (try? document.search(page: page, for: needle)) ?? []
            if !own.isEmpty {
                found += own.map { SearchHit(page: page, rects: $0) }
            } else if let words = recognized[page] {
                found += hits(in: words, needle: needle).map { SearchHit(page: page, rects: [$0]) }
            }
        }
        return found
    }

    /// The places `needle` is found within lines of recognized words,
    /// ignoring case: for each, the rectangle around the words it touches.
    static func hits(in words: [TextWord], needle: String) -> [PageRect] {
        let wanted = needle.lowercased()
        guard !wanted.isEmpty else { return [] }
        var found: [PageRect] = []
        var start = 0
        while start < words.count {
            let first = words[start]
            var end = start
            while end + 1 < words.count, words[end + 1].block == first.block, words[end + 1].line == first.line {
                end += 1
            }
            found += hits(inLine: Array(words[start...end]), needle: wanted)
            start = end + 1
        }
        return found
    }

    private static func hits(inLine words: [TextWord], needle: String) -> [PageRect] {
        // Each word's place in the line's text, counted in characters.
        var spans: [Range<Int>] = []
        var text = ""
        for word in words {
            if !text.isEmpty { text += " " }
            let lower = word.text.lowercased()
            spans.append(text.count..<(text.count + lower.count))
            text += lower
        }
        var found: [PageRect] = []
        var from = text.startIndex
        while let match = text.range(of: needle, range: from..<text.endIndex) {
            let lower = text.distance(from: text.startIndex, to: match.lowerBound)
            let upper = text.distance(from: text.startIndex, to: match.upperBound)
            let touched = words.indices.filter { spans[$0].overlaps(lower..<upper) }
            if let first = touched.first {
                var area = words[first].bounds
                for index in touched.dropFirst() {
                    let next = words[index].bounds
                    area = PageRect(
                        left: min(area.left, next.left), bottom: min(area.bottom, next.bottom),
                        right: max(area.right, next.right), top: max(area.top, next.top))
                }
                found.append(area)
            }
            from = text.index(after: match.lowerBound)
        }
        return found
    }
}
