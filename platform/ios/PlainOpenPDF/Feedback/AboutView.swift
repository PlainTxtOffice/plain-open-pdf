import SwiftUI

/// The About screen: the app's icon, name, version and build, then its links,
/// Send Feedback, and the licence notices.
struct AboutView: View {
    var info: any EngineInfo = NativeEngineInfo()
    @Environment(\.dismiss) private var dismiss
    @Environment(\.openURL) private var openURL
    @State private var errorMessage: String?
    @State private var showingFeedback = false

    var body: some View {
        NavigationStack {
            List {
                Section {
                    VStack(spacing: 8) {
                        Image("AboutIcon")
                            .resizable()
                            .scaledToFit()
                            .frame(width: 96, height: 96)
                            .accessibilityIdentifier("aboutIcon")
                        Text(verbatim: Feedback.appName)
                            .font(.title2.bold())
                            .accessibilityIdentifier("aboutName")
                        Text(
                            "Version \(Feedback.versionText(version: Feedback.appVersion, build: Feedback.appBuild))"
                        )
                        .foregroundStyle(.secondary)
                        .accessibilityIdentifier("aboutVersion")
                    }
                    .frame(maxWidth: .infinity)
                    .accessibilityElement(children: .contain)
                }
                Section {
                    link("Website", systemImage: "globe", address: Feedback.website, id: "aboutWebsiteButton")
                    link(
                        "Privacy Policy", systemImage: "hand.raised", address: Feedback.privacyPolicy,
                        id: "aboutPrivacyPolicyButton")
                    link(
                        "Terms of Service", systemImage: "doc.text", address: Feedback.terms,
                        id: "aboutTermsButton")
                    link(
                        "User Manual", systemImage: "book", address: Feedback.userManual,
                        id: "aboutUserManualButton")
                    Button("Send Feedback", systemImage: "envelope") { showingFeedback = true }
                        .accessibilityIdentifier("aboutSendFeedbackButton")
                    NavigationLink {
                        NoticesView(info: info)
                    } label: {
                        Label("Licence Notices", systemImage: "list.bullet.rectangle")
                    }
                    .accessibilityIdentifier("aboutNoticesButton")
                } footer: {
                    if let errorMessage {
                        Text(errorMessage)
                            .foregroundStyle(.red)
                            .accessibilityIdentifier("aboutError")
                    }
                }
            }
            .navigationTitle("About")
            .navigationBarTitleDisplayMode(.inline)
            .toolbar {
                ToolbarItem(placement: .confirmationAction) {
                    Button("Done") { dismiss() }
                        .accessibilityIdentifier("aboutDone")
                }
            }
            .sheet(isPresented: $showingFeedback) { FeedbackView() }
        }
    }

    private func link(_ title: LocalizedStringKey, systemImage: String, address: String, id: String)
        -> some View
    {
        Button(title, systemImage: systemImage) {
            guard let url = URL(string: address) else { return }
            openURL(url) { accepted in
                errorMessage = accepted ? nil : String(localized: "The link couldn’t be opened.")
            }
        }
        .accessibilityIdentifier(id)
    }
}

#Preview {
    AboutView()
}
