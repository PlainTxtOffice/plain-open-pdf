import SwiftUI
import UniformTypeIdentifiers

/// One open document: its pages, a panel beside them, zoom and search.
struct ReaderView: View {
    @State var model: ReaderModel
    @State private var choosingFile = false
    @State private var typedPassword = ""
    @State private var confirmingForget = false
    @State private var exportingNotes = false
    @State private var notesExportFailed = false
    @State private var showingFeedback = false
    @State private var showingAbout = false
    @State private var choosingContinuous = false
    @State private var images: PageImages?
    @State private var thumbnails: PageImages?
    /// How far down each open document is scrolled, by its tab's id.
    @State private var offsets: [Int: Double] = [:]
    @Environment(\.openURL) private var openURL

    /// How much memory the page images and the small page images may take.
    private static let pageImagesMegabytes = 160
    private static let thumbnailMegabytes = 16
    private static let sidebarWidth = 220.0

    var body: some View {
        NavigationStack {
            content
                .frame(maxWidth: .infinity, maxHeight: .infinity)
                // Its own file mover: a second one on the same view as Save As's would not show.
                .modifier(ContinuousPageSaving(model: model, choosing: $choosingContinuous))
                .navigationTitle(model.phase == .ready ? model.name : "PlainOpenPDF")
                .navigationBarTitleDisplayMode(.inline)
                .toolbar { toolbar }
                .testFlightFeedbackButton()
                .sheet(isPresented: $showingFeedback) { FeedbackView() }
                .sheet(isPresented: $showingAbout) { AboutView() }
                .safeAreaInset(edge: .top, spacing: 0) {
                    VStack(spacing: 0) {
                        if !model.tabs.isEmpty {
                            TabStrip(model: model)
                        }
                        if model.phase == .ready, model.search.active {
                            SearchBar(model: model)
                        }
                    }
                }
        }
        .safeAreaInset(edge: .bottom, spacing: 0) {
            if model.phase == .ready, model.selection == nil, let progress = model.recognition {
                HStack(spacing: 16) {
                    Text("Reading page \(progress.done + 1) of \(progress.total)…")
                        .font(.callout)
                        .monospacedDigit()
                    ProgressView(value: Double(progress.done), total: Double(max(progress.total, 1)))
                    Button("Stop") { model.stopRecognition() }
                }
                .padding(.horizontal, 16)
                .padding(.vertical, 8)
                .background(.bar)
            }
        }
        .modifier(SelectionActions(model: model))
        .fileImporter(isPresented: $choosingFile, allowedContentTypes: [.pdf]) { result in
            if case .success(let url) = result {
                Task { await model.open(url) }
            }
        }
        .onOpenURL { url in
            Task { await model.open(url) }
        }
        .task {
            #if DEBUG
                // UI tests and Simulator runs open a file with `-openFile <path>`.
                let arguments = ProcessInfo.processInfo.arguments
                if let flag = arguments.firstIndex(of: "-openFile"), arguments.indices.contains(flag + 1) {
                    await model.open(URL(fileURLWithPath: arguments[flag + 1]))
                }
            #endif
        }
        .onChange(of: model.documentNumber, initial: true) {
            // New images for each document: the old document's pages must not show in the new one.
            let model = model
            images = PageImages(megabytes: Self.pageImagesMegabytes) { page, width in
                await model.renderPage(page, widthPixels: width)
            }
            thumbnails = PageImages(megabytes: Self.thumbnailMegabytes) { page, width in
                await model.renderPage(page, widthPixels: width)
            }
        }
        .onChange(of: model.contentVersion) {
            // The edited page is drawn again; the others keep their images.
            images?.forget(model.editedPage)
            thumbnails?.forget(model.editedPage)
        }
        .onChange(of: model.addressToOpen) { _, address in
            guard let address else { return }
            openURL(address) { opened in model.addressHandled(opened: opened) }
        }
        .alert("Password Required", isPresented: passwordShown) {
            SecureField("Password", text: $typedPassword)
            Button("Open") {
                let typed = typedPassword
                typedPassword = ""
                Task { await model.submitPassword(typed) }
            }
            Button("Cancel", role: .cancel) {
                typedPassword = ""
                model.cancelPassword()
            }
        } message: {
            if model.password == .wrong {
                Text("That password is not correct. Try again.")
            } else {
                Text("Enter the password to open this PDF.")
            }
        }
        .fileMover(isPresented: saveAsShown, file: model.saveAsCopy?.url) { result in
            if case .success(let url) = result {
                model.savedAs(url)
            } else {
                model.saveAsCancelled()
            }
        } onCancellation: {
            model.saveAsCancelled()
        }
        .fileExporter(
            isPresented: $exportingNotes, document: NotesFile(text: model.notes),
            contentType: .plainText, defaultFilename: model.notesExportName
        ) { result in
            if case .failure = result { notesExportFailed = true }
        }
        .alert("The notes could not be exported.", isPresented: $notesExportFailed) {
            Button("OK") {}
        }
        .onChange(of: model.printFile) { _, file in
            guard let file else { return }
            model.printStarted()
            let printer = UIPrintInteractionController.shared
            printer.printingItem = file
            printer.present(animated: true) { _, _, _ in
                try? FileManager.default.removeItem(at: file.deletingLastPathComponent())
            }
        }
        .confirmationDialog(
            "Unsaved Changes", isPresented: closeShown, titleVisibility: .visible
        ) {
            Button("Save") {
                Task { await model.saveAndClose() }
            }
            Button("Discard", role: .destructive) { model.discardAndClose() }
            Button("Cancel", role: .cancel) { model.cancelClose() }
        } message: {
            Text("\(model.name) has changes that are not saved.")
        }
        .alert(saveNoticeTitle, isPresented: saveNoticeShown) {
            Button("OK") { model.saveNoticeShown() }
        }
        .alert("Forget Saved Passwords", isPresented: $confirmingForget) {
            Button("Forget", role: .destructive) { model.forgetSavedPasswords() }
            Button("Cancel", role: .cancel) {}
        } message: {
            Text("The passwords saved for protected PDFs will be deleted from this iPad. The PDFs are not changed.")
        }
        .alert("The saved passwords were deleted.", isPresented: forgottenShown) {
            Button("OK") { model.passwordsForgottenShown() }
        }
        .alert("Link Not Opened", isPresented: noticeShown) {
            Button("OK") { model.noticeShown() }
        } message: {
            Text("PlainOpenPDF does not open this link: \(model.linkNotOpened ?? "")")
        }
    }

    @ViewBuilder private var content: some View {
        switch model.phase {
        case .empty:
            VStack(spacing: 24) {
                MessageView(message: "Open a PDF to begin.")
                Button("Send Feedback", systemImage: "envelope") { showingFeedback = true }
                    .buttonStyle(.bordered)
                    .accessibilityIdentifier("homeSendFeedbackButton")
            }
        case .opening:
            ProgressView("Opening…")
        case .ready:
            document
        case .cannotRead:
            MessageView(message: "The file could not be read.")
        case .notAPDF:
            MessageView(message: "This file is not a PDF that PlainOpenPDF can open.")
        }
    }

    @ViewBuilder private var document: some View {
        if let images, let thumbnails {
            HStack(spacing: 0) {
                if model.sidebar != .none {
                    Group {
                        switch model.sidebar {
                        case .pages:
                            PagesPanel(model: model, thumbnails: thumbnails)
                        case .bookmarks:
                            BookmarksPanel(model: model)
                        case .notes:
                            NotesPanel(model: model)
                        case .none:
                            EmptyView()
                        }
                    }
                    .frame(width: Self.sidebarWidth)
                    Divider()
                }
                // Each open document keeps its place in its pages while another is shown.
                let shown = model.documentNumber
                PageListView(model: model, images: images, startOffset: offsets[shown] ?? 0) { offset in
                    offsets[shown] = offset
                }
                .id(shown)
            }
        }
    }

    @ToolbarContentBuilder private var toolbar: some ToolbarContent {
        ToolbarItemGroup(placement: .topBarLeading) {
            Button("Open") { choosingFile = true }
            Menu("More", systemImage: "ellipsis.circle") {
                if model.phase == .ready {
                    Button("Save") {
                        Task { await model.save() }
                    }
                    .disabled(!model.unsavedChanges || model.saving)
                    Button("Save As…") {
                        Task { await model.prepareSaveAs() }
                    }
                    .disabled(model.saving)
                    Button("Save as One Continuous Page…") { choosingContinuous = true }
                        .disabled(model.saving)
                        .accessibilityIdentifier("saveContinuousPage")
                    Button("Print…") {
                        Task { await model.print() }
                    }
                    Button("Export Notes…") { exportingNotes = true }
                        .disabled(!model.canExportNotes)
                    Divider()
                    Button("Recognize Text on This Page") { model.recognizePage() }
                        .disabled(model.recognition != nil)
                    Button("Recognize Text in Document") { model.recognizeDocument() }
                        .disabled(model.recognition != nil)
                    Divider()
                }
                Toggle(
                    "Single Page View",
                    isOn: Binding(get: { model.singlePage }, set: { model.setSinglePage($0) })
                )
                Toggle(
                    "Remember Passwords",
                    isOn: Binding(get: { model.rememberPasswords }, set: { model.setRememberPasswords($0) })
                )
                Button("Forget Saved Passwords…", role: .destructive) { confirmingForget = true }
                Divider()
                Button("Send Feedback…") { showingFeedback = true }
                Button("About PlainOpenPDF") { showingAbout = true }
            }
        }
        if model.phase == .ready {
            ToolbarItemGroup(placement: .topBarTrailing) {
                Button("Pages") { model.toggleSidebar(.pages) }
                Button("Bookmarks") { model.toggleSidebar(.bookmarks) }
                Button("Notes") { model.toggleSidebar(.notes) }
                if model.zoom != 1 {
                    Button("Fit Width") { model.setZoom(1) }
                }
                Button("Search", systemImage: "magnifyingglass") { model.startSearch() }
            }
        }
    }

    private var passwordShown: Binding<Bool> {
        Binding(
            get: { model.password != .none },
            set: { shown in
                if !shown, model.password != .none { model.cancelPassword() }
            }
        )
    }

    private var saveAsShown: Binding<Bool> {
        Binding(
            get: { model.saveAsCopy != nil },
            set: { shown in
                if !shown { model.saveAsCancelled() }
            }
        )
    }

    private var closeShown: Binding<Bool> {
        Binding(
            get: { model.confirmClose != nil },
            set: { shown in
                if !shown { model.cancelClose() }
            }
        )
    }

    private var saveNoticeShown: Binding<Bool> {
        Binding(
            get: { model.saveNotice != nil },
            set: { shown in
                if !shown { model.saveNoticeShown() }
            }
        )
    }

    private var saveNoticeTitle: LocalizedStringKey {
        switch model.saveNotice {
        case .saved(let name):
            "Saved \(name)."
        case .savedWithPartsLeftOut(let count):
            "Saved. ^[\(count) damaged part](inflect: true) of the PDF could not be read and was left out."
        case .saveFailed:
            "The PDF could not be saved. Your changes are still open; try Save As."
        case .printFailed:
            "The PDF could not be prepared for printing."
        case .continuousCopyFailed:
            "The continuous-page copy could not be saved. The open PDF is not changed."
        case .noEditableText:
            "No editable text is selected. Text read from a scanned page cannot be replaced."
        case .replaceFailed:
            "The text could not be replaced. The page is not changed."
        case .textRecognized(let pages, let words):
            "Read \(words) words on ^[\(pages) page](inflect: true). Search and selection now find them."
        case .nothingToRecognize:
            "Every page already has text."
        case nil:
            ""
        }
    }

    private var forgottenShown: Binding<Bool> {
        Binding(
            get: { model.passwordsForgotten },
            set: { shown in
                if !shown { model.passwordsForgottenShown() }
            }
        )
    }

    private var noticeShown: Binding<Bool> {
        Binding(
            get: { model.linkNotOpened != nil },
            set: { shown in
                if !shown { model.noticeShown() }
            }
        )
    }
}

/// The open documents: tapping one shows it, and its cross closes it.
private struct TabStrip: View {
    var model: ReaderModel

    var body: some View {
        ScrollView(.horizontal) {
            HStack(spacing: 6) {
                ForEach(model.tabs) { tab in
                    let selected = tab.id == model.documentNumber
                    HStack(spacing: 2) {
                        Button {
                            model.switchTab(tab.id)
                        } label: {
                            Text(verbatim: tab.name)
                                .lineLimit(1)
                                .frame(maxWidth: 220)
                                .fixedSize()
                        }
                        .accessibilityAddTraits(selected ? .isSelected : [])
                        Button("Close \(tab.name)", systemImage: "xmark") {
                            model.closeTab(tab.id)
                        }
                        .labelStyle(.iconOnly)
                        .imageScale(.small)
                    }
                    .buttonStyle(.plain)
                    .font(.callout)
                    .padding(.horizontal, 12)
                    .padding(.vertical, 8)
                    .background(
                        selected ? AnyShapeStyle(.tint.opacity(0.18)) : AnyShapeStyle(.clear),
                        in: RoundedRectangle(cornerRadius: 8)
                    )
                }
            }
            .padding(.horizontal, 12)
            .padding(.vertical, 4)
        }
        .scrollIndicators(.hidden)
        .background(.bar)
    }
}

/// The search field, the count of matches, and the buttons to step through them.
private struct SearchBar: View {
    var model: ReaderModel
    @State private var query = ""
    @FocusState private var focused: Bool

    var body: some View {
        HStack(spacing: 12) {
            TextField("Find in this PDF", text: $query)
                .textFieldStyle(.plain)
                .textInputAutocapitalization(.never)
                .autocorrectionDisabled()
                .submitLabel(.search)
                .focused($focused)
                .onSubmit { model.nextMatch() }
                .accessibilityIdentifier("searchField")
            Text(status)
                .font(.callout)
                .monospacedDigit()
                .foregroundStyle(.secondary)
                .accessibilityIdentifier("searchStatus")
            Button("Previous Match", systemImage: "chevron.up") { model.previousMatch() }
                .disabled(model.search.matches.isEmpty)
            Button("Next Match", systemImage: "chevron.down") { model.nextMatch() }
                .disabled(model.search.matches.isEmpty)
            Button("Close Search", systemImage: "xmark") { model.endSearch() }
        }
        .labelStyle(.iconOnly)
        .padding(.horizontal, 16)
        .padding(.vertical, 10)
        .background(.bar)
        .onAppear {
            query = model.search.query
            focused = true
        }
        .onChange(of: query) { _, typed in model.search(for: typed) }
    }

    private var status: LocalizedStringKey {
        let search = model.search
        if !search.matches.isEmpty {
            return "\(search.current + 1) of \(search.matches.count)"
        } else if search.running {
            return "Searching…"
        } else if search.query.trimmingCharacters(in: .whitespaces).isEmpty {
            return ""
        } else {
            return "Not found"
        }
    }
}

/// A message in the middle of the screen, with the app's version under it.
private struct MessageView: View {
    var message: LocalizedStringKey

    var body: some View {
        VStack(spacing: 8) {
            Text(message)
                .font(.title2)
            Text("Version \(appVersion)")
                .font(.body)
                .foregroundStyle(.secondary)
        }
        .multilineTextAlignment(.center)
        .padding()
    }

    private var appVersion: String {
        Bundle.main.object(forInfoDictionaryKey: "CFBundleShortVersionString") as? String ?? ""
    }
}

private struct PreviewPasswords: PasswordStore {
    func remembering() -> Bool { false }
    func setRemembering(_ isOn: Bool) {}
    func password(for address: String) -> String? { nil }
    func save(_ password: String, for address: String) {}
    func forget(_ address: String) {}
    func forgetAll() {}
}

private struct PreviewEngine: PDFEngine {
    func open(url: URL, password: String?) async -> Result<any PDFDocumentHandle, OpenFailure> {
        .failure(.invalid)
    }
}

#Preview("Empty") {
    ReaderView(model: ReaderModel(engine: PreviewEngine(), passwords: PreviewPasswords()))
}
