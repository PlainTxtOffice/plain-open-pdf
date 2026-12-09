import SwiftUI

/// The sidebar: page thumbnails or bookmarks.
struct SidebarView: View {
    let session: DocumentSession
    @State private var pane: Pane = .pages

    enum Pane: Hashable {
        case pages
        case bookmarks
        case notes
    }

    var body: some View {
        VStack(spacing: 0) {
            Picker("Sidebar", selection: $pane) {
                Text("Pages").tag(Pane.pages)
                Text("Bookmarks").tag(Pane.bookmarks)
                Text("Notes").tag(Pane.notes)
            }
            .pickerStyle(.segmented)
            .labelsHidden()
            .padding(8)
            switch pane {
            case .pages: ThumbnailList(session: session)
            case .bookmarks: BookmarkList(session: session)
            case .notes: NotesPane(session: session)
            }
        }
    }
}

/// Page thumbnails; choosing one shows the page.
struct ThumbnailList: View {
    let session: DocumentSession

    var body: some View {
        ScrollViewReader { proxy in
            ScrollView {
                LazyVStack(spacing: 10) {
                    ForEach(session.pages.indices, id: \.self) { page in
                        Button {
                            session.go(toPage: page)
                        } label: {
                            ThumbnailCell(session: session, page: page, selected: page == session.currentPage)
                        }
                        .buttonStyle(.plain)
                        .id(page)
                        .contextMenu {
                            Button("Move Page Up") { session.movePage(page, to: page - 1) }
                                .disabled(page == 0)
                            Button("Move Page Down") { session.movePage(page, to: page + 1) }
                                .disabled(page >= session.pages.count - 1)
                            Divider()
                            Button("Delete Page", role: .destructive) { session.deletePage(page) }
                                .disabled(session.pages.count <= 1)
                        }
                    }
                }
                .padding(.vertical, 8)
                .frame(maxWidth: .infinity)
            }
            .onChange(of: session.currentPage) { _, page in
                proxy.scrollTo(page)
            }
        }
    }
}

struct ThumbnailCell: View {
    let session: DocumentSession
    let page: Int
    let selected: Bool
    @State private var image: CGImage?

    var body: some View {
        let info = session.pages.indices.contains(page) ? session.pages[page] : nil
        VStack(spacing: 4) {
            Group {
                if let image {
                    Image(decorative: image, scale: 1)
                        .resizable()
                } else {
                    Rectangle().fill(.white)
                }
            }
            .aspectRatio((info?.width ?? 612) / max(info?.height ?? 792, 1), contentMode: .fit)
            .frame(maxWidth: 140, maxHeight: 180)
            .border(selected ? Color.accentColor : Color(nsColor: .separatorColor), width: selected ? 2 : 1)
            Text("\(page + 1)")
                .font(.caption)
                .foregroundStyle(selected ? .primary : .secondary)
        }
        .accessibilityElement(children: .ignore)
        .accessibilityLabel("Page \(page + 1)")
        .accessibilityAddTraits(selected ? [.isButton, .isSelected] : .isButton)
        .task(id: [page, session.renderRevision]) {
            image = await session.thumbnail(forPage: page)
        }
    }
}

/// The document's bookmarks; choosing one shows its place.
struct BookmarkList: View {
    let session: DocumentSession

    var body: some View {
        let bookmarks = session.listedBookmarks
        if bookmarks.isEmpty {
            ContentUnavailableView {
                Label("No Bookmarks", systemImage: "bookmark")
            } description: {
                if session.hiddenBookmarkCount > 0 {
                    Text("This PDF has only marks left by Microsoft Word, such as _GoBack. They are not listed.")
                }
            } actions: {
                Button("Add Bookmark…") { session.beginAddingBookmark() }
            }
        } else {
            List(bookmarks, id: \.index) { bookmark in
                let entry = bookmark.entry
                let index = bookmark.index
                Button {
                    if let page = entry.page { session.go(toPage: page, view: entry.view) }
                } label: {
                    Text(entry.title)
                        .lineLimit(2)
                        .padding(.leading, CGFloat(max(entry.level - 1, 0)) * 12)
                        .frame(maxWidth: .infinity, alignment: .leading)
                        .contentShape(Rectangle())
                }
                .buttonStyle(.plain)
                .disabled(entry.page == nil)
                .contextMenu {
                    Button("Rename…") { session.bookmarkEdit = BookmarkEdit(index: index, title: entry.title) }
                    Button("Delete", role: .destructive) { session.deleteBookmark(at: index) }
                    Divider()
                    Button("Add Bookmark…") { session.beginAddingBookmark() }
                }
            }
            .listStyle(.sidebar)
        }
    }
}

/// The notes kept inside the PDF.
struct NotesPane: View {
    @Bindable var session: DocumentSession

    var body: some View {
        TextEditor(text: $session.notesText)
            .font(.body)
            .padding(6)
            .accessibilityLabel("Notes")
            .overlay(alignment: .topLeading) {
                if session.notesText.isEmpty {
                    Text("Notes are saved inside the PDF.")
                        .foregroundStyle(.tertiary)
                        .padding(12)
                        .allowsHitTesting(false)
                }
            }
    }
}
