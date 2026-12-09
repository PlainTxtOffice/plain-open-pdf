import CoreGraphics
import Foundation

/// Search, text selection and text recognition.
extension DocumentSession {
    // MARK: Words

    /// A page's words in reading order: its own text, or its recognized
    /// text when it has none.
    func words(forPage page: Int) async -> [TextWord] {
        if let kept = wordCache[page] { return kept }
        guard let document, pages.indices.contains(page) else { return [] }
        let revision = textRevision
        var words = await TextService.words(document: document, page: page)
        if words.isEmpty, let recognized = recognizedWords[page] {
            words = recognized
        }
        if revision == textRevision { wordCache[page] = words }
        return words
    }

    /// The selected words as text, or nil when nothing is selected.
    func selectedText() -> String? {
        guard let selection, let words = wordCache[selection.page],
            selection.words.upperBound < words.count
        else { return nil }
        return TextService.text(of: words[selection.words])
    }

    // MARK: Search

    /// Finds text in the whole document and shows the first place at or
    /// after the current page.
    func search(for query: String) {
        searchTask?.cancel()
        let needle = query.trimmingCharacters(in: .whitespacesAndNewlines)
        searchQuery = needle
        setHits([])
        currentHit = nil
        guard let document, !needle.isEmpty else {
            searching = false
            return
        }
        searching = true
        let recognized = recognizedWords
        let pageCount = pages.count
        let startPage = currentPage
        searchTask = Task {
            var found: [SearchHit] = []
            for start in stride(from: 0, to: pageCount, by: 16) {
                let batch = await TextSearch.hits(
                    document: document, pages: start..<min(start + 16, pageCount), needle: needle,
                    recognized: recognized)
                if Task.isCancelled { return }
                found += batch
                setHits(found)
            }
            searching = false
            if let first = found.firstIndex(where: { $0.page >= startPage }) ?? found.indices.first {
                showHit(first)
            }
        }
    }

    func clearSearch() {
        searchTask?.cancel()
        searchQuery = ""
        searching = false
        currentHit = nil
        setHits([])
    }

    func showNextHit() {
        guard !searchHits.isEmpty else { return }
        showHit(((currentHit ?? -1) + 1) % searchHits.count)
    }

    func showPreviousHit() {
        guard !searchHits.isEmpty else { return }
        showHit(((currentHit ?? 0) - 1 + searchHits.count) % searchHits.count)
    }

    /// The hits on a page, each with whether it is the current one.
    func hits(onPage page: Int) -> [(hit: SearchHit, current: Bool)] {
        (hitIndexesByPage[page] ?? []).map { (searchHits[$0], $0 == currentHit) }
    }

    private func setHits(_ hits: [SearchHit]) {
        searchHits = hits
        var byPage: [Int: [Int]] = [:]
        for (index, hit) in hits.enumerated() {
            byPage[hit.page, default: []].append(index)
        }
        hitIndexesByPage = byPage
    }

    private func showHit(_ index: Int) {
        guard searchHits.indices.contains(index) else { return }
        currentHit = index
        let hit = searchHits[index]
        guard pages.indices.contains(hit.page), let first = hit.rects.first else { return }
        // Leave some of the page above the place found.
        let top = Double(pages[hit.page].displayRect(first).minY) - 60
        go(toPage: hit.page, top: max(top, 0))
    }

    // MARK: Text recognition

    /// Reads the text on scanned pages with the built-in OCR model. With
    /// `skippingPagesWithText`, pages that have text of their own or were
    /// read before are left out.
    func recognizeText(onPages wanted: [Int], skippingPagesWithText: Bool) {
        guard let document, recognitionTask == nil else { return }
        let targets = wanted.filter { pages.indices.contains($0) }
        guard !targets.isEmpty else { return }
        recognition = RecognitionProgress(done: 0, total: targets.count)
        recognitionTask = Task {
            var wordsRead = 0
            var failed = 0
            for (count, page) in targets.enumerated() where !Task.isCancelled {
                let skip = skippingPagesWithText ? await hasText(page: page, document: document) : false
                if !skip {
                    switch await recognize(page: page, document: document) {
                    case .some(let words): wordsRead += words
                    case .none: failed += 1
                    }
                }
                recognition = RecognitionProgress(done: count + 1, total: targets.count)
            }
            let nothingRead = wordsRead == 0 && !Task.isCancelled && !skippingPagesWithText
            await finishRecognition(failed: failed, nothingRead: nothingRead)
        }
    }

    /// Whether a page has text of its own or was read before.
    private func hasText(page: Int, document: EngineDocument) async -> Bool {
        if recognizedWords[page] != nil { return true }
        return await !TextService.words(document: document, page: page).isEmpty
    }

    private func finishRecognition(failed: Int, nothingRead: Bool) async {
        if let fingerprint {
            await TextService.save(recognizedWords, fingerprint: fingerprint)
        }
        recognition = nil
        recognitionTask = nil
        if failed > 0 {
            notice = String(localized: "Text could not be recognized on \(failed) pages.")
        } else if nothingRead {
            notice = String(localized: "No text was recognized.")
        }
        if !searchQuery.isEmpty { search(for: searchQuery) }
    }

    /// Reads one page and keeps its words; returns how many, or nil when
    /// the page could not be read.
    private func recognize(page: Int, document: EngineDocument) async -> Int? {
        guard let words = try? await TextService.recognize(document: document, page: page) else {
            return nil
        }
        guard !Task.isCancelled else { return 0 }
        recognizedWords[page] = words
        wordCache[page] = nil
        textRevision += 1
        return words.count
    }

    func recognizeCurrentPage() {
        recognizeText(onPages: [currentPage], skippingPagesWithText: false)
    }

    func recognizeAllPages() {
        recognizeText(onPages: Array(pages.indices), skippingPagesWithText: true)
    }

    func stopRecognizing() {
        recognitionTask?.cancel()
    }
}
