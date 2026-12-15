import StoreKit
import SwiftUI

/// Tells a TestFlight build from an App Store build. Both are the same
/// Release binary, so the difference is only known at run time.
enum BuildChannel {
    /// Debug-only launch argument that shows the TestFlight button in previews and UI tests.
    static let testFlightArgument = "-showTestFlightFeedback"

    /// True when testers installed this build through TestFlight. False on the
    /// App Store, and whenever the App Store cannot say which one it is.
    static func isTestFlight() async -> Bool {
        #if DEBUG
            return ProcessInfo.processInfo.arguments.contains(testFlightArgument)
        #else
            // TestFlight builds are signed by the App Store's sandbox environment and
            // App Store builds by production. Only the environment is read, so an
            // unverified result is good enough.
            guard let result = try? await AppTransaction.shared else { return false }
            return result.unsafePayloadValue.environment == .sandbox
        #endif
    }
}

extension View {
    /// Adds a Send Feedback button to the top of the screen in TestFlight builds, so
    /// testers can report from where they are. App Store builds keep Send Feedback in
    /// the More menu only.
    func testFlightFeedbackButton() -> some View {
        modifier(TestFlightFeedbackButton())
    }
}

private struct TestFlightFeedbackButton: ViewModifier {
    @State private var isTestFlight = false
    @State private var showFeedback = false

    func body(content: Content) -> some View {
        content
            .toolbar {
                if isTestFlight {
                    ToolbarItem(placement: .topBarLeading) {
                        Button("Send Feedback", systemImage: "envelope") { showFeedback = true }
                            .accessibilityIdentifier("testFlightFeedbackButton")
                    }
                }
            }
            .sheet(isPresented: $showFeedback) { FeedbackView() }
            .task { isTestFlight = await BuildChannel.isTestFlight() }
    }
}
