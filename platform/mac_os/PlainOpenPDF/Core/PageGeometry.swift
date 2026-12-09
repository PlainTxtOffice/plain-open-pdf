import CoreGraphics

/// Converts between a page's own space (points from the bottom left of the
/// unrotated page) and the page as displayed (points from its top left, the
/// vertical axis running down), the way the engine does.
nonisolated extension PageInfo {
    /// Where a point of the page lies on the displayed page.
    func displayPoint(pageX: Double, pageY: Double) -> CGPoint {
        switch rotation {
        case 90: CGPoint(x: pageY - cropBox.bottom, y: pageX - cropBox.left)
        case 180: CGPoint(x: cropBox.right - pageX, y: pageY - cropBox.bottom)
        case 270: CGPoint(x: cropBox.top - pageY, y: cropBox.right - pageX)
        default: CGPoint(x: pageX - cropBox.left, y: cropBox.top - pageY)
        }
    }

    /// The point of the page shown at a place on the displayed page.
    func pagePoint(displayed point: CGPoint) -> CGPoint {
        switch rotation {
        case 90: CGPoint(x: cropBox.left + point.y, y: cropBox.bottom + point.x)
        case 180: CGPoint(x: cropBox.right - point.x, y: cropBox.bottom + point.y)
        case 270: CGPoint(x: cropBox.right - point.y, y: cropBox.top - point.x)
        default: CGPoint(x: cropBox.left + point.x, y: cropBox.top - point.y)
        }
    }

    /// The rectangle a page rectangle covers on the displayed page.
    func displayRect(_ rect: PageRect) -> CGRect {
        let first = displayPoint(pageX: rect.left, pageY: rect.bottom)
        let second = displayPoint(pageX: rect.right, pageY: rect.top)
        return CGRect(
            x: min(first.x, second.x), y: min(first.y, second.y), width: abs(first.x - second.x),
            height: abs(first.y - second.y))
    }
}
