import Foundation

/// A PDF dragged from Finder onto a window.
nonisolated enum FileDrop {
    /// The one local PDF file being dropped, or nil for anything else:
    /// several files, a folder, a missing file, another kind of file or a
    /// web address. The file is only read, never moved or changed.
    static func singlePDF(_ urls: [URL]) -> URL? {
        guard urls.count == 1, let url = urls.first, url.isFileURL,
            url.pathExtension.lowercased() == "pdf"
        else { return nil }
        var isFolder: ObjCBool = false
        guard FileManager.default.fileExists(atPath: url.path, isDirectory: &isFolder), !isFolder.boolValue
        else { return nil }
        return url
    }
}
