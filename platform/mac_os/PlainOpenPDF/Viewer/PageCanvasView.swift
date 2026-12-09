import AppKit
import SwiftUI

/// The scrolling page view. SwiftUI has no view that draws a long document in
/// tiles, so this wraps an AppKit view and stays at the edge of the app.
struct PageCanvasView: NSViewRepresentable {
    let session: DocumentSession

    func makeNSView(context: Context) -> NSScrollView {
        let scrollView = NSScrollView()
        scrollView.hasVerticalScroller = true
        scrollView.hasHorizontalScroller = true
        scrollView.autohidesScrollers = true
        scrollView.drawsBackground = true
        scrollView.backgroundColor = .underPageBackgroundColor
        let canvas = PageCanvas(session: session)
        scrollView.documentView = canvas
        canvas.attach(to: scrollView)
        return scrollView
    }

    func updateNSView(_ scrollView: NSScrollView, context: Context) {
        guard let canvas = scrollView.documentView as? PageCanvas else { return }
        // Reading these here makes SwiftUI call again when they change.
        canvas.apply(
            zoom: session.zoom, pages: session.pages, revision: session.renderRevision,
            navigation: session.navigation)
        canvas.textChanged(revision: session.textRevision)
        _ = (session.searchHits.count, session.currentHit, session.selection, session.regionSelection)
        canvas.needsDisplay = true
    }
}
