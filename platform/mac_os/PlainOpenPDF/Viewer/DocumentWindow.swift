import AppKit
import SwiftUI

/// One window: a document, or the start screen when it has none.
struct DocumentWindow: View {
    @Binding var url: URL?
    @Environment(OpenRequests.self) private var openRequests
    @Environment(AppSettings.self) private var settings
    @Environment(\.openWindow) private var openWindow
    @State private var session: DocumentSession?

    var body: some View {
        let quitting = NotificationCenter.default.publisher(for: NSApplication.willTerminateNotification)
        Group {
            if let session {
                DocumentView(session: session)
                    .onDisappear { session.rememberPage() }
                    .onReceive(quitting) { _ in session.rememberPage() }
            } else {
                StartView(
                    choose: { open(OpenPanel.choosePDFs()) },
                    sendFeedback: { openWindow(id: FeedbackWindow.id) })
            }
        }
        .frame(minWidth: 520, minHeight: 360)
        .publishingMenuState(of: session)
        // One PDF dropped from Finder opens here, or in a window of its own
        // when this one already shows a document. The file is only read.
        .dropDestination(for: URL.self) { urls, _ in
            guard let pdf = FileDrop.singlePDF(urls) else { return false }
            open([pdf])
            return true
        }
        .navigationTitle(session?.title ?? String(localized: "PlainOpenPDF"))
        .task(id: url) {
            guard let url, session?.url != url else { return }
            let opened = DocumentSession(url: url, settings: settings)
            session = opened
            await opened.open()
        }
        .onChange(of: openRequests.pending, initial: true) {
            takeRequests()
        }
    }

    /// Shows the first file here when the window is empty and the rest in
    /// windows of their own.
    private func open(_ urls: [URL]) {
        var remaining = urls
        if url == nil, !remaining.isEmpty {
            url = remaining.removeFirst()
        }
        for other in remaining {
            openWindow(value: other)
        }
    }

    private func takeRequests() {
        var urls: [URL] = []
        while let next = openRequests.take() {
            urls.append(next)
        }
        open(urls)
    }
}

/// What an empty window shows.
struct StartView: View {
    let choose: () -> Void
    let sendFeedback: () -> Void

    var body: some View {
        ContentUnavailableView {
            Label("No PDF Open", systemImage: "doc.richtext")
        } description: {
            Text("Open a PDF to read, search, and edit it, or drop one here.")
        } actions: {
            Button("Open PDF…", action: choose)
                .keyboardShortcut(.defaultAction)
            Button("Send Feedback…", action: sendFeedback)
                .accessibilityIdentifier("homeFeedbackButton")
        }
    }
}

#Preview {
    StartView(choose: {}, sendFeedback: {})
}
