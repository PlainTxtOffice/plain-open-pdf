import AppKit
import SwiftUI

extension FocusedValues {
    /// The document of the window in front.
    @Entry var documentSession: DocumentSession?
}

/// File menu: Open, Save, Save As and Properties.
struct FileCommands: Commands {
    @Bindable var settings: AppSettings
    @Environment(\.openWindow) private var openWindow
    @FocusedValue(\.documentSession) private var session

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
            .disabled(session?.hasUnsavedChanges != true || session?.busy == true)
            Button("Save As…") {
                guard let session,
                    let destination = SavePanel.chooseDestination(suggesting: session.url.lastPathComponent)
                else { return }
                Task { await session.save(to: destination) }
            }
            .keyboardShortcut("s", modifiers: [.command, .shift])
            .disabled(session?.phase != .ready)
            Divider()
            Button("Properties…") { session?.showingProperties = true }
                .keyboardShortcut("i")
                .disabled(session?.phase != .ready)
            Divider()
            Toggle("Remember Passwords", isOn: $settings.rememberPasswords)
            Button("Forget Saved Passwords…") { PasswordCommands.forgetAll(settings: settings) }
        }
        CommandGroup(replacing: .printItem) {
            Button("Print…") {
                if let session { DocumentPrinter.print(session) }
            }
            .keyboardShortcut("p")
            .disabled(session?.phase != .ready)
        }
    }
}

/// Edit, Tools, View and Go menus for the document in front.
struct ViewerCommands: Commands {
    @FocusedValue(\.documentSession) private var session

    private var canEdit: Bool { session?.canEdit == true }
    private var hasSelection: Bool { session?.selection != nil || session?.regionSelection != nil }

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
                .disabled(!canEdit || session?.selection == nil)
        }
        CommandMenu("Pages") {
            Button("Insert Blank Page Before") { session?.insertBlankPage(afterCurrent: false) }
                .disabled(!canEdit)
            Button("Insert Blank Page After") { session?.insertBlankPage(afterCurrent: true) }
                .disabled(!canEdit)
            Button("Delete Page") {
                if let session { session.deletePage(session.currentPage) }
            }
            .disabled(!canEdit || (session?.pages.count ?? 0) <= 1)
            Divider()
            Button("Rotate Page Clockwise") { session?.rotateCurrentPageClockwise() }
                .keyboardShortcut("r")
                .disabled(!canEdit)
            Button("Move Page Up") {
                if let session { session.movePage(session.currentPage, to: session.currentPage - 1) }
            }
            .disabled(!canEdit || (session?.currentPage ?? 0) <= 0)
            Button("Move Page Down") {
                if let session { session.movePage(session.currentPage, to: session.currentPage + 1) }
            }
            .disabled(!canEdit || (session?.currentPage ?? 0) >= (session?.pages.count ?? 0) - 1)
            Divider()
            Button("Add Bookmark…") { session?.beginAddingBookmark() }
                .keyboardShortcut("d")
                .disabled(!canEdit)
        }
        CommandMenu("Tools") {
            Button("Recognize Text on This Page") { session?.recognizeCurrentPage() }
                .disabled(session?.recognition != nil || session?.phase != .ready)
            Button("Recognize Text on All Pages") { session?.recognizeAllPages() }
                .disabled(session?.recognition != nil || session?.phase != .ready)
            Button("Stop Recognizing Text") { session?.stopRecognizing() }
                .disabled(session?.recognition == nil)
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
                .disabled(session?.backPages.isEmpty != false)
            Button("Forward") { session?.goForward() }
                .keyboardShortcut("]")
                .disabled(session?.forwardPages.isEmpty != false)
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

/// Help menu: feedback, the Privacy Policy and the Terms of Service.
struct HelpCommands: Commands {
    @FocusedValue(\.documentSession) private var session
    @Environment(\.openURL) private var openURL
    @Environment(\.openWindow) private var openWindow

    var body: some Commands {
        CommandGroup(replacing: .help) {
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
