import CoreGraphics
import Foundation

/// The page images the screen is showing or showed lately, one for each
/// page, at most `megabytes` of them. The least recently used are dropped
/// first, so memory stays bounded however long the document is.
final class PageImages {
    private struct Entry {
        var width: Int
        var image: CGImage
        var bytes: Int
    }

    private let limit: Int
    private let render: (Int, Int) async -> PageImage?
    private var entries: [Int: Entry] = [:]
    /// Pages from least to most recently used.
    private var order: [Int] = []
    private var held = 0

    private static let redrawPause: Duration = .milliseconds(150)

    init(megabytes: Int, render: @escaping (Int, Int) async -> PageImage?) {
        limit = megabytes * 1_000_000
        self.render = render
    }

    /// The image held for a page, at whatever width it was last drawn, if any.
    func held(_ page: Int) -> CGImage? {
        entries[page]?.image
    }

    /// The page drawn `width` pixels wide: the held image when it has that
    /// width, otherwise a new one. While another width is held the new one
    /// waits a moment, so a pinch that is still moving does not draw every
    /// width it passes through.
    func image(_ page: Int, width: Int) async -> CGImage? {
        if let entry = entries[page] {
            if entry.width == width {
                touch(page)
                return entry.image
            }
            try? await Task.sleep(for: Self.redrawPause)
            if Task.isCancelled { return entry.image }
        }
        guard let drawn = await render(page, width) else { return entries[page]?.image }
        store(page, Entry(width: width, image: drawn.image, bytes: drawn.width * drawn.height * 4))
        return drawn.image
    }

    /// Drops a page's image, so that the next request draws it again: its
    /// content changed.
    func forget(_ page: Int) {
        held -= entries.removeValue(forKey: page)?.bytes ?? 0
        order.removeAll { $0 == page }
    }

    private func touch(_ page: Int) {
        order.removeAll { $0 == page }
        order.append(page)
    }

    private func store(_ page: Int, _ entry: Entry) {
        held += entry.bytes - (entries[page]?.bytes ?? 0)
        entries[page] = entry
        touch(page)
        while held > limit, order.count > 1 {
            let oldest = order.removeFirst()
            held -= entries.removeValue(forKey: oldest)?.bytes ?? 0
        }
    }
}
