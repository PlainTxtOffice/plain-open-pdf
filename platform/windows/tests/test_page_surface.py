import os
import subprocess
import sys
from pathlib import Path

import pytest

os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")

from PySide6.QtCore import QEvent, QPoint, QPointF, QRect, QRectF, Qt
from PySide6.QtGui import (
    QColor,
    QHelpEvent,
    QImage,
    QMouseEvent,
    QPalette,
    QPixmap,
)
from PySide6.QtWidgets import QApplication, QLabel, QWidget

from plain_open_pdf.domains.document.models import PdfPageLink
from plain_open_pdf.gui.views.rendering.page_geometry import (
    _CURRENT_PAGE_BORDER_STYLE,
    _DEFAULT_PAGE_BORDER_STYLE,
)
from plain_open_pdf.gui.views.rendering.page_metrics import PAGE_CONTENT_CHROME
from plain_open_pdf.gui.views.rendering.page_surface import PageSurfaceLabel

_INSET = PAGE_CONTENT_CHROME // 2
_RED = QColor("red")
_WHITE = QColor("white")


def _app() -> QApplication:
    app = QApplication.instance()
    if app is None:
        app = QApplication([])
    return app


def _render_surface(surface: PageSurfaceLabel) -> QImage:
    image = QImage(surface.size(), QImage.Format.Format_ARGB32)
    image.fill(QColor("white"))
    surface.render(image)
    return image


def _send_mouse_event(
    widget: QWidget,
    event_type: QEvent.Type,
    position: QPoint,
    button: Qt.MouseButton = Qt.MouseButton.NoButton,
    modifiers: Qt.KeyboardModifier = Qt.KeyboardModifier.NoModifier,
) -> None:
    """Deliver a mouse event straight to `widget`.

    `QTest.mouseMove` and `QTest.mouseClick` inject events through the window
    system using *global* coordinates. Under the offscreen platform every
    top-level widget is placed at the same geometry, so the window shown
    first swallows the event and the widget under test never receives it.
    That made this test pass alone and fail after any earlier test had shown
    a window. Sending directly to the widget keeps delivery deterministic
    while still exercising the real event handlers.
    """
    no_button = Qt.MouseButton.NoButton
    event = QMouseEvent(
        event_type,
        QPointF(position),
        widget.mapToGlobal(QPointF(position)),
        no_button if event_type == QEvent.Type.MouseMove else button,
        no_button if event_type == QEvent.Type.MouseButtonRelease else button,
        modifiers,
    )
    QApplication.sendEvent(widget, event)


@pytest.mark.parametrize("mode", ["surface", "read", "edit"])
@pytest.mark.parametrize(
    "target",
    [
        {"uri": "https://example.com"},
        {"uri": "mailto:reader@example.com"},
        {"file_path": "other.pdf", "target_page_index": 1},
        {"file_path": "notes.txt"},
    ],
)
def test_external_links_require_ctrl_click(mode, target) -> None:
    """Check both ends of the click without opening any external programs."""
    app = _app()
    surface = PageSurfaceLabel()
    surface.resize(204, 124)
    link = PdfPageLink(bounds=(20.0, 30.0, 140.0, 55.0), **target)
    surface.set_page_links([link])
    surface.set_page_text_words(
        [(40.0, 30.0, 110.0, 55.0, "Footnotes", 0, 0, 0)],
        zoom=1.0,
    )
    if mode == "edit":
        surface.set_edit_selection_enabled(enabled=True)
    else:
        surface.set_text_selection_enabled(enabled=mode == "read")
    activated: list[PdfPageLink] = []
    surface.link_activated.connect(activated.append)
    surface.show()
    app.processEvents()
    widget = surface if mode == "surface" else surface.text_layer()
    point = QPoint(80, 42)
    _send_mouse_event(widget, QEvent.Type.MouseMove, point)
    assert "Ctrl" in surface.toolTip()

    plain = Qt.KeyboardModifier.NoModifier
    control = Qt.KeyboardModifier.ControlModifier
    shift = Qt.KeyboardModifier.ShiftModifier
    press = QEvent.Type.MouseButtonPress
    release = QEvent.Type.MouseButtonRelease
    left = Qt.MouseButton.LeftButton
    for start, end in [
        (plain, plain),
        (shift, shift),
        (plain, control),
        (control, plain),
    ]:
        _send_mouse_event(widget, press, point, left, start)
        _send_mouse_event(widget, release, point, left, end)
        assert activated == []
        assert surface.selected_text() == ""

    _send_mouse_event(widget, press, point, left, control)
    _send_mouse_event(widget, release, QPoint(160, 42), left, control)
    assert activated == []
    _send_mouse_event(widget, press, point, left, control)
    assert activated == []
    assert surface.selected_text() == ""
    _send_mouse_event(
        widget, QEvent.Type.MouseMove, QPoint(81, 42), left, control,
    )
    _send_mouse_event(widget, release, point, left, control)
    assert activated == [link]
    assert surface.selected_text() == ""
    _send_mouse_event(widget, QEvent.Type.MouseMove, QPoint(160, 42))
    assert not surface.toolTip()
    surface.close()


@pytest.mark.parametrize("mode", ["surface", "read", "edit"])
def test_leaving_link_dismisses_visible_hint(mode) -> None:
    """The entire hint appears inside the viewer and leaves with the link."""
    app = _app()
    surface = PageSurfaceLabel()
    surface.resize(204, 124)
    link = PdfPageLink(
        bounds=(20.0, 30.0, 140.0, 55.0),
        uri="https://example.com",
    )
    adjacent = PdfPageLink(
        bounds=(140.0, 30.0, 150.0, 55.0),
        uri="https://example.com",
    )
    surface.set_page_links([link, adjacent])
    if mode == "edit":
        surface.set_edit_selection_enabled(enabled=True)
    else:
        surface.set_text_selection_enabled(enabled=mode == "read")
    surface.show()
    app.processEvents()
    widget = surface if mode == "surface" else surface.text_layer()
    point = QPoint(80, 42)
    _send_mouse_event(widget, QEvent.Type.MouseMove, point)
    assert "Ctrl" in surface.toolTip()
    event = QHelpEvent(QEvent.Type.ToolTip, point, widget.mapToGlobal(point))
    QApplication.sendEvent(widget, event)
    hints = [
        label for label in surface.findChildren(QLabel)
        if label.isVisible() and label.text() == surface.toolTip()
    ]
    assert len(hints) == 1
    hint = hints[0]
    assert not hint.isWindow()
    assert hint.window() is surface
    assert hint.testAttribute(Qt.WidgetAttribute.WA_TransparentForMouseEvents)
    assert surface.rect().contains(hint.geometry())
    initial = hint.geometry()
    _send_mouse_event(widget, QEvent.Type.MouseMove, QPoint(82, 42))
    _send_mouse_event(widget, QEvent.Type.MouseMove, QPoint(86, 42))
    _send_mouse_event(widget, QEvent.Type.MouseMove, QPoint(148, 42))
    assert hint.isVisible() and hint.geometry() == initial
    assert surface.toolTip() == hint.text()
    _send_mouse_event(widget, QEvent.Type.MouseMove, QPoint(160, 42))
    assert not hint.isVisible()
    assert not surface.toolTip()
    surface.close()


@pytest.mark.parametrize(
    "modifier",
    [Qt.KeyboardModifier.NoModifier, Qt.KeyboardModifier.ControlModifier],
)
def test_edit_drag_from_link_selects_region(modifier) -> None:
    """Dragging from a link must still allow a rectangle in Edit PDF."""
    _app()
    surface = PageSurfaceLabel()
    surface.resize(204, 124)
    link = PdfPageLink(
        bounds=(20.0, 30.0, 140.0, 70.0),
        uri="https://example.com",
    )
    surface.set_page_links([link])
    surface.set_edit_selection_enabled(enabled=True)
    activated = []
    surface.link_activated.connect(activated.append)
    widget = surface.text_layer()
    left = Qt.MouseButton.LeftButton
    start, end = QPoint(40, 40), QPoint(110, 60)
    _send_mouse_event(
        widget, QEvent.Type.MouseButtonPress, start, left, modifier,
    )
    _send_mouse_event(widget, QEvent.Type.MouseMove, end, left, modifier)
    _send_mouse_event(
        widget, QEvent.Type.MouseButtonRelease, end, left, modifier,
    )
    assert surface.selected_redaction_rectangles() == [(40, 40, 110, 60)]
    assert activated == []

    # Following a link must not replace a previous editing selection.
    control = Qt.KeyboardModifier.ControlModifier
    _send_mouse_event(widget, QEvent.Type.MouseButtonPress, start, left, control)
    _send_mouse_event(widget, QEvent.Type.MouseButtonRelease, start, left, control)
    assert activated == [link]
    assert surface.selected_redaction_rectangles() == [(40, 40, 110, 60)]


def test_drag_from_link_selects_text_without_opening_it() -> None:
    """Allow intentional selection from a link through ordinary text."""
    _app()
    surface = PageSurfaceLabel()
    surface.resize(204, 124)
    link = PdfPageLink(
        bounds=(20.0, 30.0, 110.0, 55.0),
        uri="https://example.com",
    )
    surface.set_page_links([link])
    surface.set_page_text_words(
        [
            (20.0, 30.0, 110.0, 55.0, "Footnotes", 0, 0, 0),
            (115.0, 30.0, 180.0, 55.0, "Analyst", 0, 0, 1),
        ],
        zoom=1.0,
    )
    surface.set_text_selection_enabled(enabled=True)
    activated = []
    surface.link_activated.connect(activated.append)
    widget = surface.text_layer()
    left = Qt.MouseButton.LeftButton
    start, end = QPoint(80, 42), QPoint(150, 42)
    _send_mouse_event(widget, QEvent.Type.MouseButtonPress, start, left)
    assert surface.selected_text() == ""
    _send_mouse_event(widget, QEvent.Type.MouseMove, end, left)
    _send_mouse_event(widget, QEvent.Type.MouseButtonRelease, end, left)
    assert surface.selected_text() == "Footnotes Analyst"
    assert activated == []
    _send_mouse_event(widget, QEvent.Type.MouseButtonPress, end, left)
    _send_mouse_event(widget, QEvent.Type.MouseButtonRelease, end, left)
    assert surface.selected_text() == "Analyst"


def test_text_overlay_hover_shows_link_feedback_and_keeps_clickable() -> None:
    app = _app()
    link = PdfPageLink(
        bounds=(20.0, 30.0, 140.0, 55.0),
        target_page_index=1,
    )
    activated_links: list[PdfPageLink] = []
    surface = PageSurfaceLabel()
    pixmap = QPixmap(200, 120)
    pixmap.fill(QColor("white"))
    surface.setPixmap(pixmap)
    surface.resize(204, 124)
    surface.set_page_links([link])
    surface.set_text_selection_enabled(enabled=True)
    surface.link_activated.connect(activated_links.append)
    surface.show()
    app.processEvents()

    before_hover = _render_surface(surface)
    _send_mouse_event(
        surface.text_layer(),
        QEvent.Type.MouseMove,
        QPoint(80, 42),
    )
    app.processEvents()
    after_hover = _render_surface(surface)

    assert (
        surface.text_layer().cursor().shape()
        == Qt.CursorShape.PointingHandCursor
    )
    assert before_hover != after_hover

    _send_mouse_event(
        surface.text_layer(),
        QEvent.Type.MouseButtonPress,
        QPoint(80, 42),
        Qt.MouseButton.LeftButton,
    )
    _send_mouse_event(
        surface.text_layer(),
        QEvent.Type.MouseButtonRelease,
        QPoint(80, 42),
        Qt.MouseButton.LeftButton,
    )
    app.processEvents()

    assert activated_links == [link]


def _surface_with_sharp_region() -> PageSurfaceLabel:
    """Return a white 200x120 page with a red region at (20, 30, 50, 40)."""
    surface = PageSurfaceLabel()
    surface.setAlignment(Qt.AlignmentFlag.AlignCenter)
    base = QPixmap(200, 120)
    base.fill(_WHITE)
    surface.setPixmap(base)
    surface.setFixedSize(
        200 + PAGE_CONTENT_CHROME,
        120 + PAGE_CONTENT_CHROME,
    )
    region = QPixmap(50, 40)
    region.fill(_RED)
    surface.set_sharp_region(region, rect=QRectF(20, 30, 50, 40), zoom=1.0)
    return surface


def _content_color(image: QImage, x: int, y: int) -> QColor:
    return image.pixelColor(_INSET + x, _INSET + y)


def _column_page(zoom: float = 1.0) -> PageSurfaceLabel:
    """Two columns and a paragraph painted in the opposite order."""
    _app()
    surface = PageSurfaceLabel()
    surface.resize(600, 420)
    words = [
        (10, 140, 270, 152, "End", 0, 2, 0),
        (10, 120, 270, 132, "Start", 0, 1, 0),
    ]
    for row in range(4):
        top = 30 + row * 20
        words.extend([
            (170, top, 270, top + 12, f"Right{row}", 1, row, 0),
            (10, top, 110, top + 12, f"Left{row}", 2, row, 0),
        ])
    words.append((10, 8, 270, 20, "Title", 3, 0, 0))
    surface.set_page_text_words(words, zoom=zoom)
    surface.set_text_selection_enabled(enabled=True)
    return surface


@pytest.mark.parametrize("zoom", [0.83, 1.0, 1.71])
@pytest.mark.parametrize("reverse", [False, True])
def test_column_selection_in_both_directions(zoom, reverse) -> None:
    """Holding in the gap keeps the moving endpoint on its original word."""
    surface = _column_page(zoom)
    layer = surface.text_layer()
    button = Qt.MouseButton.LeftButton

    def point(across, down):
        return QPoint(round(across * zoom), round(down * zoom))

    start, end = point(55, 56), point(200, 56)
    edge = point(200, 36) if reverse else point(98, 76)
    if reverse:
        start, end = end, start
    _send_mouse_event(layer, QEvent.Type.MouseButtonPress, start, button)
    _send_mouse_event(layer, QEvent.Type.MouseMove, edge, button)
    before = "Right0\nRight1" if reverse else "Left1\nLeft2"
    assert surface.selected_text() == before
    for down in (76, 96, 36, 56):
        _send_mouse_event(layer, QEvent.Type.MouseMove, point(140, down), button)
        assert surface.selected_text() == before
    _send_mouse_event(layer, QEvent.Type.MouseMove, end, button)
    _send_mouse_event(layer, QEvent.Type.MouseButtonRelease, end, button)
    assert surface.selected_text() == "Left1\nLeft2\nLeft3\nRight0\nRight1"
    assert surface.selected_word_rectangles() == [
        (10, 50, 110, 62), (10, 70, 110, 82), (10, 90, 110, 102),
        (170, 30, 270, 42), (170, 50, 270, 62),
    ]


@pytest.mark.parametrize(
    ("across", "prefix"),
    [(200, ""), (50, "Left1\nLeft2\nLeft3\nRight0\n")],
)
def test_drag_up_from_full_width_text(across, prefix) -> None:
    """A drag up through the gutter waits at the paragraph's first word."""
    surface = _column_page()
    layer = surface.text_layer()
    button = Qt.MouseButton.LeftButton
    start = QPoint(230, 146)
    _send_mouse_event(layer, QEvent.Type.MouseButtonPress, start, button)
    for down in (126, 96, 56):
        _send_mouse_event(layer, QEvent.Type.MouseMove, QPoint(140, down), button)
        assert surface.selected_text() == "Start\nEnd"
    end = QPoint(across, 56)
    _send_mouse_event(layer, QEvent.Type.MouseMove, end, button)
    _send_mouse_event(layer, QEvent.Type.MouseButtonRelease, end, button)
    assert surface.selected_text() == prefix + "Right1\nRight2\nRight3\nStart\nEnd"


def test_drag_past_header_and_box_in_printed_article() -> None:
    """A late-painted header and link must not pull in later paragraphs."""
    _app()
    surface = PageSurfaceLabel()
    surface.resize(480, 320)
    surface.set_page_text_words(
        [
            (90, 30, 280, 50, "Heading", 0, 0, 0),
            (90, 30, 280, 50, "Heading", 0, 1, 0),
            (30, 90, 130, 102, "Intro", 1, 0, 0),
            (30, 150, 270, 162, "Later", 2, 0, 0),
            (50, 120, 170, 132, "Box", 3, 0, 0),
            (10, 5, 50, 15, "Date", 4, 0, 0),
        ],
        zoom=1.0,
    )
    surface.set_text_selection_enabled(enabled=True)
    layer = surface.text_layer()
    button = Qt.MouseButton.LeftButton
    _send_mouse_event(layer, QEvent.Type.MouseButtonPress, QPoint(75, 95), button)
    _send_mouse_event(layer, QEvent.Type.MouseMove, QPoint(29, 40), button)
    assert surface.selected_text() == "Heading\nIntro"
    _send_mouse_event(layer, QEvent.Type.MouseMove, QPoint(29, 10), button)
    assert surface.selected_text() == "Date\nHeading\nIntro"
    _send_mouse_event(layer, QEvent.Type.MouseMove, QPoint(95, 125), button)
    assert surface.selected_text() == "Intro\nBox"


def test_drag_targets_word_inside_overlapping_line_bounds() -> None:
    """The taller line above a word must not steal a direct hit."""
    _app()
    surface = PageSurfaceLabel()
    surface.resize(240, 180)
    surface.set_page_text_words(
        [
            (10, 0, 20, 40, "Tall", 0, 0, 0),
            (40, 36, 60, 42, "Here", 0, 1, 0),
            (61, 36, 90, 42, "Next", 0, 1, 1),
            (40, 70, 90, 82, "End", 0, 2, 0),
        ],
        zoom=1.0,
    )
    surface.set_text_selection_enabled(enabled=True)
    layer = surface.text_layer()
    left = Qt.MouseButton.LeftButton
    _send_mouse_event(layer, QEvent.Type.MouseButtonPress, QPoint(62, 39), left)
    assert surface.selected_text() == "Next"
    _send_mouse_event(layer, QEvent.Type.MouseMove, QPoint(65, 76), left)
    assert surface.selected_text() == "Next\nEnd"
    _send_mouse_event(layer, QEvent.Type.MouseButtonRelease, QPoint(50, 39), left)
    assert surface.selected_text() == "Here Next"


def test_uneven_columns_and_partial_last_line() -> None:
    """Include the unmatched left line before switching to the right."""
    _app()
    surface = PageSurfaceLabel()
    surface.resize(390, 250)
    surface.set_page_text_words(
        [
            (180, 26, 280, 36, "other", 0, 0, 0),
            (180, 42, 300, 52, "side", 0, 1, 0),
            (10, 20, 130, 30, "first", 1, 0, 0),
            (10, 36, 130, 46, "second", 1, 1, 0),
            (10, 52, 100, 62, "third", 1, 2, 0),
            (10, 85, 120, 95, "wide", 2, 0, 0),
            (125, 85, 310, 95, "paragraph", 2, 0, 1),
        ],
        zoom=1.0,
    )
    surface.set_text_selection_enabled(enabled=True)
    layer = surface.text_layer()
    layer.selectAll()
    assert surface.selected_text() == (
        "first\nsecond\nthird\nother\nside\nwide paragraph"
    )
    button = Qt.MouseButton.LeftButton
    _send_mouse_event(layer, QEvent.Type.MouseButtonPress, QPoint(50, 90), button)
    _send_mouse_event(layer, QEvent.Type.MouseMove, QPoint(160, 36), button)
    assert surface.selected_text() == "wide"
    _send_mouse_event(layer, QEvent.Type.MouseButtonRelease, QPoint(50, 55), button)
    assert surface.selected_text() == "third\nother\nside\nwide"


def test_financial_rows_stay_together() -> None:
    """A repeated gap before a column of amounts is not a prose gutter."""
    _app()
    surface = PageSurfaceLabel()
    surface.set_page_text_words(
        [
            (180, 20, 280, 30, "Value", 0, 0, 0),
            (180, 36, 280, 46, "$1,290", 0, 1, 0),
            (180, 52, 280, 62, "£480", 0, 2, 0),
            (10, 20, 130, 30, "Item", 1, 0, 0),
            (10, 36, 130, 46, "Revenue", 1, 1, 0),
            (10, 52, 130, 62, "Cost", 1, 2, 0),
        ],
        zoom=1.0,
    )
    surface.text_layer().selectAll()
    assert surface.selected_text() == "Item Value\nRevenue $1,290\nCost £480"


def test_sideways_text_keeps_its_original_flow() -> None:
    """Words on a turned line must not be sorted by vertical position."""
    _app()
    surface = PageSurfaceLabel()
    surface.set_page_text_words(
        [
            (30, 90, 42, 115, "first", 0, 0, 0),
            (30, 50, 42, 84, "second", 0, 0, 1),
            (30, 10, 42, 44, "third", 0, 0, 2),
        ],
        zoom=1.0,
    )
    surface.set_text_selection_enabled(enabled=True)
    layer = surface.text_layer()
    button = Qt.MouseButton.LeftButton
    _send_mouse_event(layer, QEvent.Type.MouseButtonPress, QPoint(35, 103), button)
    _send_mouse_event(layer, QEvent.Type.MouseMove, QPoint(35, 32), button)
    assert surface.selected_text() == "first second third"


def test_selection_paints_and_accepts_drags_at_each_zoom() -> None:
    """A wheel preview rescales a page without loading its words again."""
    _app()
    surface = PageSurfaceLabel()
    surface.setStyleSheet(_DEFAULT_PAGE_BORDER_STYLE)
    surface.setFixedSize(350 + PAGE_CONTENT_CHROME, 230 + PAGE_CONTENT_CHROME)
    words = [
        (40.0, 40.0, 64.0, 52.0, "one", 0, 0, 0),
        (76.0, 40.0, 96.0, 52.0, "two", 0, 0, 1),
        (115.0, 80.0, 135.0, 94.0, "three", 0, 1, 0),
    ]
    surface.set_page_text_words(words, zoom=0.83)
    surface.set_text_selection_enabled(enabled=True)
    layer = surface.text_layer()
    layer.select_word_range(0, 1)
    left = Qt.MouseButton.LeftButton
    for zoom in (1.31, 1.71, 0.65, 2.0):
        surface.set_page_zoom(zoom=zoom)
        assert surface.selected_text() == "one two"
        assert surface.selected_word_rectangles() == [w[:4] for w in words[:2]]
        image = _render_surface(surface)
        color = _content_color(image, round(52 * zoom), round(46 * zoom))
        assert color.blue() > color.red()
        assert _content_color(image, 43, 38) == _WHITE
        layer.clear_selection()
        start = QPoint(round(86 * zoom), round(46 * zoom))
        end = QPoint(round(52 * zoom), round(46 * zoom))
        _send_mouse_event(layer, QEvent.Type.MouseButtonPress, start, left)
        _send_mouse_event(layer, QEvent.Type.MouseMove, end, left)
        _send_mouse_event(layer, QEvent.Type.MouseButtonRelease, end, left)
        assert surface.selected_text() == "one two"


def test_zoom_keeps_edit_target_and_highlight_in_page_coordinates() -> None:
    _app()
    surface = PageSurfaceLabel()
    surface.setStyleSheet(_DEFAULT_PAGE_BORDER_STYLE)
    surface.setFixedSize(320, 210)
    surface.set_page_zoom(zoom=0.8)
    surface.set_edit_selection_enabled(enabled=True)
    target = (40.0, 50.0, 110.0, 85.0)
    surface.select_region_rectangle(target)
    surface.text_layer().set_edit_highlight((55.0, 55.0, 90.0, 75.0))
    surface.set_page_zoom(zoom=2.0)
    assert surface.selected_redaction_rectangles() == [target]
    image = _render_surface(surface)
    assert _content_color(image, 55, 50) == _WHITE
    highlight = _content_color(image, 140, 130)
    rectangle = _content_color(image, 96, 130)
    assert highlight.red() < rectangle.red() < _WHITE.red()


def test_link_hit_area_follows_zoom_before_the_page_rerenders() -> None:
    _app()
    surface = PageSurfaceLabel()
    surface.set_page_zoom(zoom=0.8)
    # The document supplies links in pixels at the current render zoom.
    link = PdfPageLink(bounds=(40, 40, 80, 60), uri="https://example.com")
    surface.set_page_links([link])
    assert surface.has_link_at(QPointF(60, 50))
    surface.set_page_zoom(zoom=2.0)
    assert surface.has_link_at(QPointF(150, 125))
    assert not surface.has_link_at(QPointF(60, 50))


def test_sharp_region_paints_inside_its_rectangle_only() -> None:
    _app()
    surface = _surface_with_sharp_region()
    size_before = surface.size()

    image = _render_surface(surface)

    assert surface.sharp_region() == QRectF(20, 30, 50, 40)
    assert surface.size() == size_before
    assert _content_color(image, 20, 30) == _RED
    assert _content_color(image, 69, 69) == _RED
    assert _content_color(image, 19, 30) == _WHITE
    assert _content_color(image, 20, 29) == _WHITE
    assert _content_color(image, 70, 50) == _WHITE
    assert _content_color(image, 40, 70) == _WHITE


def test_sharp_region_uses_the_pixel_ratio_of_its_pixmap() -> None:
    _app()
    surface = _surface_with_sharp_region()
    region = QPixmap(100, 80)
    region.fill(_RED)
    region.setDevicePixelRatio(2.0)
    surface.set_sharp_region(region, rect=QRectF(20, 30, 50, 40), zoom=1.0)

    image = _render_surface(surface)

    assert _content_color(image, 21, 31) == _RED
    assert _content_color(image, 68, 68) == _RED
    assert _content_color(image, 72, 50) == _WHITE
    assert _content_color(image, 40, 72) == _WHITE


# Paints a patterned region on a page label inside a parent widget and
# checks that the parent shows every pixel of the pattern exactly once,
# for several label positions. It runs in its own process because the
# screen's pixel ratio is fixed when the application starts.
_PIXEL_GRID_SCRIPT = """
import sys

from PySide6.QtCore import QRect, QRectF
from PySide6.QtGui import QImage, QPixmap
from PySide6.QtWidgets import QApplication, QWidget

from plain_open_pdf.gui.views.rendering.page_surface import PageSurfaceLabel

ratio = float(sys.argv[1])
app = QApplication([])
assert abs(app.devicePixelRatio() - ratio) < 1e-6, app.devicePixelRatio()
width, height = 1280, 384
samples = bytearray(width * height * 4)
for y in range(height):
    for x in range(width):
        at = (y * width + x) * 4
        samples[at] = (x * 37) & 255
        samples[at + 1] = (y * 91) & 255
        samples[at + 2] = (x + y) & 255
        samples[at + 3] = 255
pattern = QImage(
    bytes(samples), width, height, width * 4, QImage.Format.Format_RGB32
).copy()
pattern.setDevicePixelRatio(ratio)
parent = QWidget()
parent.resize(900, 400)
surface = PageSurfaceLabel()
surface.setParent(parent)
surface.setFixedSize(820, 320)
left, top = 64, 128
surface.set_sharp_region(
    QPixmap.fromImage(pattern.copy(left, top, width - left, height - top)),
    rect=QRectF(
        left / ratio,
        top / ratio,
        (width - left) / ratio,
        (height - top) / ratio,
    ),
    zoom=1.0,
)
inside_x = int(left / ratio) + 12
inside_y = int(top / ratio) + 12
for position in ((24, 12), (25, 13), (26, 14), (27, 15)):
    surface.move(*position)
    shown = parent.grab(
        QRect(position[0] + inside_x, position[1] + inside_y, 600, 100)
    ).toImage().convertToFormat(QImage.Format.Format_RGB32)
    matches = [
        (x, y)
        for y in range(64)
        for x in range(64)
        if shown == pattern.copy(
            left + x, top + y, shown.width(), shown.height()
        ).convertToFormat(QImage.Format.Format_RGB32)
    ]
    if len(matches) != 1:
        print("region pixels were resampled at label position", position)
        sys.exit(1)
"""


@pytest.mark.parametrize("pixel_ratio", ["1.25", "1.5", "1.75"])
def test_sharp_region_keeps_its_pixels_on_a_fractional_screen(
    pixel_ratio: str,
) -> None:
    result = subprocess.run(
        [sys.executable, "-c", _PIXEL_GRID_SCRIPT, pixel_ratio],
        capture_output=True,
        check=False,
        cwd=Path(__file__).resolve().parents[1],
        env={
            **os.environ,
            "QT_QPA_PLATFORM": "offscreen",
            "QT_SCALE_FACTOR": pixel_ratio,
            "QT_SCALE_FACTOR_ROUNDING_POLICY": "PassThrough",
        },
        text=True,
        timeout=180,
    )

    assert result.returncode == 0, result.stdout + result.stderr


def test_sharp_region_stretches_with_the_page_zoom() -> None:
    _app()
    surface = _surface_with_sharp_region()

    surface.set_page_zoom(zoom=2.0)
    image = _render_surface(surface)

    assert _content_color(image, 30, 40) == _WHITE
    assert _content_color(image, 42, 62) == _RED
    assert _content_color(image, 137, 110) == _RED
    assert _content_color(image, 143, 100) == _WHITE


def test_clear_sharp_region_removes_it() -> None:
    _app()
    surface = _surface_with_sharp_region()

    surface.clear_sharp_region()
    image = _render_surface(surface)

    assert surface.sharp_region() is None
    assert _content_color(image, 40, 50) == _WHITE


def test_links_still_work_with_a_sharp_region() -> None:
    app = _app()
    link = PdfPageLink(
        bounds=(20.0, 30.0, 140.0, 55.0),
        target_page_index=1,
    )
    activated_links: list[PdfPageLink] = []
    surface = _surface_with_sharp_region()
    surface.set_page_links([link])
    surface.link_activated.connect(activated_links.append)
    surface.show()
    app.processEvents()
    position = QPoint(_INSET + 80, _INSET + 42)

    before_hover = _render_surface(surface)
    _send_mouse_event(surface, QEvent.Type.MouseMove, position)
    app.processEvents()
    after_hover = _render_surface(surface)
    _send_mouse_event(
        surface,
        QEvent.Type.MouseButtonPress,
        position,
        Qt.MouseButton.LeftButton,
    )
    app.processEvents()

    assert surface.cursor().shape() == Qt.CursorShape.PointingHandCursor
    assert before_hover != after_hover
    assert _content_color(after_hover, 30, 40) == _RED
    assert activated_links == [link]
    surface.close()


@pytest.mark.parametrize(
    "style",
    [_DEFAULT_PAGE_BORDER_STYLE, _CURRENT_PAGE_BORDER_STYLE],
)
def test_page_border_styles_leave_the_same_area_for_the_page(
    style: str,
) -> None:
    _app()
    surface = PageSurfaceLabel()
    surface.setStyleSheet(style)
    surface.setFixedSize(100 + PAGE_CONTENT_CHROME, 80 + PAGE_CONTENT_CHROME)
    surface.ensurePolished()

    # A smaller area would crop the page image at its edges.
    assert surface.contentsRect() == QRect(_INSET, _INSET, 100, 80)


@pytest.mark.parametrize(
    "style",
    [_DEFAULT_PAGE_BORDER_STYLE, _CURRENT_PAGE_BORDER_STYLE],
)
@pytest.mark.parametrize(
    ("background", "text"), [("#202020", "#eeeeee"), ("#ffffdc", "#101010")]
)
def test_page_style_preserves_tooltip_colors(style, background, text) -> None:
    """Keep the page's white paper and frame off a themed popup label."""
    _app()
    surface = PageSurfaceLabel()
    surface.setStyleSheet(style)
    popup = QLabel(surface, Qt.WindowType.ToolTip)
    palette = popup.palette()
    palette.setColor(QPalette.ColorRole.Window, QColor(background))
    palette.setColor(QPalette.ColorRole.WindowText, QColor(text))
    popup.setPalette(palette)
    popup.ensurePolished()

    assert popup.palette().window().color() == QColor(background)
    assert popup.palette().windowText().color() == QColor(text)
    assert popup.contentsRect() == popup.rect()
