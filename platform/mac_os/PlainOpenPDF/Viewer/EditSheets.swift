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

/// Marks the window as holding unsaved changes: the dot in its close
/// button, which also lets the app ask before quitting.
struct EditedWindowMark: NSViewRepresentable {
    let edited: Bool

    func makeNSView(context: Context) -> NSView {
        NSView()
    }

    func updateNSView(_ view: NSView, context: Context) {
        view.window?.isDocumentEdited = edited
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
}
