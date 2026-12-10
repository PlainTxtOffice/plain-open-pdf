import AppKit
import SwiftUI
import UniformTypeIdentifiers

/// Asks for the text that replaces a run of text on a page.
struct ReplaceTextSheet: View {
    let request: ReplacementRequest
    let apply: (String) -> Void
    @Environment(\.dismiss) private var dismiss
    @State private var text = ""

    var body: some View {
        VStack(alignment: .leading, spacing: 12) {
            Text("Replace Text")
                .font(.headline)
            Text("The new text stays on one line. Longer text is made smaller to fit.")
                .foregroundStyle(.secondary)
                .fixedSize(horizontal: false, vertical: true)
            TextField("Text", text: $text)
                .onSubmit(confirm)
            HStack {
                Spacer()
                Button("Cancel", role: .cancel) { dismiss() }
                    .keyboardShortcut(.cancelAction)
                Button("Replace", action: confirm)
                    .keyboardShortcut(.defaultAction)
                    .disabled(text == request.span.text)
            }
        }
        .padding(20)
        .frame(width: 420)
        .onAppear { text = request.span.text }
    }

    private func confirm() {
        apply(text)
        dismiss()
    }
}

/// Asks for a bookmark's title.
struct BookmarkSheet: View {
    let edit: BookmarkEdit
    let apply: (String) -> Void
    @Environment(\.dismiss) private var dismiss
    @State private var title = ""

    var body: some View {
        VStack(alignment: .leading, spacing: 12) {
            Text(edit.index == nil ? "Add Bookmark" : "Rename Bookmark")
                .font(.headline)
            TextField("Title", text: $title)
                .onSubmit(confirm)
            HStack {
                Spacer()
                Button("Cancel", role: .cancel) { dismiss() }
                    .keyboardShortcut(.cancelAction)
                Button(edit.index == nil ? "Add" : "Rename", action: confirm)
                    .keyboardShortcut(.defaultAction)
                    .disabled(title.trimmingCharacters(in: .whitespaces).isEmpty)
            }
        }
        .padding(20)
        .frame(width: 360)
        .onAppear { title = edit.title }
    }

    private func confirm() {
        apply(title)
        dismiss()
    }
}

/// Shows the document's facts and lets its title, author, subject and
/// keywords be changed.
struct PropertiesSheet: View {
    let session: DocumentSession
    @Environment(\.dismiss) private var dismiss
    @State private var original: [String: String] = [:]
    @State private var values: [String: String] = [:]

    var body: some View {
        VStack(alignment: .leading, spacing: 14) {
            Text("Properties")
                .font(.headline)
            Form {
                ForEach(DocumentSession.editableInformationKeys, id: \.self) { key in
                    TextField(Self.label(for: key), text: binding(for: key))
                }
                LabeledContent("File", value: session.url.lastPathComponent)
                LabeledContent("Pages", value: "\(session.pages.count)")
                if let summary = session.summary {
                    LabeledContent("PDF Version", value: summary.version)
                    LabeledContent("Protection", value: summary.encryption ?? String(localized: "None"))
                }
                ForEach(otherKeys, id: \.self) { key in
                    LabeledContent(key, value: original[key] ?? "")
                }
            }
            HStack {
                Spacer()
                Button("Cancel", role: .cancel) { dismiss() }
                    .keyboardShortcut(.cancelAction)
                Button("Done") {
                    session.setInformation(changes)
                    dismiss()
                }
                .keyboardShortcut(.defaultAction)
            }
        }
        .padding(20)
        .frame(width: 460)
        .task {
            original = await session.information()
            values = original
        }
    }

    /// Entries the file carries that the app shows and does not edit.
    private var otherKeys: [String] {
        original.keys.filter { !DocumentSession.editableInformationKeys.contains($0) }.sorted()
    }

    private var changes: [String: String] {
        var changed: [String: String] = [:]
        for key in DocumentSession.editableInformationKeys where (values[key] ?? "") != (original[key] ?? "") {
            changed[key] = values[key] ?? ""
        }
        return changed
    }

    private func binding(for key: String) -> Binding<String> {
        Binding(get: { values[key] ?? "" }, set: { values[key] = $0 })
    }

    private static func label(for key: String) -> LocalizedStringKey {
        switch key {
        case "Title": "Title"
        case "Author": "Author"
        case "Subject": "Subject"
        default: "Keywords"
        }
    }
}

/// Shows the system's save panel for a PDF.
enum SavePanel {
    static func chooseDestination(suggesting name: String) -> URL? {
        let panel = NSSavePanel()
        panel.allowedContentTypes = [.pdf]
        panel.nameFieldStringValue = name
        panel.canCreateDirectories = true
        return panel.runModal() == .OK ? panel.url : nil
    }

    /// Asks where to save a copy with the pages joined into one tall page,
    /// and whether to leave out the blank space around each page.
    static func chooseContinuousPageDestination(for source: URL) -> (url: URL, trimmingBlankSpace: Bool)? {
        let panel = NSSavePanel()
        panel.allowedContentTypes = [.pdf]
        panel.nameFieldStringValue = continuousPageName(for: source)
        panel.canCreateDirectories = true
        panel.message = String(
            localized: "Saves a copy with the pages joined into one tall page. The original file is not changed.")
        let trim = NSButton(
            checkboxWithTitle: String(localized: "Trim blank space above and below each page"),
            target: nil, action: nil)
        trim.state = .on
        let accessory = NSStackView(views: [trim])
        accessory.edgeInsets = NSEdgeInsets(top: 8, left: 20, bottom: 8, right: 20)
        panel.accessoryView = accessory
        guard panel.runModal() == .OK, let url = panel.url else { return nil }
        return (url, trim.state == .on)
    }

    /// The file name suggested for a continuous-page copy of a file.
    static func continuousPageName(for source: URL) -> String {
        "\(source.deletingPathExtension().lastPathComponent) - continuous.pdf"
    }
}

/// Marks the window as holding unsaved changes (the dot in its close
/// button, which also lets the app ask before quitting) and, when the
/// window is closed with changes unsaved, asks whether to save them.
struct EditedWindowMark: NSViewRepresentable {
    let edited: Bool
    /// The file's name, for the question.
    let name: String
    /// Saves the document and says whether that worked.
    let save: @MainActor () async -> Bool

    func makeCoordinator() -> CloseGuard {
        CloseGuard()
    }

    func makeNSView(context: Context) -> NSView {
        NSView()
    }

    func updateNSView(_ view: NSView, context: Context) {
        let closeGuard = context.coordinator
        closeGuard.edited = edited
        closeGuard.name = name
        closeGuard.save = save
        // The view joins its window after this runs the first time.
        DispatchQueue.main.async {
            guard let window = view.window else { return }
            window.isDocumentEdited = closeGuard.edited
            closeGuard.watch(window)
        }
    }
}

/// Stands in front of the window's own delegate to ask about unsaved
/// changes before the window closes. Everything else goes to that delegate.
@MainActor
final class CloseGuard: NSObject, NSWindowDelegate {
    var edited = false
    var name = ""
    var save: (@MainActor () async -> Bool)?
    private weak var window: NSWindow?
    /// The window's own delegate. AppKit asks about it outside the main
    /// actor's checks, though always on the main thread.
    private nonisolated(unsafe) weak var original: NSWindowDelegate?
    private var asking = false
    private var decided = false

    func watch(_ window: NSWindow) {
        guard window.delegate !== self else { return }
        self.window = window
        original = window.delegate
        window.delegate = self
    }

    nonisolated override func responds(to selector: Selector!) -> Bool {
        super.responds(to: selector) || (original?.responds(to: selector) ?? false)
    }

    nonisolated override func forwardingTarget(for selector: Selector!) -> Any? {
        original
    }

    func windowShouldClose(_ sender: NSWindow) -> Bool {
        if !edited || decided {
            return original?.windowShouldClose?(sender) ?? true
        }
        if !asking { ask(in: sender) }
        return false
    }

    private func ask(in window: NSWindow) {
        asking = true
        let alert = NSAlert()
        alert.messageText = String(localized: "Do you want to save the changes made to “\(name)”?")
        alert.informativeText = String(localized: "Your changes will be lost if you don’t save them.")
        alert.addButton(withTitle: String(localized: "Save"))
        alert.addButton(withTitle: String(localized: "Cancel"))
        let discard = alert.addButton(withTitle: String(localized: "Don’t Save"))
        discard.keyEquivalent = "d"
        discard.keyEquivalentModifierMask = .command
        alert.beginSheetModal(for: window) { [weak self] response in
            Task { @MainActor in
                self?.answered(response, in: window)
            }
        }
    }

    private func answered(_ response: NSApplication.ModalResponse, in window: NSWindow) {
        asking = false
        switch response {
        case .alertFirstButtonReturn:
            Task {
                // On a failure the session says why and the window stays.
                guard await self.save?() == true else { return }
                self.close(window)
            }
        case .alertThirdButtonReturn:
            close(window)
        default:
            break
        }
    }

    private func close(_ window: NSWindow) {
        decided = true
        window.performClose(nil)
        // The window may refuse for another reason; ask again next time.
        decided = false
    }
}
