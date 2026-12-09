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

    /// Asks before quitting while a window holds unsaved changes.
    func applicationShouldTerminate(_ sender: NSApplication) -> NSApplication.TerminateReply {
        let unsaved = sender.windows.filter { $0.isVisible && $0.isDocumentEdited }.count
        guard unsaved > 0 else { return .terminateNow }
        let alert = NSAlert()
        alert.messageText = String(localized: "Quit and Lose Unsaved Changes?")
        alert.informativeText = String(
            localized: "\(unsaved) open PDFs have changes that are not saved. To keep them, cancel and save each one.")
        alert.addButton(withTitle: String(localized: "Cancel"))
        alert.addButton(withTitle: String(localized: "Quit Anyway"))
        return alert.runModal() == .alertFirstButtonReturn ? .terminateCancel : .terminateNow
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
