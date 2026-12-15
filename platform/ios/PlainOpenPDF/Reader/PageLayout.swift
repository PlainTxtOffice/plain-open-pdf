import CoreGraphics

/// Where each page lies in the scrolling column: every page `pageWidth`
/// wide, one under another with `gap` between them and `margin` around.
nonisolated struct PageLayout: Equatable, Sendable {
    static let gap = 12.0
    static let margin = 16.0

    var pageWidth: Double
    /// The height of each page on screen.
    private(set) var heights: [Double]
    /// The distance of each page's top from the top of the column.
    private(set) var tops: [Double]

    init(pages: [PageSize], pageWidth: Double) {
        self.pageWidth = pageWidth
        heights = pages.map { $0.width > 0 ? pageWidth * $0.height / $0.width : pageWidth }
        var tops: [Double] = []
        var next = Self.margin
        for height in heights {
            tops.append(next)
            next += height + Self.gap
        }
        self.tops = tops
    }

    /// Screen points for each point of `page`.
    func scale(of page: Int, in pages: [PageSize]) -> Double {
        pages.indices.contains(page) && pages[page].width > 0 ? pageWidth / pages[page].width : 1
    }

    /// How far to scroll so that the place `top` points down `page` is at the
    /// top of the screen, or nil for a page that is not there.
    func offset(page: Int, top: Double, in pages: [PageSize]) -> Double? {
        guard tops.indices.contains(page) else { return nil }
        let within = min(max(top, 0) * scale(of: page, in: pages), heights[page])
        return max(tops[page] - Self.margin + within, 0)
    }

    /// How far to scroll, across and down, so that the place `across` and
    /// `down` points into `page` is in the middle of a `viewport` of that size,
    /// as near as the edges of the column allow; nil for a page that is not
    /// there. A column narrower than the viewport sits in its middle.
    func centering(page: Int, across: Double, down: Double, in pages: [PageSize], viewport: CGSize) -> CGPoint? {
        guard tops.indices.contains(page), let last = tops.indices.last else { return nil }
        let scale = scale(of: page, in: pages)
        let left = max(Self.margin, (viewport.width - pageWidth) / 2)
        let width = pageWidth + Self.margin * 2
        let height = tops[last] + heights[last] + Self.margin
        let sideways = left + across * scale - viewport.width / 2
        let upDown = tops[page] + down * scale - viewport.height / 2
        return CGPoint(
            x: min(max(sideways, 0), max(width - viewport.width, 0)),
            y: min(max(upDown, 0), max(height - viewport.height, 0))
        )
    }

    /// The page at the top of the screen when scrolled `offset` down: the
    /// last page whose top is at or above that place.
    func page(at offset: Double) -> Int {
        let place = offset + Self.margin
        var found = 0
        for (index, top) in tops.enumerated() where top - Self.gap <= place {
            found = index
        }
        return found
    }
}
