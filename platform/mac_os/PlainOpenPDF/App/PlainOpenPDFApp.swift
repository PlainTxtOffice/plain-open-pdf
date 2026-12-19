import AppKit
import SwiftUI
import UniformTypeIdentifiers

@main
struct PlainOpenPDFApp: App {
    @NSApplicationDelegateAdaptor(AppDelegate.self) private var appDelegate
    @State private var openRequests = OpenRequests()
    @State private var settings = AppSettings()

    var body: some Scene {
        WindowGroup(for: URL.self) { $url in
            DocumentWindow(url: $url)
                .environment(openRequests)
                .environment(settings)
                .onAppear { appDelegate.openRequests = openRequests }
        }
        .commands {
            FileCommands(settings: settings)
            ViewerCommands()
            HelpCommands()
        }
        Window("Send Feedback", id: FeedbackWindow.id) {
            FeedbackSheet()
        }
        .windowResizability(.contentSize)
        Window("About PlainOpenPDF", id: AboutWindow.id) {
            AboutView()
        }
        .windowResizability(.contentSize)
        Window("Keyboard Shortcuts", id: KeyboardShortcuts.windowID) {
            KeyboardShortcutsView()
        }
        Settings {
            SettingsView()
                .environment(settings)
        }
    }
}

/// Files the system asked the app to open (Finder, Open With, Dock drops),
/// waiting for a window to take them.
@Observable
final class OpenRequests {
    private(set) var pending: [URL] = []

    func add(_ urls: [URL]) {
        pending.append(contentsOf: urls)
    }

    /// Hands out the next file, or nil when none waits.
    func take() -> URL? {
        pending.isEmpty ? nil : pending.removeFirst()
    }
}

final class AppDelegate: NSObject, NSApplicationDelegate {
    /// Files that arrived before the first window appeared.
    private var early: [URL] = []

    var openRequests: OpenRequests? {
        didSet {
            guard let openRequests, !early.isEmpty else { return }
            openRequests.add(early)
            early = []
        }
    }

    func application(_ application: NSApplication, open urls: [URL]) {
        if let openRequests {
            openRequests.add(urls)
        } else {
            early.append(contentsOf: urls)
        }
    }

    func applicationShouldTerminateAfterLastWindowClosed(_ sender: NSApplication) -> Bool {
        false
    }

    /// Asks before quitting while a window holds unsaved changes, and
    /// offers to save them first.
    func applicationShouldTerminate(_ sender: NSApplication) -> NSApplication.TerminateReply {
        let guards = sender.windows
            .filter { $0.isVisible && $0.isDocumentEdited }
            .compactMap { $0.delegate as? CloseGuard }
        guard !guards.isEmpty else { return .terminateNow }
        let alert = NSAlert()
        if guards.count == 1 {
            alert.messageText = String(
                localized: "Do you want to save the changes made to “\(guards[0].name)”?")
            alert.addButton(withTitle: String(localized: "Save"))
        } else {
            alert.messageText = String(
                localized: "\(guards.count) open PDFs have changes that are not saved. Save them before quitting?")
            alert.addButton(withTitle: String(localized: "Save All"))
        }
        alert.informativeText = String(localized: "Your changes will be lost if you don’t save them.")
        alert.addButton(withTitle: String(localized: "Cancel"))
        let discard = alert.addButton(withTitle: String(localized: "Don’t Save"))
        discard.keyEquivalent = "d"
        discard.keyEquivalentModifierMask = .command
        switch alert.runModal() {
        case .alertFirstButtonReturn:
            Task {
                // A save that fails says why in its window, and the app stays open.
                var allSaved = true
                for closeGuard in guards where await closeGuard.save?() != true {
                    allSaved = false
                }
                sender.reply(toApplicationShouldTerminate: allSaved)
            }
            return .terminateLater
        case .alertThirdButtonReturn:
            return .terminateNow
        default:
            return .terminateCancel
        }
    }
}

/// Shows the system's open panel for PDF files.
enum OpenPanel {
    static func choosePDFs() -> [URL] {
        let panel = NSOpenPanel()
        panel.allowedContentTypes = [.pdf]
        panel.allowsMultipleSelection = true
        panel.canChooseDirectories = false
        return panel.runModal() == .OK ? panel.urls : []
    }
}
