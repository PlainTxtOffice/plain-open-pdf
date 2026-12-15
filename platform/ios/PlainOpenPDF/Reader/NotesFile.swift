import SwiftUI
import UniformTypeIdentifiers

/// The notes as a plain text file, for Export Notes in the More menu.
nonisolated struct NotesFile: FileDocument {
    static let readableContentTypes: [UTType] = [.plainText]

    var text: String

    init(text: String) {
        self.text = text
    }

    init(configuration: ReadConfiguration) throws {
        text = String(decoding: configuration.file.regularFileContents ?? Data(), as: UTF8.self)
    }

    /// What the exported file holds: the notes as UTF-8 text.
    var contents: Data {
        Data(text.utf8)
    }

    func fileWrapper(configuration: WriteConfiguration) throws -> FileWrapper {
        FileWrapper(regularFileWithContents: contents)
    }
}
