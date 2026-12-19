import AppKit
import Foundation
import Testing

@testable import PlainOpenPDF

@MainActor
struct AppearanceTests {
    private func defaults() throws -> UserDefaults {
        try #require(UserDefaults(suiteName: "appearance-\(UUID().uuidString)"))
    }

    @Test func startsAsSystemAndOffersThreeChoicesInOrder() throws {
        var applied: [AppAppearance] = []
        let settings = AppSettings(defaults: try defaults(), passwords: MemoryPasswordStore()) { applied.append($0) }
        #expect(settings.appearance == .system)
        #expect(applied == [.system])
        #expect(AppAppearance.allCases.map { String(localized: $0.title) } == ["System", "Light", "Dark"])
    }

    @Test func choosingAppliesSavesAndReturnsAtStartUp() throws {
        let store = try defaults()
        var applied: [AppAppearance] = []
        let settings = AppSettings(defaults: store, passwords: MemoryPasswordStore()) { applied.append($0) }
        settings.appearance = .dark
        #expect(applied == [.system, .dark])
        #expect(store.string(forKey: AppSettings.appearanceKey) == "dark")

        var appliedAtStart: [AppAppearance] = []
        let next = AppSettings(defaults: store, passwords: MemoryPasswordStore()) { appliedAtStart.append($0) }
        #expect(next.appearance == .dark)
        #expect(appliedAtStart == [.dark])
    }

    @Test(arguments: [nil, "sepia", ""])
    func unknownSavedValuesFallBackToSystem(saved: String?) {
        #expect(AppAppearance(saved: saved) == .system)
    }

    @Test func mapsToTheAppKitAppearances() {
        #expect(AppAppearance.system.appearanceName == nil)
        #expect(AppAppearance.light.appearanceName == .aqua)
        #expect(AppAppearance.dark.appearanceName == .darkAqua)
    }
}

@MainActor
struct AboutTests {
    @Test func linksToTheAppsPagesInOrder() {
        #expect(
            AboutWindow.links.map { String(localized: $0.title) } == [
                "Website", "Privacy Policy", "Terms of Service", "User Manual",
            ])
        let page = "https://plaintxtoffice.com/apps/plain-open-pdf/"
        #expect(
            AboutWindow.links.map { $0.url?.absoluteString } == [
                page, "\(page)privacy/", "\(page)terms/",
                "https://github.com/PlainTxtOffice/plain-open-pdf/blob/main/docs/USER_MANUAL.md",
            ])
    }

    @Test func showsTheVersionAndBuild() {
        let info = ["CFBundleShortVersionString": "1.4.0", "CFBundleVersion": "7"]
        #expect(AboutWindow.versionText(info: info) == "Version 1.4.0 (Build 7)")
    }

    @Test func feedbackWebFormIsTheFeedbackPage() {
        #expect(Feedback.webFormURL?.absoluteString == "https://plaintxtoffice.com/feedback/")
    }
}

@MainActor
struct KeyboardShortcutTests {
    private func item(_ title: String, _ key: String, _ modifiers: NSEvent.ModifierFlags = .command) -> NSMenuItem {
        let item = NSMenuItem(title: title, action: nil, keyEquivalent: key)
        item.keyEquivalentModifierMask = modifiers
        return item
    }

    private func menuBar(_ menus: [(String, [NSMenuItem])]) -> NSMenu {
        let bar = NSMenu(title: "Main")
        for (title, items) in menus {
            let top = NSMenuItem(title: title, action: nil, keyEquivalent: "")
            let menu = NSMenu(title: title)
            items.forEach(menu.addItem)
            top.submenu = menu
            bar.addItem(top)
        }
        return bar
    }

    @Test func listsEveryMenuCommandWithAKeyInMenuOrder() {
        let hidden = item("Hidden", "h")
        hidden.isHidden = true
        let nested = NSMenuItem(title: "More", action: nil, keyEquivalent: "")
        nested.submenu = NSMenu(title: "More")
        nested.submenu?.addItem(item("Fit Width", "1"))
        let bar = menuBar([
            ("File", [item("Open…", "o"), item("Rename", ""), .separator(), item("Save As…", "S")]),
            ("Go", [item("Next Page", String(UnicodeScalar(NSRightArrowFunctionKey)!)), hidden, nested]),
            ("Edit", [item("Remove Selected Content", "\u{8}"), item("Find Previous", "g", [.command, .shift])]),
        ])

        #expect(
            KeyboardShortcuts.rows(in: bar) == [
                ShortcutRow(menu: "File", command: "Open", keys: "⌘O"),
                ShortcutRow(menu: "File", command: "Save As", keys: "⇧⌘S"),
                ShortcutRow(menu: "Go", command: "Next Page", keys: "⌘→"),
                ShortcutRow(menu: "Go", command: "Fit Width", keys: "⌘1"),
                ShortcutRow(menu: "Edit", command: "Remove Selected Content", keys: "⌘⌫"),
                ShortcutRow(menu: "Edit", command: "Find Previous", keys: "⇧⌘G"),
            ])
    }

    /// The real menus of the running app, which hosts these tests.
    @Test func realMenusListFindAndKeyboardShortcuts() throws {
        let deadline = Date().addingTimeInterval(10)
        var rows: [ShortcutRow] = []
        while Date() < deadline {
            if let menuBar = NSApplication.shared.mainMenu {
                rows = KeyboardShortcuts.rows(in: menuBar)
                if rows.contains(where: { $0.command == "Keyboard Shortcuts" }) { break }
            }
            RunLoop.main.run(until: Date().addingTimeInterval(0.1))
        }
        #expect(rows.contains(ShortcutRow(menu: "Help", command: "Keyboard Shortcuts", keys: "⌘/")))
        #expect(rows.contains(ShortcutRow(menu: "Edit", command: "Find", keys: "⌘F")))
        #expect(rows.contains { $0.command == "Settings" && $0.keys == "⌘," })
    }
}

struct FileDropTests {
    private func folder() throws -> URL {
        let url = FileManager.default.temporaryDirectory.appendingPathComponent("drop-\(UUID().uuidString)")
        try FileManager.default.createDirectory(at: url, withIntermediateDirectories: true)
        return url
    }

    @Test func takesOneLocalPDFAndLeavesItAsItWas() throws {
        let directory = try folder()
        defer { try? FileManager.default.removeItem(at: directory) }
        let pdf = directory.appendingPathComponent("naïve file.PDF")
        try Data("%PDF-1.7".utf8).write(to: pdf)
        #expect(FileDrop.singlePDF([pdf]) == pdf)
        #expect(try Data(contentsOf: pdf) == Data("%PDF-1.7".utf8))
    }

    @Test func refusesEverythingButOnePDF() throws {
        let directory = try folder()
        defer { try? FileManager.default.removeItem(at: directory) }
        let first = directory.appendingPathComponent("one.pdf")
        let second = directory.appendingPathComponent("two.pdf")
        let text = directory.appendingPathComponent("notes.txt")
        let folderNamedPDF = directory.appendingPathComponent("folder.pdf")
        for file in [first, second, text] { try Data("x".utf8).write(to: file) }
        try FileManager.default.createDirectory(at: folderNamedPDF, withIntermediateDirectories: true)
        let web = try #require(URL(string: "https://example.com/file.pdf"))

        for urls in [
            [first, second], [text], [folderNamedPDF], [directory.appendingPathComponent("missing.pdf")], [web], [],
        ] {
            #expect(FileDrop.singlePDF(urls) == nil)
        }
    }
}
