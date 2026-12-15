import CoreGraphics
import Foundation

/// A rectangle on a page as it is displayed, in points from the page's top
/// left corner. The core gives every position this way, so the app never
/// handles PDF coordinates or rotation.
nonisolated struct ViewRect: Equatable, Sendable {
    var left: Double
    var top: Double
    var right: Double
    var bottom: Double

    /// Whether the point lies inside the rectangle.
    func contains(across: Double, down: Double) -> Bool {
        (left...right).contains(across) && (top...bottom).contains(down)
    }
}

/// One entry of a document's outline; `page` and `top` say where it leads,
/// when it says.
nonisolated struct Bookmark: Equatable, Sendable {
    var level: Int
    var title: String
    var page: Int?
    var top: Double?
}

/// Where a link leads.
nonisolated enum LinkTarget: Equatable, Sendable {
    /// A page of this document, and how far down it in points when the link says.
    case page(Int, top: Double?)
    /// An address written as a URI: a web page, an email address, or something else.
    case address(String)
    /// Another file or a program, which a tablet app does not open; the text names it.
    case other(String)
}

/// A link on a page: tapping inside `area` follows it to `target`.
nonisolated struct PageLink: Equatable, Sendable {
    var area: ViewRect
    var target: LinkTarget
}

/// A word on a page, with the block and line the engine read it in.
nonisolated struct PageWord: Equatable, Sendable {
    var area: ViewRect
    var block: Int
    var line: Int
    var text: String
}

/// One place a search found its text on a page: a rectangle for each line it touches.
nonisolated struct SearchPlace: Equatable, Sendable {
    var areas: [ViewRect]
}

/// Readers of the core's text results: one item a line, with tabs between
/// its fields and `-` for a missing number. The formats are written in
/// `tablet_core/core/src/reading.rs`; change both together. A line that does
/// not fit its format is left out.
nonisolated enum CoreLines {
    static func bookmarks(_ text: String) -> [Bookmark] {
        lines(text).compactMap { line in
            let fields = split(line, into: 4)
            guard fields.count == 4, let level = Int(fields[0]) else { return nil }
            return Bookmark(level: level, title: fields[3], page: Int(fields[1]), top: Double(fields[2]))
        }
    }

    static func links(_ text: String) -> [PageLink] {
        lines(text).compactMap { line in
            let fields = split(line, into: 8)
            guard fields.count == 8, let area = rect(fields, from: 0) else { return nil }
            switch fields[4] {
            case "page":
                guard let page = Int(fields[5]) else { return nil }
                return PageLink(area: area, target: .page(page, top: Double(fields[6])))
            case "uri":
                return PageLink(area: area, target: .address(fields[7]))
            case "other":
                return PageLink(area: area, target: .other(fields[7]))
            default:
                return nil
            }
        }
    }

    static func words(_ text: String) -> [PageWord] {
        lines(text).compactMap { line in
            let fields = split(line, into: 7)
            guard
                fields.count == 7, let area = rect(fields, from: 0),
                let block = Int(fields[4]), let lineNumber = Int(fields[5])
            else { return nil }
            return PageWord(area: area, block: block, line: lineNumber, text: fields[6])
        }
    }

    static func places(_ text: String) -> [SearchPlace] {
        var order: [Int] = []
        var byPlace: [Int: [ViewRect]] = [:]
        for line in lines(text) {
            let fields = split(line, into: 5)
            guard fields.count == 5, let place = Int(fields[0]), let area = rect(fields, from: 1) else { continue }
            if byPlace[place] == nil { order.append(place) }
            byPlace[place, default: []].append(area)
        }
        return order.sorted().map { SearchPlace(areas: byPlace[$0] ?? []) }
    }

    private static func lines(_ text: String) -> [Substring] {
        text.split(separator: "\n", omittingEmptySubsequences: true)
    }

    /// The line's fields; the last one keeps any further tabs.
    private static func split(_ line: Substring, into count: Int) -> [String] {
        line.split(separator: "\t", maxSplits: count - 1, omittingEmptySubsequences: false).map(String.init)
    }

    private static func rect(_ fields: [String], from first: Int) -> ViewRect? {
        guard
            let left = Double(fields[first]), let top = Double(fields[first + 1]),
            let right = Double(fields[first + 2]), let bottom = Double(fields[first + 3])
        else { return nil }
        return ViewRect(left: left, top: top, right: right, bottom: bottom)
    }
}
