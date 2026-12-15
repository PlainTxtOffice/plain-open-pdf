import Foundation

/// The words the user selected on `page`: where they lie, and their text for copying.
nonisolated struct TextSelection: Equatable, Sendable {
    var page: Int
    var areas: [ViewRect]
    var text: String
}

/// A run of text the user is replacing: the selection it was found from,
/// and its text as the page shows it now.
nonisolated struct TextReplacement: Equatable, Sendable {
    var page: Int
    var areas: [ViewRect]
    var original: String
}

/// The rules of selecting words on a page, apart from any screen.
nonisolated enum Selecting {
    /// How far from a word, in points, a touch still counts as on it.
    static let reach = 24.0

    /// The word at a point of the page: the one that holds it, or else the
    /// nearest within `reach`. Nil when no word is that near.
    static func wordAt(_ words: [PageWord], across: Double, down: Double) -> Int? {
        if let inside = words.firstIndex(where: { $0.area.contains(across: across, down: down) }) {
            return inside
        }
        let nearest = words.indices.min { first, second in
            distance(words[first].area, across, down) < distance(words[second].area, across, down)
        }
        guard let nearest, distance(words[nearest].area, across, down) <= reach else { return nil }
        return nearest
    }

    /// The words as text: a space between words of a line, a line break between lines.
    static func text(_ words: [PageWord]) -> String {
        var text = ""
        for (index, word) in words.enumerated() {
            if index > 0 {
                let previous = words[index - 1]
                text += previous.block == word.block && previous.line == word.line ? " " : "\n"
            }
            text += word.text
        }
        return text
    }

    /// How far a point is from a rectangle; 0 inside it.
    private static func distance(_ area: ViewRect, _ across: Double, _ down: Double) -> Double {
        let sideways = max(area.left - across, across - area.right, 0)
        let upDown = max(area.top - down, down - area.bottom, 0)
        return max(sideways, upDown)
    }
}

nonisolated extension TextSelection {
    /// The selection from one word to another, in the order the page is read.
    init?(page: Int, words: [PageWord], from: Int, to other: Int) {
        guard words.indices.contains(from), words.indices.contains(other) else { return nil }
        let chosen = Array(words[min(from, other)...max(from, other)])
        self.init(page: page, areas: chosen.map(\.area), text: Selecting.text(chosen))
    }
}
