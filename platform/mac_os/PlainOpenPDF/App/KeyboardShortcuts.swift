import AppKit
import SwiftUI

/// One keyboard shortcut: the menu it is in, its command and its keys.
nonisolated struct ShortcutRow: Hashable, Identifiable, Sendable {
    var menu: String
    var command: String
    var keys: String

    var id: Self { self }
}

/// Help > Keyboard Shortcuts, read from the app's own menus each time it
/// opens, so the list always matches what the keys really do.
enum KeyboardShortcuts {
    static let windowID = "keyboard-shortcuts"

    /// Every visible menu command with a key, in menu order. Commands in a
    /// submenu are listed under their top menu.
    static func rows(in menuBar: NSMenu) -> [ShortcutRow] {
        var rows: [ShortcutRow] = []
        for top in menuBar.items {
            guard let menu = top.submenu, !top.isHidden else { continue }
            let title = menu.title.isEmpty ? top.title : menu.title
            collect(menu, under: title, into: &rows)
        }
        return rows
    }

    private static func collect(_ menu: NSMenu, under title: String, into rows: inout [ShortcutRow]) {
        for item in menu.items where !item.isSeparatorItem && !item.isHidden {
            if let submenu = item.submenu {
                collect(submenu, under: title, into: &rows)
            } else if let keys = keys(item.keyEquivalent, modifiers: item.keyEquivalentModifierMask) {
                rows.append(ShortcutRow(menu: title, command: plain(item.title), keys: keys))
            }
        }
    }

    /// A command without its trailing ellipsis.
    static func plain(_ title: String) -> String {
        var text = title
        if text.hasSuffix("…") { text.removeLast() }
        if text.hasSuffix("...") { text.removeLast(3) }
        return text
    }

    /// The keys as the menus show them, such as `⇧⌘S`; nil for no key.
    static func keys(_ equivalent: String, modifiers: NSEvent.ModifierFlags) -> String? {
        guard let first = equivalent.unicodeScalars.first else { return nil }
        var flags = modifiers
        // AppKit writes Shift into an upper-case key rather than the mask.
        if equivalent.count == 1, equivalent != equivalent.lowercased() { flags.insert(.shift) }
        var text = ""
        if flags.contains(.control) { text += "⌃" }
        if flags.contains(.option) { text += "⌥" }
        if flags.contains(.shift) { text += "⇧" }
        if flags.contains(.command) { text += "⌘" }
        return text + (specialKeys[first.value] ?? equivalent.uppercased())
    }

    private static let specialKeys: [UInt32: String] = [
        0x08: "⌫", 0x7F: "⌫", 0x0D: "↩", 0x03: "⌤", 0x09: "⇥", 0x1B: "⎋", 0x20: "Space",
        UInt32(NSUpArrowFunctionKey): "↑", UInt32(NSDownArrowFunctionKey): "↓",
        UInt32(NSLeftArrowFunctionKey): "←", UInt32(NSRightArrowFunctionKey): "→",
        UInt32(NSDeleteFunctionKey): "⌦", UInt32(NSHomeFunctionKey): "↖", UInt32(NSEndFunctionKey): "↘",
        UInt32(NSPageUpFunctionKey): "⇞", UInt32(NSPageDownFunctionKey): "⇟",
    ]
}

/// The Keyboard Shortcuts window: a table of every shortcut in the menus.
struct KeyboardShortcutsView: View {
    @State private var rows: [ShortcutRow] = []

    var body: some View {
        Table(rows) {
            TableColumn("Menu", value: \.menu)
                .width(min: 60, ideal: 80)
            TableColumn("Command", value: \.command)
            TableColumn("Shortcut", value: \.keys)
                .width(min: 60, ideal: 80)
        }
        .accessibilityIdentifier("shortcutsTable")
        .frame(minWidth: 460, minHeight: 380)
        .onAppear {
            if let menuBar = NSApplication.shared.mainMenu {
                rows = KeyboardShortcuts.rows(in: menuBar)
            }
        }
    }
}
