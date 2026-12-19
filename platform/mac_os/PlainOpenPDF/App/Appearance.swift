import AppKit
import SwiftUI

/// How the app is colored. System, the default, follows the Mac's setting.
nonisolated enum AppAppearance: String, CaseIterable, Identifiable, Sendable {
    case system
    case light
    case dark

    var id: Self { self }

    /// The saved value, or System when nothing usable was saved.
    init(saved: String?) {
        self = saved.flatMap(Self.init(rawValue:)) ?? .system
    }

    var title: LocalizedStringResource {
        switch self {
        case .system: "System"
        case .light: "Light"
        case .dark: "Dark"
        }
    }

    /// The AppKit appearance to set; nil follows the system.
    var appearanceName: NSAppearance.Name? {
        switch self {
        case .system: nil
        case .light: .aqua
        case .dark: .darkAqua
        }
    }
}

/// Recolors every window of the app to match `appearance`.
@MainActor
func applyAppearance(_ appearance: AppAppearance) {
    NSApplication.shared.appearance = appearance.appearanceName.flatMap(NSAppearance.init(named:))
}

/// The Settings window: Appearance, then Send Feedback and About as the
/// last rows. A choice applies and is saved the moment it is made.
struct SettingsView: View {
    @Environment(AppSettings.self) private var settings
    @Environment(\.openWindow) private var openWindow

    var body: some View {
        @Bindable var settings = settings
        Form {
            Picker("Appearance", selection: $settings.appearance) {
                ForEach(AppAppearance.allCases) { appearance in
                    Text(appearance.title).tag(appearance)
                }
            }
            .pickerStyle(.segmented)
            .accessibilityIdentifier("appearancePicker")
            Toggle("Remember Passwords", isOn: $settings.rememberPasswords)
            Section {
                Button("Send Feedback…") { openWindow(id: FeedbackWindow.id) }
                    .accessibilityIdentifier("settingsFeedbackButton")
                Button("About PlainOpenPDF") { openWindow(id: AboutWindow.id) }
                    .accessibilityIdentifier("settingsAboutButton")
            }
        }
        .formStyle(.grouped)
        .frame(width: 420)
        .fixedSize(horizontal: false, vertical: true)
    }
}

#Preview {
    SettingsView()
        .environment(AppSettings(defaults: UserDefaults(suiteName: "preview") ?? .standard))
}
