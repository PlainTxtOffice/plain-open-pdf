import AppKit

/// Draws the document's pages for printing: each PDF page fitted onto one
/// sheet of the chosen paper, rendered by the engine when the sheet is drawn.
final class DocumentPrintView: NSView {
    private static let pixelsPerInch = 300.0
    /// The most pixels one printed page is rendered at.
    private static let maximumPixels = 20_000_000.0

    private let document: EngineDocument
    private let pages: [PageInfo]
    private let sheet: CGSize

    init(document: EngineDocument, pages: [PageInfo], sheet: CGSize) {
        self.document = document
        self.pages = pages
        self.sheet = sheet
        super.init(
            frame: CGRect(x: 0, y: 0, width: sheet.width, height: sheet.height * CGFloat(max(pages.count, 1))))
    }

    @available(*, unavailable)
    required init?(coder: NSCoder) {
        fatalError("DocumentPrintView is created in code")
    }

    override var isFlipped: Bool { true }

    override func knowsPageRange(_ range: NSRangePointer) -> Bool {
        range.pointee = NSRange(location: 1, length: max(pages.count, 1))
        return true
    }

    override func rectForPage(_ page: Int) -> NSRect {
        CGRect(x: 0, y: CGFloat(page - 1) * sheet.height, width: sheet.width, height: sheet.height)
    }

    /// Where a page is drawn on its sheet: as large as fits, centered.
    static func target(for page: CGSize, onSheet sheet: CGRect) -> CGRect {
        guard page.width > 0, page.height > 0 else { return sheet }
        let scale = min(sheet.width / page.width, sheet.height / page.height)
        let size = CGSize(width: page.width * scale, height: page.height * scale)
        return CGRect(
            x: sheet.midX - size.width / 2, y: sheet.midY - size.height / 2, width: size.width,
            height: size.height)
    }

    override func draw(_ dirtyRect: NSRect) {
        guard let context = NSGraphicsContext.current?.cgContext else { return }
        for index in pages.indices {
            let sheetRect = rectForPage(index + 1)
            guard sheetRect.intersects(dirtyRect) else { continue }
            let page = pages[index]
            let area = max(page.width * page.height, 1)
            let scale = min(Self.pixelsPerInch / 72, (Self.maximumPixels / area).squareRoot())
            guard let image = try? document.render(page: index, scale: scale).makeImage() else { continue }
            let target = Self.target(for: page.size, onSheet: sheetRect)
            context.saveGState()
            context.translateBy(x: target.minX, y: target.maxY)
            context.scaleBy(x: 1, y: -1)
            context.draw(image, in: CGRect(origin: .zero, size: target.size))
            context.restoreGState()
        }
    }
}

/// Shows the system's print panel for a document.
enum DocumentPrinter {
    static func print(_ session: DocumentSession) {
        guard let document = session.document, !session.pages.isEmpty else { return }
        guard let info = NSPrintInfo.shared.copy() as? NSPrintInfo else { return }
        info.topMargin = 0
        info.bottomMargin = 0
        info.leftMargin = 0
        info.rightMargin = 0
        info.horizontalPagination = .clip
        info.verticalPagination = .clip
        // A wide first page suggests landscape; the user can change it.
        if let first = session.pages.first {
            info.orientation = first.width > first.height ? .landscape : .portrait
        }
        let view = DocumentPrintView(document: document, pages: session.pages, sheet: info.paperSize)
        let operation = NSPrintOperation(view: view, printInfo: info)
        operation.jobTitle = session.title
        operation.showsPrintPanel = true
        operation.showsProgressPanel = true
        if let window = NSApp.keyWindow {
            operation.runModal(for: window, delegate: nil, didRun: nil, contextInfo: nil)
        } else {
            operation.run()
        }
    }
}
