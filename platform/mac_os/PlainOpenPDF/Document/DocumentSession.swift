import CoreGraphics
import Foundation
import Observation

/// How the pages are sized in the window.
nonisolated enum ZoomMode: Equatable, Sendable {
    case fitWidth
    case fitPage
    /// A fixed scale, where 1 shows a point of the page as a point on screen.
    case custom(Double)
}

/// A request for the page view to show a place in the document.
struct NavigationRequest: Equatable {
    /// Goes up with every request, so the same place can be asked for twice.
    var id: Int
    var page: Int
    /// Distance from the top of the displayed page, in points, or nil for
    /// the top of the page.
    var top: Double?
}

/// What the user must decide or be told about a link they clicked.
enum LinkPrompt: Equatable, Identifiable {
    /// Ask before opening an address outside the app.
    case confirmOpen(URL)
    /// The link leads somewhere the app does not go.
    case refused(String)

    var id: String {
        switch self {
        case .confirmOpen(let url): "open:\(url.absoluteString)"
        case .refused(let target): "refused:\(target)"
        }
    }
}

/// Words chosen on one page, by their place in the page's reading order.
struct TextSelection: Equatable {
    var page: Int
    var words: ClosedRange<Int>
}

/// How far a text recognition run has come.
struct RecognitionProgress: Equatable {
    var done: Int
    var total: Int
}

/// One open PDF and the state of its window.
@Observable
final class DocumentSession {
    enum Phase: Equatable {
        case loading
        case passwordNeeded(wrong: Bool)
        case failed(String)
        case ready
    }

    nonisolated static let minimumScale = 0.1
    nonisolated static let maximumScale = 8.0

    // The extensions in DocumentSession+Text.swift and +Editing.swift change
    // these, so their setters are not private.
    var url: URL
    var phase: Phase = .loading
    var document: EngineDocument?
    var summary: DocumentSummary?
    var pages: [PageInfo] = []
    var outline: [OutlineEntry] = []

    // Editing.
    /// Whether the pages, bookmarks or properties have unsaved changes.
    var isDirty = false
    /// Goes up when what the pages show changes, so views draw them again.
    var renderRevision = 0
    /// The notes kept inside the PDF, as the user is editing them.
    var notesText = ""
    /// A rectangle of a page chosen for removing what it shows.
    var regionSelection: RegionSelection?
    /// The text run the user is replacing, while the sheet is open.
    var replacement: ReplacementRequest?
    /// Whether an edit or a save is running.
    var busy = false
    var showingProperties = false
    var bookmarkEdit: BookmarkEdit?
    /// The notes as the file holds them. Observed, so the window stops
    /// showing unsaved changes when a save stores the notes.
    var savedNotesText = ""
    @ObservationIgnored var redactionCount = 0
    @ObservationIgnored var password: String?

    /// The page the view shows most of; the page view keeps it current.
    var currentPage = 0
    var zoom: ZoomMode = .fitWidth
    /// The scale the page view is using now; the page view keeps it current.
    var scale = 1.0
    private(set) var navigation: NavigationRequest?
    var linkPrompt: LinkPrompt?

    // Search. The extension in DocumentSession+Text.swift changes these.
    var searchQuery = ""
    var searchHits: [SearchHit] = []
    var currentHit: Int?
    var searching = false
    /// Goes up when the user asks for the search field.
    var findRequest = 0

    // Text recognition and selection.
    var recognizedWords: [Int: [TextWord]] = [:]
    var recognition: RecognitionProgress?
    /// Goes up when a page's words change, so views read them again.
    var textRevision = 0
    var selection: TextSelection?
    /// A message for the user, shown once.
    var notice: String?

    @ObservationIgnored var fingerprint: String?
    @ObservationIgnored var searchTask: Task<Void, Never>?
    @ObservationIgnored var recognitionTask: Task<Void, Never>?
    @ObservationIgnored var wordCache: [Int: [TextWord]] = [:]
    @ObservationIgnored var hitIndexesByPage: [Int: [Int]] = [:]

    /// Pages left by a jump, for Back, and pages Back left, for Forward.
    var backPages: [Int] = []
    var forwardPages: [Int] = []
    var showingFeedback = false

    @ObservationIgnored private let loader: any DocumentLoading
    @ObservationIgnored private let settings: AppSettings?
    @ObservationIgnored private var thumbnails: [Int: CGImage] = [:]

    init(url: URL, loader: any DocumentLoading = EngineDocumentLoader(), settings: AppSettings? = nil) {
        self.url = url
        self.loader = loader
        self.settings = settings
    }

    var title: String {
        url.deletingPathExtension().lastPathComponent
    }

    /// Opens the file, with a password when the user has given one.
    func open(password: String? = nil) async {
        phase = .loading
        // A remembered password is tried first; one that no longer opens the
        // file is forgotten and the user is asked.
        if password == nil, let settings, settings.rememberPasswords,
            let remembered = settings.passwords.password(for: url)
        {
            if (try? await loader.load(url: url, password: remembered)) != nil {
                await open(password: remembered)
                return
            }
            settings.passwords.forget(url)
        }
        do {
            let loaded = try await loader.load(url: url, password: password)
            if let password, let settings, settings.rememberPasswords {
                settings.passwords.remember(password, for: url)
            }
            document = loaded.document
            summary = loaded.summary
            pages = loaded.pages
            outline = loaded.outline
            fingerprint = loaded.fingerprint
            self.password = password
            notesText = loaded.notes
            savedNotesText = loaded.notes
            isDirty = false
            regionSelection = nil
            renderRevision += 1
            recognizedWords = loaded.recognized
            wordCache = [:]
            selection = nil
            textRevision += 1
            thumbnails = [:]
            let page = settings?.readingPage(for: url) ?? currentPage
            if !pages.isEmpty {
                show(page: min(page, pages.count - 1), top: nil)
            }
            phase = .ready
        } catch EngineError.passwordRequired {
            phase = .passwordNeeded(wrong: password != nil)
        } catch EngineError.wrongPassword {
            phase = .passwordNeeded(wrong: true)
        } catch let error as EngineError {
            phase = .failed(Self.message(for: error))
        } catch {
            phase = .failed(error.localizedDescription)
        }
    }

    static func message(for error: EngineError) -> String {
        switch error {
        case .passwordRequired, .wrongPassword:
            String(localized: "The PDF needs its password.")
        case .closed:
            String(localized: "The document is no longer open.")
        case .engineFault:
            String(localized: "The PDF is damaged in a way PlainOpenPDF cannot read.")
        case .failed(let message):
            message
        }
    }

    // MARK: Navigation

    func rememberPage() {
        guard phase == .ready, pages.indices.contains(currentPage) else { return }
        settings?.rememberPage(currentPage, for: url)
    }

    /// Shows a page, clamped to the document.
    func go(toPage page: Int, top: Double? = nil) {
        guard !pages.isEmpty else { return }
        let target = min(max(page, 0), pages.count - 1)
        if target != currentPage {
            backPages.append(currentPage)
            forwardPages = []
        }
        show(page: target, top: top)
    }

    private func show(page: Int, top: Double?) {
        navigation = NavigationRequest(id: (navigation?.id ?? 0) + 1, page: page, top: top)
        currentPage = page
    }

    /// Returns to the page the last jump left.
    func goBack() {
        guard let page = backPages.popLast() else { return }
        forwardPages.append(currentPage)
        show(page: min(page, max(pages.count - 1, 0)), top: nil)
    }

    func goForward() {
        guard let page = forwardPages.popLast() else { return }
        backPages.append(currentPage)
        show(page: min(page, max(pages.count - 1, 0)), top: nil)
    }

    func goToNextPage() { go(toPage: currentPage + 1) }
    func goToPreviousPage() { go(toPage: currentPage - 1) }
    func goToFirstPage() { go(toPage: 0) }
    func goToLastPage() { go(toPage: pages.count - 1) }

    /// Shows the place a bookmark or a link leads to.
    func go(toPage page: Int, view: DestinationView?) {
        guard pages.indices.contains(page) else { return }
        var top: Double?
        if let view, let pageTop = view.top ?? view.area?.top {
            let info = pages[page]
            top = Double(info.displayPoint(pageX: view.left ?? info.cropBox.left, pageY: pageTop).y)
        }
        go(toPage: page, top: top)
    }

    // MARK: Zoom

    func zoomIn() { setScale(scale * 1.25) }
    func zoomOut() { setScale(scale / 1.25) }

    func setScale(_ value: Double) {
        zoom = .custom(min(max(value, Self.minimumScale), Self.maximumScale))
    }

    // MARK: Links

    /// Acts on a link the user clicked. Only places inside the document are
    /// shown without asking; an address outside the app is opened after the
    /// user agrees, and only over http, https or mailto; a link to another
    /// file or a program is never followed.
    func activate(_ link: PageLink) {
        switch link.kind {
        case .page:
            if let page = link.page { go(toPage: page, view: link.view) }
        case .named:
            activateNamedAction(link.name ?? "")
        case .uri:
            linkPrompt = Self.prompt(forAddress: link.uri ?? "")
        case .remote, .launch:
            linkPrompt = .refused(Self.shortened(link.file ?? ""))
        }
    }

    private func activateNamedAction(_ name: String) {
        switch name {
        case "NextPage": goToNextPage()
        case "PrevPage": goToPreviousPage()
        case "FirstPage": goToFirstPage()
        case "LastPage": goToLastPage()
        default: break
        }
    }

    /// The schemes a link in a PDF may open outside the app.
    static let openedSchemes: Set<String> = ["http", "https", "mailto"]

    static func prompt(forAddress address: String) -> LinkPrompt {
        var text = address.trimmingCharacters(in: .whitespacesAndNewlines)
        if text.lowercased().hasPrefix("www.") {
            text = "https://" + text
        }
        guard let url = URL(string: text), let scheme = url.scheme?.lowercased(),
            openedSchemes.contains(scheme)
        else {
            return .refused(shortened(address))
        }
        return .confirmOpen(url)
    }

    /// A link's target cut to a length that fits a message.
    static func shortened(_ text: String) -> String {
        text.count > 200 ? String(text.prefix(200)) + "…" : text
    }

    // MARK: Thumbnails

    /// Forgets the page images kept for the sidebar, after an edit.
    func resetThumbnails() {
        thumbnails = [:]
    }

    /// A small image of a page, rendered once and kept.
    func thumbnail(forPage page: Int, maximumSide: Double = 220) async -> CGImage? {
        if let kept = thumbnails[page] { return kept }
        guard let document, pages.indices.contains(page) else { return nil }
        let info = pages[page]
        let scale = maximumSide / max(info.width, info.height, 1)
        let pixels = await PageRendering.pixels(document: document, page: page, scale: scale, region: nil)
        guard let image = pixels?.makeImage() else { return nil }
        thumbnails[page] = image
        return image
    }
}

/// Renders pages off the main actor.
nonisolated enum PageRendering {
    @concurrent
    static func pixels(
        document: EngineDocument, page: Int, scale: Double, region: PixelRegion?
    ) async -> RenderedPixels? {
        try? document.render(page: page, scale: scale, region: region)
    }

    @concurrent
    static func links(document: EngineDocument, page: Int) async -> [PageLink] {
        (try? document.links(page: page)) ?? []
    }
}
