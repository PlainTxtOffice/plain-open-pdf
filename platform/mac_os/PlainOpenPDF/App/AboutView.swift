import AppKit
import SwiftUI

/// The About window, opened from the app menu and from Settings.
enum AboutWindow {
    static let id = "about"

    /// The pages About links to, in the order every Plain Text Office app
    /// lists them. Send Feedback follows them.
    static let links: [(title: LocalizedStringResource, identifier: String, url: URL?)] = [
        ("Website", "aboutWebsiteButton", Feedback.websiteURL),
        ("Privacy Policy", "aboutPrivacyButton", Feedback.privacyURL),
        ("Terms of Service", "aboutTermsButton", Feedback.termsURL),
        ("User Manual", "aboutManualButton", Feedback.manualURL),
    ]

    /// The version line, such as `Version 1.4.0 (Build 7)`.
    static func versionText(info: [String: Any]) -> String {
        let version = info["CFBundleShortVersionString"] as? String ?? "?"
        let build = info["CFBundleVersion"] as? String ?? "?"
        return String(localized: "Version \(version) (Build \(build))")
    }
}

/// The app's icon, name, version and build, then its pages and feedback.
struct AboutView: View {
    @Environment(\.openURL) private var openURL
    @Environment(\.openWindow) private var openWindow
    @State private var failure: String?

    var body: some View {
        VStack(spacing: 10) {
            Image(nsImage: NSApplication.shared.applicationIconImage)
                .resizable()
                .frame(width: 96, height: 96)
                .accessibilityHidden(true)
            Text(verbatim: "PlainOpenPDF")
                .font(.title2.bold())
            Text(AboutWindow.versionText(info: Bundle.main.infoDictionary ?? [:]))
                .foregroundStyle(.secondary)
                .textSelection(.enabled)
            VStack(spacing: 6) {
                ForEach(AboutWindow.links, id: \.identifier) { link in
                    Button(String(localized: link.title)) { open(link.url) }
                        .accessibilityIdentifier(link.identifier)
                        .frame(maxWidth: .infinity)
                }
                Button("Send Feedback…") { openWindow(id: FeedbackWindow.id) }
                    .accessibilityIdentifier("aboutFeedbackButton")
            }
            .buttonStyle(.link)
            .padding(.top, 6)
            if let failure {
                Text(failure)
                    .foregroundStyle(.red)
                    .fixedSize(horizontal: false, vertical: true)
            }
        }
        .padding(24)
        .frame(width: 300)
    }

    private func open(_ url: URL?) {
        guard let url else { return }
        openURL(url) { accepted in
            failure =
                accepted
                ? nil : String(localized: "The page could not be opened. Visit \(url.absoluteString) in your browser.")
        }
    }
}

#Preview {
    AboutView()
}
