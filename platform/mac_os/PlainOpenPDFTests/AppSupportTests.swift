import AppKit
import CoreGraphics
import Foundation
import Synchronization
import Testing

@testable import PlainOpenPDF

/// Passwords kept in memory, in place of the Keychain.
final class MemoryPasswordStore: PasswordStore, Sendable {
    private let kept = Mutex<[String: String]>([:])

    func password(for url: URL) -> String? {
        kept.withLock { $0[url.path] }
    }

    func remember(_ password: String, for url: URL) -> Bool {
        kept.withLock { $0[url.path] = password }
        return true
    }

    func forget(_ url: URL) {
        kept.withLock { $0[url.path] = nil }
    }

    func forgetAll() -> Int {
        kept.withLock { passwords in
            let count = passwords.count
            passwords = [:]
            return count
        }
    }
}

@MainActor
struct PasswordTests {
    private func protectedFile() throws -> URL {
        let url = FileManager.default.temporaryDirectory.appendingPathComponent("locked-\(UUID().uuidString).pdf")
        let all = DocumentPermissions(
            print: true, modify: true, copy: true, annotate: true, fillForms: true,
            extractForAccessibility: true, assemble: true, printHighQuality: true)
        try SamplePDF.make().saveEncrypted(userPassword: "secret", ownerPassword: "owner", permissions: all)
            .write(to: url)
        return url
    }

    private func settings(remembering: Bool) throws -> AppSettings {
        let defaults = try #require(UserDefaults(suiteName: "tests-\(UUID().uuidString)"))
        let settings = AppSettings(defaults: defaults, passwords: MemoryPasswordStore())
        settings.rememberPasswords = remembering
        return settings
    }

    @Test func remembersNothingUntilTurnedOn() async throws {
        let url = try protectedFile()
        defer { try? FileManager.default.removeItem(at: url) }
        let settings = try settings(remembering: false)
        let fresh = try #require(UserDefaults(suiteName: "fresh-\(UUID().uuidString)"))
        #expect(AppSettings(defaults: fresh, passwords: MemoryPasswordStore()).rememberPasswords == false)
        let session = DocumentSession(url: url, settings: settings)
        await session.open(password: "secret")
        #expect(session.phase == .ready)
        #expect(settings.passwords.password(for: url) == nil)
    }

    @Test func opensWithARememberedPassword() async throws {
        let url = try protectedFile()
        defer { try? FileManager.default.removeItem(at: url) }
        let settings = try settings(remembering: true)
        let first = DocumentSession(url: url, settings: settings)
        await first.open()
        #expect(first.phase == .passwordNeeded(wrong: false))
        await first.open(password: "secret")
        #expect(settings.passwords.password(for: url) == "secret")

        let second = DocumentSession(url: url, settings: settings)
        await second.open()
        #expect(second.phase == .ready)
    }

    @Test func forgetsARememberedPasswordThatNoLongerWorks() async throws {
        let url = try protectedFile()
        defer { try? FileManager.default.removeItem(at: url) }
        let settings = try settings(remembering: true)
        settings.passwords.remember("stale", for: url)
        let session = DocumentSession(url: url, settings: settings)
        await session.open()
        #expect(session.phase == .passwordNeeded(wrong: false))
        #expect(settings.passwords.password(for: url) == nil)
        #expect(settings.passwords.forgetAll() == 0)
    }
}

struct FeedbackTests {
    @Test func draftsAnEmailWithTheAppAndSystemOnly() throws {
        let summary = Feedback.summary(
            appName: "PlainOpenPDF", version: "1.3.0", build: "7", system: "15.2.0", machine: "Apple silicon")
        #expect(summary == "PlainOpenPDF 1.3.0 (7)\nmacOS 15.2.0\nApple silicon")
        let url = try #require(Feedback.mailURL(kind: .bug, summary: summary))
        let text = url.absoluteString
        #expect(text.hasPrefix("mailto:feedback@plaintxtoffice.com?subject=PlainOpenPDF%20bug%20report%20(macOS)"))
        #expect(text.contains("body=%0D%0A%0D%0APlainOpenPDF%201.3.0"))
        #expect(Feedback.subject(appName: "PlainOpenPDF", kind: .feature) == "PlainOpenPDF feature request (macOS)")
        #expect(Feedback.privacyURL?.absoluteString == "https://plaintxtoffice.com/apps/plain-open-pdf/privacy/")
        #expect(Feedback.termsURL?.absoluteString == "https://plaintxtoffice.com/apps/plain-open-pdf/terms/")
    }
}

@MainActor
struct NavigationHistoryTests {
    @Test func goesBackAndForwardBetweenJumps() async throws {
        let url = try SamplePDF.file(pages: 5)
        defer { try? FileManager.default.removeItem(at: url) }
        let session = DocumentSession(url: url)
        await session.open()
        session.go(toPage: 3)
        session.go(toPage: 1)
        session.goBack()
        #expect(session.currentPage == 3)
        session.goBack()
        #expect(session.currentPage == 0)
        session.goBack()
        #expect(session.currentPage == 0)
        session.goForward()
        #expect(session.currentPage == 3)
        session.go(toPage: 4)
        #expect(session.forwardPages.isEmpty)
    }
}

@MainActor
struct PrintingTests {
    @Test func fitsAPageOntoItsSheet() {
        let sheet = CGRect(x: 0, y: 792, width: 612, height: 792)
        let same = DocumentPrintView.target(for: CGSize(width: 612, height: 792), onSheet: sheet)
        #expect(same == sheet)
        let wide = DocumentPrintView.target(for: CGSize(width: 792, height: 612), onSheet: sheet)
        #expect(abs(wide.width - 612) < 0.001)
        #expect(abs(wide.height - 612 * 612 / 792) < 0.001)
        #expect(abs(wide.midY - sheet.midY) < 0.001)
    }

    @Test func drawsEveryPageForThePrinter() throws {
        let document = try SamplePDF.make(pages: 2)
        let pages = try document.pages()
        let view = DocumentPrintView(document: document, pages: pages, sheet: CGSize(width: 612, height: 792))
        var range = NSRange()
        #expect(view.knowsPageRange(&range))
        #expect(range == NSRange(location: 1, length: 2))
        #expect(view.rectForPage(2) == CGRect(x: 0, y: 792, width: 612, height: 792))
        // Drawing to a PDF goes through the same code as printing.
        let data = view.dataWithPDF(inside: view.rectForPage(1))
        #expect(data.count > 1000)
    }
}
