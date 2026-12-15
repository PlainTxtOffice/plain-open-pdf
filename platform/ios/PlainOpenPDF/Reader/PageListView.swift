import SwiftUI

/// The pages, pinched to zoom and tapped to follow links: one under another
/// and scrolled, or one at a time and swiped, as the user chose.
struct PageListView: View {
    var model: ReaderModel
    var images: PageImages
    /// How far down the document was scrolled when it was last shown.
    var startOffset = 0.0
    /// Told how far down the document is scrolled, to come back to.
    var offsetChanged: (Double) -> Void = { _ in }

    @Environment(\.displayScale) private var displayScale
    @State private var position = ScrollPosition()
    @State private var scrollOffset = 0.0
    /// The page shown in single page view.
    @State private var singleIndex = 0
    @State private var pinchStart: Double?

    var body: some View {
        GeometryReader { geometry in
            let fitWidth = max(geometry.size.width - PageLayout.margin * 2, 1)
            let layout = PageLayout(pages: model.pages, pageWidth: fitWidth * model.zoom)
            let shown = model.singlePage ? singleIndex : layout.page(at: scrollOffset)
            Group {
                if model.singlePage {
                    singlePages(layout: layout, size: geometry.size)
                } else {
                    scrolledPages(layout: layout, size: geometry.size)
                }
            }
            .simultaneousGesture(
                MagnifyGesture()
                    .onChanged { value in
                        let start = pinchStart ?? model.zoom
                        pinchStart = start
                        model.setZoom(start * value.magnification)
                    }
                    .onEnded { _ in pinchStart = nil }
            )
            .onChange(of: shown, initial: true) { _, page in model.pageShown(page) }
            .overlay(alignment: .bottom) {
                if !model.pages.isEmpty {
                    Text("Page \(shown + 1) of \(model.pages.count)")
                        .font(.callout)
                        .monospacedDigit()
                        .padding(.horizontal, 12)
                        .padding(.vertical, 4)
                        .background(.regularMaterial, in: Capsule())
                        .padding(12)
                        .accessibilityIdentifier("pageIndicator")
                }
            }
        }
    }

    private func pageView(_ index: Int, layout: PageLayout) -> some View {
        PageView(
            model: model,
            images: images,
            index: index,
            width: layout.pageWidth,
            height: layout.heights[index],
            widthPixels: Int((layout.pageWidth * displayScale).rounded())
        )
    }

    /// All the pages one under another.
    private func scrolledPages(layout: PageLayout, size: CGSize) -> some View {
        ScrollView([.vertical, .horizontal]) {
            LazyVStack(spacing: PageLayout.gap) {
                ForEach(model.pages.indices, id: \.self) { index in
                    pageView(index, layout: layout)
                }
            }
            .padding(PageLayout.margin)
            .frame(minWidth: size.width)
        }
        .scrollPosition($position)
        // Only the offset is kept: the page is worked out in `body`, from the
        // layout of the moment, which this closure may hold an old copy of.
        // The offset is counted from the top of the column, as `scrollTo(y:)`
        // counts it: the system's own starts above that, under the top bar.
        .onScrollGeometryChange(for: Double.self) {
            $0.contentOffset.y + $0.contentInsets.top
        } action: { _, offset in
            scrollOffset = offset
            offsetChanged(offset)
        }
        .onAppear {
            if startOffset > 0 { position.scrollTo(y: startOffset) }
        }
        .onChange(of: model.jump, initial: true) { _, jump in
            guard let jump, let offset = layout.offset(page: jump.page, top: jump.top, in: model.pages)
            else { return }
            position.scrollTo(y: offset)
        }
        .onChange(of: model.zoomFocus) { _, focus in
            guard
                let focus,
                let point = layout.centering(
                    page: focus.page, across: focus.across, down: focus.down, in: model.pages, viewport: size)
            else { return }
            // Waits for the column to take its new size, so the place is not cut short.
            Task { position.scrollTo(point: point) }
        }
    }

    /// One page at a time, swiped sideways. A page taller or wider than the
    /// screen scrolls inside its own space.
    private func singlePages(layout: PageLayout, size: CGSize) -> some View {
        TabView(selection: $singleIndex) {
            ForEach(model.pages.indices, id: \.self) { index in
                SinglePage(model: model, index: index, pageWidth: layout.pageWidth, size: size) {
                    pageView(index, layout: layout)
                }
                .tag(index)
            }
        }
        .tabViewStyle(.page(indexDisplayMode: .never))
        .onChange(of: model.jump, initial: true) { _, jump in
            if let jump { singleIndex = jump.page }
        }
    }
}

/// One page of single page view, in a space of its own that scrolls when the
/// page is taller or wider than the screen.
private struct SinglePage<Content: View>: View {
    var model: ReaderModel
    var index: Int
    var pageWidth: Double
    var size: CGSize
    @ViewBuilder var content: Content

    @State private var position = ScrollPosition()

    var body: some View {
        ScrollView([.vertical, .horizontal]) {
            content
                .padding(PageLayout.margin)
                .frame(minWidth: size.width)
        }
        .scrollPosition($position)
        .onChange(of: model.zoomFocus) { _, focus in
            guard let focus, focus.page == index, model.pages.indices.contains(index) else { return }
            let layout = PageLayout(pages: [model.pages[index]], pageWidth: pageWidth)
            guard
                let point = layout.centering(
                    page: 0, across: focus.across, down: focus.down, in: [model.pages[index]], viewport: size)
            else { return }
            Task { position.scrollTo(point: point) }
        }
    }
}

/// One page: its image, the search matches on it, and its links.
private struct PageView: View {
    var model: ReaderModel
    var images: PageImages
    var index: Int
    var width: Double
    var height: Double
    var widthPixels: Int

    @State private var image: CGImage?
    @State private var links: [PageLink] = []

    var body: some View {
        let scale = model.pages[index].width > 0 ? width / model.pages[index].width : 1
        ZStack(alignment: .topLeading) {
            Color.white
            if let image {
                Image(decorative: image, scale: 1)
                    .resizable()
                    .interpolation(.high)
            }
            if let selection = model.selection, selection.page == index {
                ForEach(Array(selection.areas.enumerated()), id: \.offset) { _, area in
                    Rectangle()
                        .fill(Color.blue.opacity(0.3))
                        .frame(width: (area.right - area.left) * scale, height: (area.bottom - area.top) * scale)
                        .offset(x: area.left * scale, y: area.top * scale)
                }
            }
            ForEach(Array(matches.enumerated()), id: \.offset) { _, match in
                ForEach(Array(match.areas.enumerated()), id: \.offset) { _, area in
                    Rectangle()
                        .fill(match.current ? Color.orange.opacity(0.6) : Color.yellow.opacity(0.4))
                        .frame(width: (area.right - area.left) * scale, height: (area.bottom - area.top) * scale)
                        .offset(x: area.left * scale, y: area.top * scale)
                }
            }
        }
        .frame(width: width, height: height)
        .contentShape(Rectangle())
        // Zooms in at the place tapped, or back out to the fitting width.
        .onTapGesture(count: 2) { location in
            model.doubleTap(page: index, across: location.x / scale, down: location.y / scale)
        }
        .onTapGesture { location in
            let across = location.x / scale
            let down = location.y / scale
            if model.selection != nil {
                model.clearSelection()
            } else if let link = links.first(where: { $0.area.contains(across: across, down: down) }) {
                model.follow(link)
            }
        }
        // Press and hold selects a word; moving the finger then stretches the selection.
        .gesture(
            PressAndHold { location, began in
                let across = location.x / scale
                let down = location.y / scale
                if began {
                    Task { await model.selectWord(page: index, across: across, down: down) }
                } else {
                    model.extendSelection(across: across, down: down)
                }
            }
        )
        .accessibilityElement()
        .accessibilityLabel("Page \(index + 1)")
        // Drawn again when the width changes or a page's content is edited.
        .task(id: [widthPixels, model.contentVersion]) {
            image = images.held(index) ?? image
            if let drawn = await images.image(index, width: widthPixels) { image = drawn }
        }
        .task { links = await model.pageLinks(index) }
    }

    /// The matches on this page, and whether each is the one the reader is at.
    private var matches: [(areas: [ViewRect], current: Bool)] {
        model.search.matches.enumerated().compactMap { offset, match in
            match.page == index ? (match.areas, offset == model.search.current) : nil
        }
    }
}

/// A press held in place and then moved. This is the system's own long-press
/// recognizer: unlike a SwiftUI long press followed by a drag, it gives the
/// place pressed. Once the press is held, the scroll views around the page
/// stop following the finger until it lifts, so moving it stretches the
/// selection instead of scrolling the page away.
private struct PressAndHold: UIGestureRecognizerRepresentable {
    /// Told where the finger is, in the view's space, and whether the press just began.
    var moved: (CGPoint, Bool) -> Void

    /// The scroll views whose dragging is stopped while the press is held.
    final class Coordinator {
        var stopped: [UIScrollView] = []
    }

    func makeCoordinator(converter: CoordinateSpaceConverter) -> Coordinator {
        Coordinator()
    }

    func makeUIGestureRecognizer(context: Context) -> UILongPressGestureRecognizer {
        let recognizer = UILongPressGestureRecognizer()
        recognizer.minimumPressDuration = 0.4
        return recognizer
    }

    func handleUIGestureRecognizerAction(_ recognizer: UILongPressGestureRecognizer, context: Context) {
        switch recognizer.state {
        case .began:
            stopScrolling(around: recognizer.view, context.coordinator)
            moved(context.converter.localLocation, true)
        case .changed:
            moved(context.converter.localLocation, false)
        default:
            // Ended, cancelled or failed: the scroll views follow fingers again.
            for scrollView in context.coordinator.stopped {
                scrollView.panGestureRecognizer.isEnabled = true
            }
            context.coordinator.stopped = []
        }
    }

    /// Turning a scroll view's drag recognizer off cancels a drag it has begun.
    private func stopScrolling(around view: UIView?, _ coordinator: Coordinator) {
        var next = view?.superview
        while let current = next {
            if let scrollView = current as? UIScrollView, scrollView.panGestureRecognizer.isEnabled {
                scrollView.panGestureRecognizer.isEnabled = false
                coordinator.stopped.append(scrollView)
            }
            next = current.superview
        }
    }
}
