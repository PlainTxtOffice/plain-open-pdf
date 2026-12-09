import AppKit

/// Draws the pages one below the other and renders what is visible in tiles,
/// off the main actor. Links, selection and other input are in
/// PageCanvas+Input.swift.
final class PageCanvas: NSView {
    private static let keptTiles = 96
    private static let previewSide = 400.0

    let session: DocumentSession
    private(set) var layout = PageLayout()
    private var zoom: ZoomMode = .fitWidth
    private var handledNavigation = 0
    private var textRevision = -1
    private var renderRevision = -1

    private var tiles: [TileKey: CGImage] = [:]
    private var tileOrder: [TileKey] = []
    private var previews: [Int: CGImage] = [:]
    private(set) var links: [Int: [PageLink]] = [:]
    private(set) var words: [Int: [TextWord]] = [:]
    private var wanted: [RenderJob] = []
    private var rendering = false
    private var observers: [NSObjectProtocol] = []

    /// The word a drag started on, while the mouse is down.
    var selectionAnchor: (page: Int, word: Int)?
    /// Where an Option-drag that chooses a rectangle started.
    var regionAnchor: (page: Int, point: CGPoint)?

    private enum RenderJob: Equatable {
        case preview(Int)
        case links(Int)
        case words(Int)
        case tile(TileKey)
    }

    init(session: DocumentSession) {
        self.session = session
        super.init(frame: .zero)
    }

    @available(*, unavailable)
    required init?(coder: NSCoder) {
        fatalError("PageCanvas is created in code")
    }

    override var isFlipped: Bool { true }
    override var acceptsFirstResponder: Bool { true }

    func attach(to scrollView: NSScrollView) {
        let clipView = scrollView.contentView
        clipView.postsBoundsChangedNotifications = true
        clipView.postsFrameChangedNotifications = true
        let center = NotificationCenter.default
        observers.append(
            center.addObserver(
                forName: NSView.boundsDidChangeNotification, object: clipView, queue: .main
            ) { [weak self] _ in
                MainActor.assumeIsolated { self?.visibleAreaChanged() }
            })
        observers.append(
            center.addObserver(
                forName: NSView.frameDidChangeNotification, object: clipView, queue: .main
            ) { [weak self] _ in
                MainActor.assumeIsolated { self?.viewportResized() }
            })
    }

    // MARK: Layout

    func apply(zoom: ZoomMode, pages: [PageInfo], revision: Int, navigation: NavigationRequest?) {
        let contentChanged = revision != renderRevision
        let pagesChanged = pages != layout.pages
        renderRevision = revision
        if pagesChanged || contentChanged {
            tiles = [:]
            tileOrder = []
            previews = [:]
            links = [:]
            words = [:]
            wanted = []
        }
        if pagesChanged || zoom != self.zoom {
            self.zoom = zoom
            relayout(pages: pages, keepingPosition: !pagesChanged)
        } else if contentChanged {
            needsDisplay = true
            visibleAreaChanged()
        }
        if let navigation, navigation.id != handledNavigation {
            handledNavigation = navigation.id
            scroll(toPage: navigation.page, top: navigation.top)
        }
    }

    /// Forgets the words read so far when a page's text has changed.
    func textChanged(revision: Int) {
        guard revision != textRevision else { return }
        textRevision = revision
        words = [:]
        visibleAreaChanged()
    }

    private var viewport: CGSize {
        enclosingScrollView?.contentView.bounds.size ?? .zero
    }

    private var density: Double {
        Double(window?.backingScaleFactor ?? 2)
    }

    private var scaleKey: Int {
        PageLayout.scaleKey(scale: layout.scale, density: density)
    }

    private func viewportResized() {
        relayout(pages: layout.pages, keepingPosition: true)
    }

    private func relayout(pages: [PageInfo], keepingPosition: Bool) {
        let anchor =
            keepingPosition
            ? layout.anchor(atWindowTop: enclosingScrollView?.contentView.bounds.minY ?? 0) : nil
        let scale = PageLayout.scale(
            for: zoom, pages: pages, currentPage: session.currentPage, viewport: viewport)
        layout = PageLayout(pages: pages, scale: scale, viewport: viewport)
        if session.scale != scale { session.scale = scale }
        if frame.size != layout.contentSize {
            setFrameSize(layout.contentSize)
        }
        window?.invalidateCursorRects(for: self)
        if let anchor {
            scroll(toPage: anchor.page, top: anchor.top)
        }
        needsDisplay = true
        visibleAreaChanged()
    }

    private func scroll(toPage page: Int, top: Double?) {
        guard layout.frames.indices.contains(page), let clip = enclosingScrollView?.contentView else {
            return
        }
        let offset = CGFloat((top ?? 0) * layout.scale)
        let limit = max(0, bounds.height - clip.bounds.height)
        let start = layout.frames[page].minY + offset - (top == nil ? PageLayout.gap : 0)
        clip.scroll(to: CGPoint(x: clip.bounds.minX, y: min(max(start, 0), limit)))
        enclosingScrollView?.reflectScrolledClipView(clip)
        visibleAreaChanged()
    }

    // MARK: Rendering

    private func visibleAreaChanged() {
        guard !layout.frames.isEmpty else { return }
        let visible = visibleRect
        let current = layout.currentPage(in: visible)
        if session.currentPage != current { session.currentPage = current }
        requestRendering(for: visible)
    }

    private func requestRendering(for visible: CGRect) {
        var jobs: [RenderJob] = []
        let shown = layout.visiblePages(in: visible)
        jobs += shown.filter { previews[$0] == nil }.map(RenderJob.preview)
        jobs += shown.filter { links[$0] == nil }.map(RenderJob.links)
        for page in shown {
            let keys = layout.tileKeys(forPage: page, in: visible, density: density)
            jobs += keys.filter { tiles[$0] == nil }.map(RenderJob.tile)
        }
        jobs += shown.filter { words[$0] == nil }.map(RenderJob.words)
        wanted = jobs
        startRendering()
    }

    private func startRendering() {
        guard !rendering, !wanted.isEmpty, let document = session.document else { return }
        rendering = true
        Task {
            while !wanted.isEmpty {
                let job = wanted.removeFirst()
                await run(job, document: document)
            }
            rendering = false
        }
    }

    private func run(_ job: RenderJob, document: EngineDocument) async {
        switch job {
        case .preview(let page):
            await renderPreview(page, document: document)
        case .links(let page):
            guard links[page] == nil else { return }
            links[page] = await PageRendering.links(document: document, page: page)
            window?.invalidateCursorRects(for: self)
        case .words(let page):
            guard words[page] == nil else { return }
            let revision = textRevision
            let read = await session.words(forPage: page)
            if revision == textRevision { words[page] = read }
        case .tile(let key):
            await renderTile(key, document: document)
        }
    }

    private func renderPreview(_ page: Int, document: EngineDocument) async {
        guard layout.pages.indices.contains(page), previews[page] == nil else { return }
        let info = layout.pages[page]
        let scale = Self.previewSide / max(info.width, info.height, 1)
        let pixels = await PageRendering.pixels(document: document, page: page, scale: scale, region: nil)
        guard let image = pixels?.makeImage(), layout.frames.indices.contains(page) else { return }
        previews[page] = image
        setNeedsDisplay(layout.frames[page])
    }

    private func renderTile(_ key: TileKey, document: EngineDocument) async {
        guard tiles[key] == nil, layout.frames.indices.contains(key.page), key.scaleKey == scaleKey else {
            return
        }
        let pixels = await PageRendering.pixels(
            document: document, page: key.page, scale: layout.scale * density,
            region: PageLayout.region(for: key))
        guard let image = pixels?.makeImage(), layout.frames.indices.contains(key.page),
            key.scaleKey == scaleKey
        else { return }
        tiles[key] = image
        tileOrder.append(key)
        while tileOrder.count > Self.keptTiles {
            tiles[tileOrder.removeFirst()] = nil
        }
        setNeedsDisplay(tileRect(key, image: image))
    }

    private func tileRect(_ key: TileKey, image: CGImage) -> CGRect {
        layout.tileRect(key, pixelSize: CGSize(width: image.width, height: image.height), density: density)
    }

    // MARK: Drawing

    override func draw(_ dirtyRect: NSRect) {
        guard let context = NSGraphicsContext.current?.cgContext else { return }
        for page in layout.visiblePages(in: dirtyRect) {
            let frame = layout.frames[page]
            context.setFillColor(.white)
            context.fill(frame)
            if let preview = previews[page] {
                drawImage(preview, in: frame, context: context)
            }
            for key in layout.tileKeys(forPage: page, in: dirtyRect, density: density) {
                if let image = tiles[key] {
                    drawImage(image, in: tileRect(key, image: image), context: context)
                }
            }
            drawMarks(onPage: page, context: context)
            context.setStrokeColor(NSColor.separatorColor.cgColor)
            context.setLineWidth(1)
            context.stroke(frame.insetBy(dx: -0.5, dy: -0.5))
        }
    }

    /// Draws an image the right way up in this flipped view.
    private func drawImage(_ image: CGImage, in rect: CGRect, context: CGContext) {
        context.saveGState()
        context.translateBy(x: rect.minX, y: rect.maxY)
        context.scaleBy(x: 1, y: -1)
        context.draw(image, in: CGRect(origin: .zero, size: rect.size))
        context.restoreGState()
    }

    override func viewDidChangeBackingProperties() {
        super.viewDidChangeBackingProperties()
        needsDisplay = true
        visibleAreaChanged()
    }
}
