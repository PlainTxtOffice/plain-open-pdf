import AppKit

/// Links, text selection, copying and zoom gestures.
extension PageCanvas {
    // MARK: Links

    private func link(at point: CGPoint) -> PageLink? {
        guard let place = layout.pagePoint(at: point) else { return nil }
        return links[place.page]?.first { link in
            let area = link.rectangle
            return place.point.x >= min(area.left, area.right) && place.point.x <= max(area.left, area.right)
                && place.point.y >= min(area.bottom, area.top) && place.point.y <= max(area.bottom, area.top)
        }
    }

    override func resetCursorRects() {
        for page in layout.visiblePages(in: visibleRect) {
            for link in links[page] ?? [] {
                addCursorRect(layout.viewRect(for: link.rectangle, onPage: page), cursor: .pointingHand)
            }
        }
    }

    // MARK: Selection

    /// The word under a point of the view, or the nearest one on its page.
    private func word(at point: CGPoint, onPage wanted: Int? = nil) -> (page: Int, word: Int)? {
        let place: (page: Int, point: CGPoint)
        if let found = layout.pagePoint(at: point), wanted == nil || wanted == found.page {
            place = found
        } else if let wanted, layout.frames.indices.contains(wanted) {
            // Outside the page the drag began on: measure from its nearest edge.
            let frame = layout.frames[wanted]
            let inside = CGPoint(
                x: min(max(point.x, frame.minX), frame.maxX - 0.01),
                y: min(max(point.y, frame.minY), frame.maxY - 0.01))
            guard let found = layout.pagePoint(at: inside) else { return nil }
            place = found
        } else {
            return nil
        }
        guard let words = words[place.page], !words.isEmpty else { return nil }
        var best = 0
        var bestDistance = Double.infinity
        for (index, word) in words.enumerated() {
            let area = word.bounds
            let across = max(area.left - place.point.x, 0, place.point.x - area.right)
            let down = max(area.bottom - place.point.y, 0, place.point.y - area.top)
            // Lines matter more than columns when choosing the nearest word.
            let distance = across + down * 4
            if distance < bestDistance {
                best = index
                bestDistance = distance
            }
        }
        return (place.page, best)
    }

    private func isOverWord(_ point: CGPoint) -> Bool {
        guard let place = layout.pagePoint(at: point), let words = words[place.page] else { return false }
        return words.contains { word in
            place.point.x >= word.bounds.left && place.point.x <= word.bounds.right
                && place.point.y >= word.bounds.bottom && place.point.y <= word.bounds.top
        }
    }

    override func mouseDown(with event: NSEvent) {
        window?.makeFirstResponder(self)
        let point = convert(event.locationInWindow, from: nil)
        selectionAnchor = nil
        regionAnchor = nil
        session.regionSelection = nil
        if event.modifierFlags.contains(.option), let place = layout.pagePoint(at: point) {
            // Option-drag chooses a rectangle of the page, for removing
            // pictures and anything else that is not text.
            session.selection = nil
            regionAnchor = place
            return
        }
        if link(at: point) != nil { return }
        if event.clickCount == 2, isOverWord(point), let place = word(at: point) {
            session.selection = TextSelection(page: place.page, words: place.word...place.word)
            return
        }
        session.selection = nil
        if isOverWord(point) {
            selectionAnchor = word(at: point)
        }
    }

    override func mouseDragged(with event: NSEvent) {
        let point = convert(event.locationInWindow, from: nil)
        if let start = regionAnchor {
            dragRegion(from: start, to: point)
            autoscroll(with: event)
            return
        }
        guard let anchor = selectionAnchor else { return }
        guard let focus = word(at: point, onPage: anchor.page) else { return }
        let range = min(anchor.word, focus.word)...max(anchor.word, focus.word)
        session.selection = TextSelection(page: anchor.page, words: range)
        autoscroll(with: event)
    }

    override func mouseUp(with event: NSEvent) {
        let point = convert(event.locationInWindow, from: nil)
        if selectionAnchor == nil, regionAnchor == nil, event.clickCount == 1, let link = link(at: point) {
            session.activate(link)
        }
        selectionAnchor = nil
        regionAnchor = nil
    }

    /// Sets the chosen rectangle from the drag's start to a point, kept
    /// inside the page the drag began on.
    private func dragRegion(from start: (page: Int, point: CGPoint), to point: CGPoint) {
        guard layout.frames.indices.contains(start.page) else { return }
        let frame = layout.frames[start.page]
        let inside = CGPoint(
            x: min(max(point.x, frame.minX), frame.maxX - 0.01),
            y: min(max(point.y, frame.minY), frame.maxY - 0.01))
        guard let end = layout.pagePoint(at: inside) else { return }
        let rect = PageRect(
            left: min(start.point.x, end.point.x), bottom: min(start.point.y, end.point.y),
            right: max(start.point.x, end.point.x), top: max(start.point.y, end.point.y))
        let large = rect.width > 1 && rect.height > 1
        session.regionSelection = large ? RegionSelection(page: start.page, rect: rect) : nil
    }

    // MARK: Copying

    @objc func copy(_ sender: Any?) {
        guard let text = session.selectedText() else { return }
        let pasteboard = NSPasteboard.general
        pasteboard.clearContents()
        pasteboard.setString(text, forType: .string)
    }

    override func selectAll(_ sender: Any?) {
        let page = session.currentPage
        guard let words = words[page], !words.isEmpty else { return }
        session.selection = TextSelection(page: page, words: 0...(words.count - 1))
    }

    // MARK: Zoom gestures

    override func magnify(with event: NSEvent) {
        session.setScale(layout.scale * (1 + Double(event.magnification)))
    }

    override func scrollWheel(with event: NSEvent) {
        if event.modifierFlags.contains(.command) {
            if event.scrollingDeltaY != 0 {
                session.setScale(layout.scale * (event.scrollingDeltaY > 0 ? 1.1 : 1 / 1.1))
            }
        } else {
            super.scrollWheel(with: event)
        }
    }
}

/// Search matches and selections drawn over the pages.
extension PageCanvas {
    /// Draws the search hits and the selection over a page.
    func drawMarks(onPage page: Int, context: CGContext) {
        for (hit, current) in session.hits(onPage: page) {
            let color = current ? NSColor.systemOrange : NSColor.systemYellow
            context.setFillColor(color.withAlphaComponent(current ? 0.5 : 0.35).cgColor)
            for rect in hit.rects {
                context.fill(layout.viewRect(for: rect, onPage: page))
            }
        }
        if let region = session.regionSelection, region.page == page {
            let rect = layout.viewRect(for: region.rect, onPage: page)
            context.setFillColor(NSColor.controlAccentColor.withAlphaComponent(0.18).cgColor)
            context.fill(rect)
            context.setStrokeColor(NSColor.controlAccentColor.cgColor)
            context.setLineWidth(1)
            context.stroke(rect)
        }
        if let selection = session.selection, selection.page == page, let words = words[page] {
            context.setFillColor(NSColor.selectedTextBackgroundColor.withAlphaComponent(0.45).cgColor)
            for index in selection.words where words.indices.contains(index) {
                context.fill(layout.viewRect(for: words[index].bounds, onPage: page).insetBy(dx: -1, dy: -1))
            }
        }
    }
}

extension PageCanvas: NSMenuItemValidation {
    func validateMenuItem(_ menuItem: NSMenuItem) -> Bool {
        switch menuItem.action {
        case #selector(copy(_:)): session.selection != nil
        case #selector(selectAll(_:)): !(words[session.currentPage] ?? []).isEmpty
        default: true
        }
    }
}
