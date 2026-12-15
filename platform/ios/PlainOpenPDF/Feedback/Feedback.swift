import SwiftUI
import UIKit

/// Kind of feedback a drafted email is about.
nonisolated enum FeedbackKind: Sendable {
    case bugReport
    case featureRequest

    var label: String {
        switch self {
        case .bugReport: "bug report"
        case .featureRequest: "feature request"
        }
    }
}

/// Builds the feedback email draft and holds the app's links. The draft
/// carries only the subject and the device summary; documents, file names,
/// notes and passwords are never added.
nonisolated enum Feedback {
    static let appName = "PlainOpenPDF"
    /// Address that receives bug reports and feature requests.
    static let address = "feedback@plaintxtoffice.com"
    /// The web form for people without an email app.
    static let webForm = "https://plaintxtoffice.com/feedback/"
    /// PlainOpenPDF's page on plaintxtoffice.com.
    static let website = "https://plaintxtoffice.com/apps/plain-open-pdf/"
    /// The user manual on GitHub.
    static let userManual = "https://github.com/PlainTxtOffice/plain-open-pdf/blob/main/docs/USER_MANUAL.md"
    /// The privacy policy that covers PlainOpenPDF, the same address App Store Connect lists.
    static let privacyPolicy = "https://plaintxtoffice.com/apps/plain-open-pdf/privacy/"
    /// The Terms of Service for PlainOpenPDF.
    static let terms = "https://plaintxtoffice.com/apps/plain-open-pdf/terms/"

    /// What a report says about the app and the tablet. Never includes documents.
    struct Device: Sendable {
        var version: String
        var build: String
        var systemName: String
        var systemVersion: String
        var model: String
    }

    /// Three lines: app version and build, system name and version, then device model.
    static func deviceSummary(_ device: Device) -> String {
        "\(appName) \(device.version) (\(device.build))\n"
            + "\(device.systemName) \(device.systemVersion)\n\(device.model)"
    }

    /// Draft body: blank lines for the user's message, ending with the device summary.
    static func emailBody(deviceSummary: String) -> String {
        "\n\n" + deviceSummary
    }

    static func subject(for kind: FeedbackKind) -> String {
        "\(appName) \(kind.label) (iPad)"
    }

    /// A `mailto:` address that opens a draft to `address` in the user's email app.
    static func emailURL(kind: FeedbackKind, deviceSummary: String) -> URL? {
        var components = URLComponents()
        components.scheme = "mailto"
        components.path = address
        components.queryItems = [
            URLQueryItem(name: "subject", value: subject(for: kind)),
            URLQueryItem(name: "body", value: emailBody(deviceSummary: deviceSummary)),
        ]
        return components.url
    }

    /// Hardware model identifier, such as `iPad16,6`. Names the model, not the device.
    static func modelIdentifier() -> String {
        var system = utsname()
        uname(&system)
        return withUnsafeBytes(of: &system.machine) { bytes in
            String(bytes: bytes.prefix { $0 != 0 }, encoding: .utf8) ?? "unknown"
        }
    }

    /// The app's version, such as `0.1.0`.
    static var appVersion: String {
        Bundle.main.infoDictionary?["CFBundleShortVersionString"] as? String ?? ""
    }

    /// The About screen's version line, such as `0.1.0 (1)`.
    static func versionText(version: String, build: String) -> String {
        build.isEmpty ? version : "\(version) (\(build))"
    }

    /// The running app's build number, such as `1`.
    static var appBuild: String {
        Bundle.main.infoDictionary?["CFBundleVersion"] as? String ?? ""
    }

    /// The notices cut into blocks of lines, so a long text is laid out a screen at a time.
    static func noticeBlocks(_ text: String, linesPerBlock: Int = 40) -> [String] {
        let lines = text.trimmingCharacters(in: .newlines).components(separatedBy: "\n")
        return stride(from: 0, to: lines.count, by: linesPerBlock).map { start in
            lines[start..<min(start + linesPerBlock, lines.count)].joined(separator: "\n")
        }
    }
}

extension Feedback {
    /// App and tablet facts that help reproduce a report. Never includes documents.
    @MainActor static func currentDeviceSummary() -> String {
        deviceSummary(
            Device(
                version: appVersion,
                build: appBuild,
                systemName: UIDevice.current.systemName,
                systemVersion: UIDevice.current.systemVersion,
                model: modelIdentifier()
            ))
    }
}

/// Lets the user draft a bug report or feature request email or open the web
/// form. The privacy policy, the Terms of Service and the licence notices are
/// in the About screen.
struct FeedbackView: View {
    @Environment(\.dismiss) private var dismiss
    @Environment(\.openURL) private var openURL
    @State private var errorMessage: String?

    var body: some View {
        NavigationStack {
            List {
                Section {
                    Text(
                        "Report a Bug and Request a Feature open a draft to Plain Text Office in your email app, with your app version, iPadOS version and iPad model filled in."
                    )
                    Text(
                        "Use the Web Form opens the feedback form in your browser, if you have no email app. Nothing is sent unless you send it."
                    )
                    Text(
                        "Your documents, file names, notes and passwords are never added to the draft. For a bug, describe what you did and what happened."
                    )
                    .font(.footnote)
                    .foregroundStyle(.secondary)
                }
                Section {
                    Button("Report a Bug", systemImage: "ladybug") { sendEmail(.bugReport) }
                        .accessibilityIdentifier("feedbackReportBugButton")
                    Button("Request a Feature", systemImage: "lightbulb") { sendEmail(.featureRequest) }
                        .accessibilityIdentifier("feedbackRequestFeatureButton")
                    Button("Use the Web Form", systemImage: "safari") {
                        open(
                            Feedback.webForm,
                            failure:
                                "The web form couldn’t be opened. Use Report a Bug or Request a Feature to write an email instead."
                        )
                    }
                    .accessibilityIdentifier("feedbackWebFormButton")
                } footer: {
                    if let errorMessage {
                        Text(errorMessage)
                            .foregroundStyle(.red)
                            .accessibilityIdentifier("feedbackError")
                    }
                }
            }
            .navigationTitle("Send Feedback")
            .navigationBarTitleDisplayMode(.inline)
            .toolbar {
                ToolbarItem(placement: .confirmationAction) {
                    Button("Done") { dismiss() }
                        .accessibilityIdentifier("feedbackDone")
                }
            }
        }
    }

    private func sendEmail(_ kind: FeedbackKind) {
        let failure: LocalizedStringResource =
            "No email app is set up on this iPad. Use the Web Form, or write to feedback@plaintxtoffice.com."
        guard let url = Feedback.emailURL(kind: kind, deviceSummary: Feedback.currentDeviceSummary()) else {
            errorMessage = String(localized: failure)
            return
        }
        open(url, failure: failure)
    }

    private func open(_ address: String, failure: LocalizedStringResource) {
        guard let url = URL(string: address) else {
            errorMessage = String(localized: failure)
            return
        }
        open(url, failure: failure)
    }

    private func open(_ url: URL, failure: LocalizedStringResource) {
        openURL(url) { accepted in
            errorMessage = accepted ? nil : String(localized: failure)
        }
    }
}

/// The licence notices of what the app includes, read from the tablet core.
struct NoticesView: View {
    var info: any EngineInfo
    @State private var blocks: [String] = []

    var body: some View {
        ScrollView {
            LazyVStack(alignment: .leading, spacing: 0) {
                ForEach(Array(blocks.enumerated()), id: \.offset) { _, block in
                    Text(verbatim: block)
                        .font(.caption.monospaced())
                        .frame(maxWidth: .infinity, alignment: .leading)
                }
            }
            .padding()
        }
        .accessibilityIdentifier("noticesText")
        .navigationTitle("Licence Notices")
        .navigationBarTitleDisplayMode(.inline)
        .task { blocks = Feedback.noticeBlocks(await info.notices()) }
    }
}

#Preview {
    FeedbackView()
}
