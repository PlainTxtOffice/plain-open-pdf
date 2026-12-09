import SwiftUI

/// A document's window content: sidebar, pages and toolbar.
struct DocumentView: View {
    @Bindable var session: DocumentSession
    @Environment(\.openURL) private var openURL
    @State private var searchText = ""
    @FocusState private var searchFocused: Bool

    var body: some View {
        NavigationSplitView {
            SidebarView(session: session)
                .navigationSplitViewColumnWidth(min: 160, ideal: 220, max: 360)
        } detail: {
            content
                .overlay(alignment: .bottom) { RecognitionBar(session: session) }
        }
        .toolbar { ViewerToolbar(session: session) }
        .searchable(text: $searchText, placement: .toolbar, prompt: "Search")
        .searchFocused($searchFocused)
        .onSubmit(of: .search) {
            if searchText == session.searchQuery, !session.searchHits.isEmpty {
                session.showNextHit()
            } else {
                session.search(for: searchText)
            }
        }
        .onChange(of: searchText) { _, text in
            if text.isEmpty { session.clearSearch() }
        }
        .onChange(of: session.findRequest) {
            searchFocused = true
        }
        .sheet(item: $session.replacement) { request in
            ReplaceTextSheet(request: request) { text in
                session.replaceText(request, with: text)
            }
        }
        .sheet(item: $session.bookmarkEdit) { edit in
            BookmarkSheet(edit: edit) { title in
                session.applyBookmarkEdit(edit, title: title)
            }
        }
        .sheet(isPresented: $session.showingProperties) {
            PropertiesSheet(session: session)
        }
        .sheet(isPresented: $session.showingFeedback) {
            FeedbackSheet()
        }
        .dismissalConfirmationDialog("This PDF Has Unsaved Changes", shouldPresent: session.hasUnsavedChanges) {
            Button("Discard Changes", role: .destructive) {}
            Button("Cancel", role: .cancel) {}
        } message: {
            Text("Close the window and lose them? To keep them, cancel and choose File > Save.")
        }
        .background(EditedWindowMark(edited: session.hasUnsavedChanges))
        .alert("PlainOpenPDF", isPresented: noticeShown, presenting: session.notice) { _ in
            Button("OK", role: .cancel) {}
        } message: { notice in
            Text(verbatim: notice)
        }
        .alert("Open This Link?", isPresented: openPromptShown, presenting: linkToOpen) { url in
            Button("Open") { openURL(url) }
            Button("Cancel", role: .cancel) {}
        } message: { url in
            Text(DocumentSession.shortened(url.absoluteString))
        }
        .alert("Link Not Opened", isPresented: refusalShown, presenting: refusedTarget) { _ in
            Button("OK", role: .cancel) {}
        } message: { target in
            Text("PlainOpenPDF does not open files, programs or this kind of address from a link in a PDF.")
            Text(verbatim: target)
        }
    }

    private var linkToOpen: URL? {
        if case .confirmOpen(let url) = session.linkPrompt { url } else { nil }
    }

    private var refusedTarget: String? {
        if case .refused(let target) = session.linkPrompt { target } else { nil }
    }

    private var noticeShown: Binding<Bool> {
        Binding(get: { session.notice != nil }, set: { if !$0 { session.notice = nil } })
    }

    private var openPromptShown: Binding<Bool> {
        Binding(get: { linkToOpen != nil }, set: { if !$0 { session.linkPrompt = nil } })
    }

    private var refusalShown: Binding<Bool> {
        Binding(get: { refusedTarget != nil }, set: { if !$0 { session.linkPrompt = nil } })
    }

    @ViewBuilder private var content: some View {
        switch session.phase {
        case .loading:
            ProgressView("Opening…")
                .frame(maxWidth: .infinity, maxHeight: .infinity)
        case .passwordNeeded(let wrong):
            PasswordView(wrong: wrong) { password in
                Task { await session.open(password: password) }
            }
        case .failed(let message):
            ContentUnavailableView {
                Label("The PDF Could Not Be Opened", systemImage: "exclamationmark.triangle")
            } description: {
                Text(message)
            } actions: {
                Button("Try Again") {
                    Task { await session.open() }
                }
            }
        case .ready:
            PageCanvasView(session: session)
        }
    }
}

/// Asks for the password of an encrypted PDF.
struct PasswordView: View {
    let wrong: Bool
    let submit: (String) -> Void
    @State private var password = ""

    var body: some View {
        VStack(spacing: 12) {
            Image(systemName: "lock.doc")
                .font(.largeTitle)
                .foregroundStyle(.secondary)
                .accessibilityHidden(true)
            Text("This PDF Is Protected")
                .font(.headline)
            Text(wrong ? "That password did not open it. Try again." : "Enter its password to open it.")
                .foregroundStyle(.secondary)
            SecureField("Password", text: $password)
                .frame(maxWidth: 260)
                .onSubmit { submit(password) }
            Button("Open") { submit(password) }
                .keyboardShortcut(.defaultAction)
                .disabled(password.isEmpty)
        }
        .padding()
        .frame(maxWidth: .infinity, maxHeight: .infinity)
    }
}

/// Shows how far text recognition has come, with a way to stop it.
struct RecognitionBar: View {
    let session: DocumentSession

    var body: some View {
        if let progress = session.recognition {
            HStack(spacing: 12) {
                ProgressView(value: Double(progress.done), total: Double(max(progress.total, 1)))
                    .frame(width: 160)
                Text("Recognizing text: page \(min(progress.done + 1, progress.total)) of \(progress.total)")
                    .monospacedDigit()
                Button("Stop") { session.stopRecognizing() }
            }
            .padding(.horizontal, 14)
            .padding(.vertical, 8)
            .background(.regularMaterial, in: Capsule())
            .padding(.bottom, 16)
        }
    }
}

/// Page, search and zoom controls.
struct ViewerToolbar: ToolbarContent {
    @Bindable var session: DocumentSession
    @State private var pageText = ""
    @FocusState private var pageFieldFocused: Bool

    private var hitSummary: String {
        if session.searchHits.isEmpty {
            return session.searching ? "" : String(localized: "No Matches")
        }
        if let current = session.currentHit {
            return String(localized: "\(current + 1) of \(session.searchHits.count)")
        }
        return String(localized: "\(session.searchHits.count) Matches")
    }

    var body: some ToolbarContent {
        ToolbarItemGroup {
            Button("Previous Page", systemImage: "chevron.up") { session.goToPreviousPage() }
                .disabled(session.currentPage <= 0)
            Button("Next Page", systemImage: "chevron.down") { session.goToNextPage() }
                .disabled(session.currentPage >= session.pages.count - 1)
            TextField("Page", text: $pageText)
                .frame(width: 48)
                .multilineTextAlignment(.trailing)
                .focused($pageFieldFocused)
                .onSubmit {
                    if let number = Int(pageText) { session.go(toPage: number - 1) }
                    pageText = "\(session.currentPage + 1)"
                }
                .onChange(of: session.currentPage, initial: true) {
                    if !pageFieldFocused { pageText = "\(session.currentPage + 1)" }
                }
                .accessibilityLabel("Page Number")
            Text("of \(session.pages.count)")
                .foregroundStyle(.secondary)
        }
        if session.searching || !session.searchQuery.isEmpty {
            ToolbarItemGroup {
                if session.searching {
                    ProgressView()
                        .controlSize(.small)
                }
                Text(hitSummary)
                    .monospacedDigit()
                    .foregroundStyle(.secondary)
                Button("Previous Match", systemImage: "chevron.left") { session.showPreviousHit() }
                    .disabled(session.searchHits.isEmpty)
                Button("Next Match", systemImage: "chevron.right") { session.showNextHit() }
                    .disabled(session.searchHits.isEmpty)
            }
        }
        ToolbarItemGroup {
            Button("Zoom Out", systemImage: "minus.magnifyingglass") { session.zoomOut() }
            Text(session.scale, format: .percent.precision(.fractionLength(0)))
                .monospacedDigit()
                .frame(minWidth: 44)
            Button("Zoom In", systemImage: "plus.magnifyingglass") { session.zoomIn() }
            Menu("Zoom", systemImage: "arrow.up.left.and.arrow.down.right") {
                Button("Fit Width") { session.zoom = .fitWidth }
                Button("Fit Page") { session.zoom = .fitPage }
                Button("Actual Size") { session.zoom = .custom(1) }
            }
        }
    }
}
