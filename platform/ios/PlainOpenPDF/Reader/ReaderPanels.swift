import SwiftUI

/// Small images of the pages; tapping one goes to it.
struct PagesPanel: View {
    var model: ReaderModel
    var thumbnails: PageImages

    @Environment(\.displayScale) private var displayScale

    private static let width = 132.0

    var body: some View {
        ScrollView {
            LazyVStack(spacing: 12) {
                ForEach(model.pages.indices, id: \.self) { index in
                    Button {
                        model.goTo(page: index)
                    } label: {
                        VStack(spacing: 4) {
                            Thumbnail(
                                thumbnails: thumbnails,
                                index: index,
                                size: model.pages[index],
                                width: Self.width,
                                widthPixels: Int((Self.width * displayScale).rounded())
                            )
                            Text(verbatim: "\(index + 1)")
                                .font(.caption)
                                .foregroundStyle(.secondary)
                        }
                    }
                    .buttonStyle(.plain)
                    .accessibilityLabel("Go to page \(index + 1)")
                }
            }
            .padding(.vertical, 12)
            .frame(maxWidth: .infinity)
        }
    }
}

private struct Thumbnail: View {
    var thumbnails: PageImages
    var index: Int
    var size: PageSize
    var width: Double
    var widthPixels: Int

    @State private var image: CGImage?

    var body: some View {
        let ratio = size.width > 0 ? min(max(size.height / size.width, 0.2), 5) : 1
        ZStack {
            Color.white
            if let image {
                Image(decorative: image, scale: 1)
                    .resizable()
            }
        }
        .frame(width: width, height: width * ratio)
        .border(Color(.separator))
        .task {
            image = thumbnails.held(index)
            if let drawn = await thumbnails.image(index, width: widthPixels) { image = drawn }
        }
    }
}

/// The document's outline; tapping an entry goes where it leads.
struct BookmarksPanel: View {
    var model: ReaderModel

    var body: some View {
        if model.bookmarks.isEmpty {
            Text("This PDF has no bookmarks.")
                .foregroundStyle(.secondary)
                .multilineTextAlignment(.center)
                .padding()
                .frame(maxWidth: .infinity, maxHeight: .infinity)
        } else {
            List(Array(model.bookmarks.enumerated()), id: \.offset) { _, bookmark in
                Button {
                    model.follow(bookmark)
                } label: {
                    Text(verbatim: bookmark.title)
                        .lineLimit(2)
                        .padding(.leading, Double(min(max(bookmark.level, 1), 6) - 1) * 16)
                        .frame(maxWidth: .infinity, alignment: .leading)
                }
                .disabled(bookmark.page == nil)
            }
            .listStyle(.plain)
        }
    }
}

/// The notes kept inside the PDF. They are written to the file when it is saved.
struct NotesPanel: View {
    var model: ReaderModel
    @State private var text = ""

    var body: some View {
        TextEditor(text: $text)
            .padding(8)
            .overlay(alignment: .topLeading) {
                if text.isEmpty {
                    Text("Notes kept inside this PDF")
                        .foregroundStyle(.tertiary)
                        .padding(.horizontal, 13)
                        .padding(.vertical, 16)
                        .allowsHitTesting(false)
                }
            }
            .accessibilityIdentifier("notesField")
            // The field starts over for each document, and when its notes arrive from the file.
            .onChange(of: model.notesVersion, initial: true) { text = model.notes }
            .onChange(of: text) { _, typed in model.editNotes(typed) }
    }
}
