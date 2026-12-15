import Foundation
import SwiftUI

/// The kinds of feedback the app drafts an email for.
nonisolated enum FeedbackKind: String, Sendable {
    case bug = "bug report"
    case feature = "feature request"
}

/// Drafts feedback emails and holds the app's support addresses.
nonisolated enum Feedback {
    static let address = "feedback@plaintxtoffice.com"
    static let contactURL = URL(string: "https://plaintxtoffice.com/contact/")
    static let privacyURL = URL(string: "https://plaintxtoffice.com/apps/plain-open-pdf/privacy/")
    static let termsURL = URL(string: "https://plaintxtoffice.com/apps/plain-open-pdf/terms/")

    static func subject(appName: String, kind: FeedbackKind) -> String {
        "\(appName) \(kind.rawValue) (macOS)"
    }

    /// App and system facts that help reproduce a report, and nothing the
    /// user did not see: no file names and no document content.
    static func summary(appName: String, version: String, build: String, system: String, machine: String) -> String {
        "\(appName) \(version) (\(build))\nmacOS \(system)\n\(machine)"
    }

    static func currentSummary(appName: String = "PlainOpenPDF") -> String {
        let info = Bundle.main.infoDictionary ?? [:]
        let system = ProcessInfo.processInfo.operatingSystemVersion
        #if arch(arm64)
            let machine = "Apple silicon"
        #else
            let machine = "Intel"
        #endif
        return summary(
            appName: appName, version: info["CFBundleShortVersionString"] as? String ?? "?",
            build: info["CFBundleVersion"] as? String ?? "?",
            system: "\(system.majorVersion).\(system.minorVersion).\(system.patchVersion)", machine: machine)
    }

    /// A `mailto:` address that drafts an email with blank lines for the
    /// user's message above the summary.
    static func mailURL(appName: String = "PlainOpenPDF", kind: FeedbackKind, summary: String) -> URL? {
        var components = URLComponents()
        components.scheme = "mailto"
        components.path = address
        components.queryItems = [
            URLQueryItem(name: "subject", value: subject(appName: appName, kind: kind)),
            URLQueryItem(name: "body", value: ("\n\n" + summary).replacingOccurrences(of: "\n", with: "\r\n")),
        ]
        return components.url
    }
}

/// Help > Send Feedback: report a bug, request a feature, or open the
/// contact form, with the Privacy Policy beside them.
struct FeedbackSheet: View {
    @Environment(\.dismiss) private var dismiss
    @Environment(\.openURL) private var openURL
    @State private var failure: String?

    var body: some View {
        VStack(alignment: .leading, spacing: 14) {
            Text("Send Feedback")
                .font(.headline)
            Text(
                """
                Found a problem or have an idea? Report a Bug and Request a Feature open an email with the \
                app's version and your macOS version filled in. For a bug, please include what you did and what happened.
                """
            )
            .fixedSize(horizontal: false, vertical: true)
            HStack {
                Button("Report a Bug") { send(.bug) }
                Button("Request a Feature") { send(.feature) }
                Button("Open Contact Form") {
                    open(Feedback.contactURL, failure: String(localized: "The contact form could not be opened."))
                }
            }
            Button("Privacy Policy") {
                open(Feedback.privacyURL, failure: String(localized: "The Privacy Policy could not be opened."))
            }
            .buttonStyle(.link)
            if let failure {
                Text(failure)
                    .foregroundStyle(.red)
                    .fixedSize(horizontal: false, vertical: true)
            }
            HStack {
                Spacer()
                Button("Done") { dismiss() }
                    .keyboardShortcut(.defaultAction)
            }
        }
        .padding(20)
        .frame(width: 480)
    }

    private func send(_ kind: FeedbackKind) {
        let url = Feedback.mailURL(kind: kind, summary: Feedback.currentSummary())
        open(
            url,
            failure: String(
                localized: "No email app is set up on this Mac. Use Open Contact Form instead."))
    }

    private func open(_ url: URL?, failure message: String) {
        guard let url else {
            failure = message
            return
        }
        openURL(url) { accepted in
            failure = accepted ? nil : message
        }
    }
}

#Preview {
    FeedbackSheet()
}
