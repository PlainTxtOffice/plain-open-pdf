import AppKit
import SwiftUI

extension FocusedValues {
    /// The document of the window in front.
    @Entry var documentSession: DocumentSession?
    /// What the menus need to know about that document.
    @Entry var documentMenuState: DocumentMenuState?
}

/// What the menus need to know about the document in front.
///
/// A menu works out which items are available when the focused value it
/// reads changes, not when something inside the session does. Reading the
/// session alone left Save unavailable after notes were typed. The window
/// publishes this value again whenever one of its facts changes.
nonisolated struct DocumentMenuState: Equatable, Sendable {
    var ready = false
    var busy = false
    var hasUnsavedChanges = false
    var canEdit = false
    var hasTextSelection = false
    var hasSelection = false
    var pageCount = 0
    var currentPage = 0
    var recognizing = false
    var canGoBack = false
    var canGoForward = false

    init() {}

    @MainActor
    init(_ session: DocumentSession?) {
        guard let session else { return }
        ready = session.phase == .ready
        busy = session.busy
        hasUnsavedChanges = session.hasUnsavedChanges
        canEdit = session.canEdit
        hasTextSelection = session.selection != nil
        hasSelection = session.selection != nil || session.regionSelection != nil
        pageCount = session.pages.count
        currentPage = session.currentPage
        recognizing = session.recognition != nil
        canGoBack = !session.backPages.isEmpty
        canGoForward = !session.forwardPages.isEmpty
    }
}

extension View {
    /// Tells the menus about the document of this window, and again each
    /// time something they depend on changes.
    func publishingMenuState(of session: DocumentSession?) -> some View {
        modifier(MenuStatePublisher(session: session))
    }
}

private struct MenuStatePublisher: ViewModifier {
    let session: DocumentSession?

    func body(content: Content) -> some View {
        content
            .focusedSceneValue(\.documentSession, session)
            .focusedSceneValue(\.documentMenuState, DocumentMenuState(session))
    }
}

/// File menu: Open, Save, Save As and Properties.
struct FileCommands: Commands {
    @Bindable var settings: AppSettings
    @Environment(\.openWindow) private var openWindow
    @FocusedValue(\.documentSession) private var session
    @FocusedValue(\.documentMenuState) private var menuState

    private var state: DocumentMenuState { menuState ?? DocumentMenuState() }

    var body: some Commands {
        CommandGroup(replacing: .newItem) {
            Button("Open…") {
                for url in OpenPanel.choosePDFs() {
                    openWindow(value: url)
                }
            }
            .keyboardShortcut("o")
        }
        CommandGroup(replacing: .saveItem) {
            Button("Save") {
                if let session {
                    Task { await session.save() }
                }
            }
            .keyboardShortcut("s")
            .disabled(!state.hasUnsavedChanges || state.busy)
            Button("Save As…") {
                guard let session,
                    let destination = SavePanel.chooseDestination(suggesting: session.url.lastPathComponent)
                else { return }
                Task { await session.save(to: destination) }
            }
            .keyboardShortcut("s", modifiers: [.command, .shift])
            .disabled(!state.ready)
            Button("Save as One Continuous Page…") {
                guard let session,
                    let choice = SavePanel.chooseContinuousPageDestination(for: session.url)
                else { return }
                Task {
                    let saved = await session.saveContinuousPage(
                        to: choice.url, trimmingBlankSpace: choice.trimmingBlankSpace)
                    if saved { openWindow(value: choice.url) }
                }
            }
            .disabled(!state.ready || state.busy)
            Divider()
            Button("Properties…") { session?.showingProperties = true }
                .keyboardShortcut("i")
                .disabled(!state.ready)
            Divider()
            Toggle("Remember Passwords", isOn: $settings.rememberPasswords)
            Button("Forget Saved Passwords…") { PasswordCommands.forgetAll(settings: settings) }
        }
        CommandGroup(replacing: .printItem) {
            Button("Print…") {
                if let session { DocumentPrinter.print(session) }
            }
            .keyboardShortcut("p")
            .disabled(!state.ready)
        }
    }
}

/// Edit, Tools, View and Go menus for the document in front.
struct ViewerCommands: Commands {
    @FocusedValue(\.documentSession) private var session
    @FocusedValue(\.documentMenuState) private var menuState

    private var state: DocumentMenuState { menuState ?? DocumentMenuState() }
    private var canEdit: Bool { state.canEdit }
    private var hasSelection: Bool { state.hasSelection }

    var body: some Commands {
        CommandGroup(after: .textEditing) {
            Button("Find…") { session?.findRequest += 1 }
                .keyboardShortcut("f")
            Button("Find Next") { session?.showNextHit() }
                .keyboardShortcut("g")
            Button("Find Previous") { session?.showPreviousHit() }
                .keyboardShortcut("g", modifiers: [.command, .shift])
        }
        CommandGroup(after: .pasteboard) {
            Divider()
            Button("Remove Selected Content") { session?.removeSelectedContent() }
                .keyboardShortcut(.delete, modifiers: .command)
                .disabled(!canEdit || !hasSelection)
            Button("Replace Selected Text…") { session?.beginReplacingSelectedText() }
                .disabled(!canEdit || !state.hasTextSelection)
        }
        CommandMenu("Pages") {
            Button("Insert Blank Page Before") { session?.insertBlankPage(afterCurrent: false) }
                .disabled(!canEdit)
            Button("Insert Blank Page After") { session?.insertBlankPage(afterCurrent: true) }
                .disabled(!canEdit)
            Button("Delete Page") {
                if let session { session.deletePage(session.currentPage) }
            }
            .disabled(!canEdit || state.pageCount <= 1)
            Divider()
            Button("Rotate Page Clockwise") { session?.rotateCurrentPageClockwise() }
                .keyboardShortcut("r")
                .disabled(!canEdit)
            Button("Move Page Up") {
                if let session { session.movePage(session.currentPage, to: session.currentPage - 1) }
            }
            .disabled(!canEdit || state.currentPage <= 0)
            Button("Move Page Down") {
                if let session { session.movePage(session.currentPage, to: session.currentPage + 1) }
            }
            .disabled(!canEdit || state.currentPage >= state.pageCount - 1)
            Divider()
            Button("Add Bookmark…") { session?.beginAddingBookmark() }
                .keyboardShortcut("d")
                .disabled(!canEdit)
        }
        CommandMenu("Tools") {
            Button("Recognize Text on This Page") { session?.recognizeCurrentPage() }
                .disabled(state.recognizing || !state.ready)
            Button("Recognize Text on All Pages") { session?.recognizeAllPages() }
                .disabled(state.recognizing || !state.ready)
            Button("Stop Recognizing Text") { session?.stopRecognizing() }
                .disabled(!state.recognizing)
        }
        CommandGroup(after: .toolbar) {
            Button("Zoom In") { session?.zoomIn() }
                .keyboardShortcut("+")
            Button("Zoom Out") { session?.zoomOut() }
                .keyboardShortcut("-")
            Button("Actual Size") { session?.zoom = .custom(1) }
                .keyboardShortcut("0")
            Button("Fit Width") { session?.zoom = .fitWidth }
                .keyboardShortcut("1")
            Button("Fit Page") { session?.zoom = .fitPage }
                .keyboardShortcut("2")
            Divider()
        }
        CommandMenu("Go") {
            Button("Back") { session?.goBack() }
                .keyboardShortcut("[")
                .disabled(!state.canGoBack)
            Button("Forward") { session?.goForward() }
                .keyboardShortcut("]")
                .disabled(!state.canGoForward)
            Divider()
            Button("Next Page") { session?.goToNextPage() }
                .keyboardShortcut(.rightArrow, modifiers: .command)
            Button("Previous Page") { session?.goToPreviousPage() }
                .keyboardShortcut(.leftArrow, modifiers: .command)
            Divider()
            Button("First Page") { session?.goToFirstPage() }
                .keyboardShortcut(.upArrow, modifiers: .command)
            Button("Last Page") { session?.goToLastPage() }
                .keyboardShortcut(.downArrow, modifiers: .command)
        }
    }
}

/// About in the app menu; Help menu: Keyboard Shortcuts, feedback, the
/// Privacy Policy and the Terms of Service.
struct HelpCommands: Commands {
    @FocusedValue(\.documentSession) private var session
    @Environment(\.openURL) private var openURL
    @Environment(\.openWindow) private var openWindow

    var body: some Commands {
        CommandGroup(replacing: .appInfo) {
            Button("About PlainOpenPDF") { openWindow(id: AboutWindow.id) }
        }
        CommandGroup(replacing: .help) {
            Button("Keyboard Shortcuts") { openWindow(id: KeyboardShortcuts.windowID) }
                .keyboardShortcut("/")
            Divider()
            Button("Send Feedback…") {
                if let session {
                    session.showingFeedback = true
                } else {
                    openWindow(id: FeedbackWindow.id)
                }
            }
            Divider()
            Button("Privacy Policy") {
                if let url = Feedback.privacyURL { openURL(url) }
            }
            Button("Terms of Service") {
                if let url = Feedback.termsURL { openURL(url) }
            }
        }
    }
}

/// Feedback in a window of its own, for when no document is open.
enum FeedbackWindow {
    static let id = "feedback"
}

/// Asks before forgetting every saved PDF password.
enum PasswordCommands {
    static func forgetAll(settings: AppSettings) {
        let alert = NSAlert()
        alert.messageText = String(localized: "Forget Saved Passwords?")
        alert.informativeText = String(
            localized: """
                Every PDF password saved in the Keychain on this Mac is deleted. Protected PDFs ask for \
                their password again.
                """)
        alert.addButton(withTitle: String(localized: "Forget"))
        alert.addButton(withTitle: String(localized: "Cancel"))
        guard alert.runModal() == .alertFirstButtonReturn else { return }
        let count = settings.passwords.forgetAll()
        let done = NSAlert()
        done.messageText = String(localized: "Forgot \(count) saved passwords.")
        done.runModal()
    }
}
