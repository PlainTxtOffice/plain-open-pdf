import CoreGraphics

/// Identifies one tile of a page's image at one scale.
nonisolated struct TileKey: Hashable, Sendable {
    var page: Int
    /// Pixels per point times 1000, rounded, so equal scales compare equal.
    var scaleKey: Int
    var column: Int
    var row: Int
}

/// Where the pages lie in the scrolling view at one scale: one below the
/// other, centered, with a gap between them. Plain geometry, so it can be
/// tested without a window.
nonisolated struct PageLayout: Equatable, Sendable {
    static let gap: CGFloat = 12
    static let tileSide = 768

    private(set) var pages: [PageInfo] = []
    private(set) var frames: [CGRect] = []
    private(set) var scale = 1.0
    private(set) var contentSize: CGSize = .zero

    init() {}

    init(pages: [PageInfo], scale: Double, viewport: CGSize) {
        self.pages = pages
        self.scale = scale
        let widest = (pages.map(\.width).max() ?? 0) * scale
        let contentWidth = max(CGFloat(widest) + 2 * Self.gap, viewport.width)
        var top = Self.gap
        frames = pages.map { page in
            let size = CGSize(width: page.width * scale, height: page.height * scale)
            let frame = CGRect(
                x: ((contentWidth - size.width) / 2).rounded(), y: top.rounded(), width: size.width,
                height: size.height)
            top += size.height + Self.gap
            return frame
        }
        contentSize = CGSize(width: contentWidth, height: max(top, viewport.height))
    }

    /// The scale a zoom mode gives for a window size.
    static func scale(for zoom: ZoomMode, pages: [PageInfo], currentPage: Int, viewport: CGSize) -> Double {
        guard !pages.isEmpty else { return 1 }
        let page = pages[min(max(currentPage, 0), pages.count - 1)]
        let widest = pages.map(\.width).max() ?? page.width
        let across = Double(viewport.width - 2 * gap)
        let value: Double
        switch zoom {
        case .custom(let fixed):
            value = fixed
        case .fitWidth:
            value = across / max(widest, 1)
        case .fitPage:
            value = min(across / max(page.width, 1), Double(viewport.height - 2 * gap) / max(page.height, 1))
        }
        guard value.isFinite, value > 0 else { return 1 }
        return min(max(value, DocumentSession.minimumScale), DocumentSession.maximumScale)
    }

    // MARK: Places

    func page(at point: CGPoint) -> Int? {
        frames.firstIndex { $0.contains(point) }
    }

    func visiblePages(in visible: CGRect) -> [Int] {
        frames.indices.filter { frames[$0].intersects(visible) }
    }

    /// The page under a line a third of the way down the visible area.
    func currentPage(in visible: CGRect) -> Int {
        let line = visible.minY + visible.height / 3
        return frames.firstIndex { $0.maxY >= line } ?? max(frames.count - 1, 0)
    }

    /// The page at the top of the window and how far down it, in points of
    /// the page, the window starts.
    func anchor(atWindowTop windowTop: CGFloat) -> (page: Int, top: Double)? {
        guard !frames.isEmpty, scale > 0 else { return nil }
        let page = frames.firstIndex { $0.maxY > windowTop } ?? frames.count - 1
        return (page, max(0, Double(windowTop - frames[page].minY) / scale))
    }

    /// The point of a page's own space under a point of the view.
    func pagePoint(at point: CGPoint) -> (page: Int, point: CGPoint)? {
        guard let page = page(at: point), scale > 0 else { return nil }
        let frame = frames[page]
        let displayed = CGPoint(x: (point.x - frame.minX) / scale, y: (point.y - frame.minY) / scale)
        return (page, pages[page].pagePoint(displayed: displayed))
    }

    /// The rectangle of the view a rectangle of a page covers.
    func viewRect(for rect: PageRect, onPage page: Int) -> CGRect {
        let shown = pages[page].displayRect(rect)
        let frame = frames[page]
        return CGRect(
            x: frame.minX + shown.minX * scale, y: frame.minY + shown.minY * scale,
            width: shown.width * scale, height: shown.height * scale)
    }

    // MARK: Tiles

    /// The tiles of a page that a rectangle of the view touches, at
    /// `density` pixels per point of the view.
    func tileKeys(forPage page: Int, in visible: CGRect, density: Double) -> [TileKey] {
        let frame = frames[page]
        let shown = frame.intersection(visible)
        guard !shown.isNull, !shown.isEmpty else { return [] }
        let side = CGFloat(Self.tileSide)
        let left = Int(((shown.minX - frame.minX) * density / side).rounded(.down))
        let right = Int(((shown.maxX - frame.minX) * density / side).rounded(.up))
        let top = Int(((shown.minY - frame.minY) * density / side).rounded(.down))
        let bottom = Int(((shown.maxY - frame.minY) * density / side).rounded(.up))
        let scaleKey = Self.scaleKey(scale: scale, density: density)
        var keys: [TileKey] = []
        for row in max(top, 0)..<max(bottom, 1) {
            for column in max(left, 0)..<max(right, 1) {
                keys.append(TileKey(page: page, scaleKey: scaleKey, column: column, row: row))
            }
        }
        return keys
    }

    static func scaleKey(scale: Double, density: Double) -> Int {
        Int((scale * density * 1000).rounded())
    }

    /// Where a tile lies in the view; `pixelSize` is the size of its image,
    /// which is smaller than a full tile at a page's right and bottom edges.
    func tileRect(_ key: TileKey, pixelSize: CGSize, density: Double) -> CGRect {
        let side = CGFloat(Self.tileSide)
        let frame = frames[key.page]
        return CGRect(
            x: frame.minX + CGFloat(key.column) * side / density,
            y: frame.minY + CGFloat(key.row) * side / density, width: pixelSize.width / density,
            height: pixelSize.height / density)
    }

    /// The part of a page's image a tile holds.
    static func region(for key: TileKey) -> PixelRegion {
        PixelRegion(left: key.column * tileSide, top: key.row * tileSide, width: tileSide, height: tileSide)
    }
}
