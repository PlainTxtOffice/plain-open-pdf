import Foundation
import ImageIO
import Testing
import UniformTypeIdentifiers

@testable import PlainOpenPDF

/// Opens, draws and reads a set of real PDFs and records how long each step
/// takes. The PDFs are not in the repository: put them in `/tmp/pop-pdf-set`
/// on the Mac, which the Simulator can read, and read the results from
/// `results-ios.tsv` in that folder, with each file's first page as a PNG in
/// `pages-ios`. Without that folder the test is not run.
struct PDFSetTests {
    static let folder = URL(fileURLWithPath: "/tmp/pop-pdf-set")

    /// Pixels for each point: about what a page shown at the screen's width needs.
    static let renderScale = 2.0

    static var files: [URL] {
        let found = try? FileManager.default.contentsOfDirectory(at: folder, includingPropertiesForKeys: nil)
        return (found ?? [])
            .filter { $0.pathExtension.lowercased() == "pdf" }
            .sorted { $0.lastPathComponent < $1.lastPathComponent }
    }

    @Test(.enabled(if: !files.isEmpty))
    func opensDrawsAndReadsEveryPDFInTheSet() async throws {
        let engine = NativePDFEngine()
        let clock = ContinuousClock()
        var lines = ["file\tMB\tpages\topen ms\tfootprint MB\tpage\tdraw ms\tpixels\tOCR ms\tOCR characters"]
        var failures = 0

        for file in Self.files {
            let size = (try? file.resourceValues(forKeys: [.fileSizeKey]).fileSize) ?? 0
            let megabytes = size / 1_000_000
            var result: Result<any PDFDocumentHandle, OpenFailure> = .failure(.invalid)
            let opening = await clock.measure { result = await engine.open(url: file, password: nil) }
            guard case .success(let document) = result else {
                failures += 1
                lines.append("\(file.lastPathComponent)\t\(megabytes)\t\t\t\t\t\(result)")
                continue
            }
            let footprint = Self.footprintMegabytes()
            let last = document.pageSizes.count - 1
            var pages = [0, last / 2, last]
            pages = pages.enumerated().filter { !pages[..<$0.offset].contains($0.element) }.map(\.element)
            for page in pages {
                var image: PageImage?
                let drawing = await clock.measure {
                    image = await document.render(page: page, scale: Self.renderScale)
                }
                var text: String?
                let reading = await clock.measure { text = await document.recognize(page: page) }
                if image == nil { failures += 1 }
                if page == 0, let image { Self.savePNG(image, named: file.deletingPathExtension().lastPathComponent) }
                let columns: [String] = [
                    file.lastPathComponent,
                    "\(megabytes)",
                    "\(document.pageSizes.count)",
                    "\(opening.milliseconds)",
                    "\(footprint)",
                    "\(page + 1)",
                    image == nil ? "failed" : "\(drawing.milliseconds)",
                    image.map { "\($0.width)x\($0.height)" } ?? "",
                    text == nil ? "failed" : "\(reading.milliseconds)",
                    text.map { "\($0.count)" } ?? "",
                ]
                lines.append(columns.joined(separator: "\t"))
            }
        }

        let report = lines.joined(separator: "\n") + "\n"
        try report.write(to: Self.folder.appendingPathComponent("results-ios.tsv"), atomically: true, encoding: .utf8)
        #expect(failures == 0, "pages or files failed; see results-ios.tsv")
    }

    /// Notes written and saved by the iPad engine come back when the file is
    /// opened again. The saved file is kept as `notes-ios.pdf` in the folder,
    /// to open on a PC.
    @Test(.enabled(if: !files.isEmpty))
    func savesNotesInsideAPDFAndReadsThemBack() async throws {
        let original = try #require(
            Self.files.min { first, second in
                let one = (try? first.resourceValues(forKeys: [.fileSizeKey]).fileSize) ?? 0
                let other = (try? second.resourceValues(forKeys: [.fileSizeKey]).fileSize) ?? 0
                return one < other
            })
        let copy = FileManager.default.temporaryDirectory.appendingPathComponent("notes-\(UUID().uuidString).pdf")
        try FileManager.default.copyItem(at: original, to: copy)
        defer { try? FileManager.default.removeItem(at: copy) }
        let engine = NativePDFEngine()

        guard case .success(let document) = await engine.open(url: copy, password: nil) else {
            Issue.record("the copy did not open")
            return
        }
        #expect(await document.notes().isEmpty)
        #expect(await document.setNotes("Written on the iPad.\nSecond line."))
        #expect(await document.save() == .saved(leftOut: 0))

        guard case .success(let reopened) = await engine.open(url: copy, password: nil) else {
            Issue.record("the saved file did not open")
            return
        }
        #expect(await reopened.notes() == "Written on the iPad.\nSecond line.")
        #expect(reopened.pageSizes == document.pageSizes)

        let kept = Self.folder.appendingPathComponent("notes-ios.saved")
        try? FileManager.default.removeItem(at: kept)
        try FileManager.default.copyItem(at: copy, to: kept)
    }

    /// A scanned page, a picture of text without text of its own, becomes
    /// searchable and selectable once it is read. The scan is a PDF made of
    /// page images in `/tmp/pop-pdf-set/scans`; without one the test is not run.
    static var scans: [URL] {
        let folder = folder.appendingPathComponent("scans")
        let found = try? FileManager.default.contentsOfDirectory(at: folder, includingPropertiesForKeys: nil)
        return (found ?? []).filter { $0.pathExtension.lowercased() == "pdf" }
    }

    @Test(.enabled(if: !scans.isEmpty))
    func aScannedPageIsSearchableAfterItIsRead() async throws {
        let scan = try #require(Self.scans.first)
        let engine = NativePDFEngine()
        guard case .success(let document) = await engine.open(url: scan, password: nil) else {
            Issue.record("the scan did not open")
            return
        }
        // A cached reading from an earlier run would hide what is tested.
        if await document.needsRecognition(page: 0) {
            #expect(await document.words(page: 0).isEmpty)
            #expect(await document.search(page: 0, for: "the").isEmpty)
        }

        let read = await document.recognizeWords(page: 0)

        #expect((read ?? 0) > 50)
        #expect(await document.words(page: 0).count > 50)
        #expect(await !document.search(page: 0, for: "the").isEmpty)
        #expect(await !document.needsRecognition(page: 0))

        // Opened again, the file has its read text without being read again.
        guard case .success(let again) = await engine.open(url: scan, password: nil) else {
            Issue.record("the scan did not open again")
            return
        }
        #expect(await !again.search(page: 0, for: "the").isEmpty)
    }

    /// Saves a drawn page beside the results, to compare with Android's by eye.
    private static func savePNG(_ page: PageImage, named name: String) {
        let pages = folder.appendingPathComponent("pages-ios")
        try? FileManager.default.createDirectory(at: pages, withIntermediateDirectories: true)
        let url = pages.appendingPathComponent("\(name).png") as CFURL
        guard let destination = CGImageDestinationCreateWithURL(url, UTType.png.identifier as CFString, 1, nil)
        else { return }
        CGImageDestinationAddImage(destination, page.image, nil)
        CGImageDestinationFinalize(destination)
    }

    /// The memory the test process holds, in megabytes, as the system counts it.
    private static func footprintMegabytes() -> Int {
        var info = task_vm_info_data_t()
        var count = mach_msg_type_number_t(MemoryLayout<task_vm_info_data_t>.size / MemoryLayout<integer_t>.size)
        let status = withUnsafeMutablePointer(to: &info) { pointer in
            pointer.withMemoryRebound(to: integer_t.self, capacity: Int(count)) { rebound in
                task_info(mach_task_self_, task_flavor_t(TASK_VM_INFO), rebound, &count)
            }
        }
        return status == KERN_SUCCESS ? Int(info.phys_footprint / 1_000_000) : -1
    }
}

extension Duration {
    /// The duration in whole milliseconds.
    fileprivate var milliseconds: Int {
        let (seconds, attoseconds) = components
        return Int(seconds) * 1000 + Int(attoseconds / 1_000_000_000_000_000)
    }
}
