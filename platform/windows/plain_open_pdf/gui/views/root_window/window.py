"""Main application window for the PDF viewer."""

from __future__ import annotations

import logging
from pathlib import Path
from threading import Lock
from typing import TYPE_CHECKING

from PySide6 import QtGui
from PySide6.QtCore import (
    QEvent,
    QObject,
    QRect,
    QSize,
    Qt,
    QThreadPool,
    QTimer,
)
from PySide6.QtGui import (
    QAction,
    QCloseEvent,
    QGuiApplication,
    QKeyEvent,
    QWheelEvent,
)
from PySide6.QtWidgets import (
    QFileDialog,
    QFrame,
    QHBoxLayout,
    QInputDialog,
    QLabel,
    QLineEdit,
    QListView,
    QListWidget,
    QMainWindow,
    QMessageBox,
    QPushButton,
    QScrollArea,
    QSlider,
    QSpinBox,
    QStackedWidget,
    QStatusBar,
    QStyle,
    QTextEdit,
    QToolBar,
    QToolButton,
    QVBoxLayout,
    QWidget,
)

from plain_open_pdf.adapters.document.errors import PDF_IO_ERRORS
from plain_open_pdf.adapters.ocr.results import (
    OcrResultStore,
    local_ocr_result_store,
)
from plain_open_pdf.adapters.persistence.desktop import DesktopPersistence
from plain_open_pdf.application.document.rename import DocumentFileRenamer
from plain_open_pdf.application.document.session import PdfDocument
from plain_open_pdf.config.path_handler import DATA_DIR
from plain_open_pdf.domains.document.errors import (
    IncorrectPasswordError,
    PasswordRequiredError,
)
from plain_open_pdf.gui.models.document_session import TabView
from plain_open_pdf.gui.models.window_state import (
    MAX_THUMBNAIL_SPACING,
    OcrState,
    RenderGenerations,
    SearchState,
    SyncGuards,
)
from plain_open_pdf.gui.ocr.workflow import OcrWorkflowMixin
from plain_open_pdf.gui.views.appearance import set_hint_text, set_initial_size
from plain_open_pdf.gui.views.dialogs.continuous_page_dialog import (
    ask_continuous_page_options,
)
from plain_open_pdf.gui.views.dialogs.properties_dialog import (
    DocumentPropertyValues,
    prompt_document_properties,
)
from plain_open_pdf.gui.views.menus.file_menu_bar import build_menu_bar
from plain_open_pdf.gui.views.menus.help import feedback
from plain_open_pdf.gui.views.menus.help.about_plain_open_pdf import (
    APP_NAME,
    DISTRIBUTION,
    show_about_plain_open_pdf_dialog,
)
from plain_open_pdf.gui.views.menus.toolbars import build_toolbar
from plain_open_pdf.gui.views.rendering.document_selection import (
    DocumentSelection,
)
from plain_open_pdf.gui.views.rendering.page_geometry import PageGeometryMixin
from plain_open_pdf.gui.views.rendering.page_render_cache import (
    PageRenderCacheMixin,
)
from plain_open_pdf.gui.views.rendering.regions.render_queue import (
    PageRegionQueueMixin,
)
from plain_open_pdf.gui.views.rendering.render_handle_cache import (
    RENDER_HANDLE_CACHE,
)
from plain_open_pdf.gui.views.rendering.selection import PageSelectionMixin
from plain_open_pdf.gui.views.rendering.zoom.interaction import (
    ZoomInteractionMixin,
    ZoomScrollRestore,
)
from plain_open_pdf.gui.views.rendering.zoom.preview import (
    ZOOM_SETTLE_INTERVAL_MS,
    ZoomPreviewGesture,
    ZoomPreviewMixin,
)
from plain_open_pdf.gui.views.root_window.document_sync import DocumentSyncMixin
from plain_open_pdf.gui.views.root_window.file_drop import (
    FileDropMixin,
    NotesTextEdit,
)
from plain_open_pdf.gui.views.root_window.navigation.bookmarks import (
    BookmarkNavigationMixin,
)
from plain_open_pdf.gui.views.root_window.navigation.view_panes import (
    PaneLayout,
)
from plain_open_pdf.gui.views.root_window.panes.bookmark_pane import (
    BookmarkPane,
)
from plain_open_pdf.gui.views.root_window.panes.edit_mode_bar import (
    EditModeBar,
)
from plain_open_pdf.gui.views.root_window.panes.thumbnail_list import (
    ThumbnailList,
)
from plain_open_pdf.gui.views.root_window.panes.thumbnails import (
    ThumbnailNavigationMixin,
)
from plain_open_pdf.gui.views.root_window.persistence import PersistenceMixin
from plain_open_pdf.gui.views.root_window.tabs.document_tabs import (
    DocumentTabBar,
    DocumentTabsMixin,
)
from plain_open_pdf.gui.views.search.search_highlighting import (
    SearchHighlightMixin,
)
from plain_open_pdf.gui.views.search.search_navigation import (
    SearchNavigationMixin,
)
from plain_open_pdf.gui.views.workflows.file_rename import (
    FileRenameWorkflowMixin,
)
from plain_open_pdf.gui.views.workflows.printing import PrintingWorkflowMixin
from plain_open_pdf.gui.views.workflows.text_editing import TextEditingMixin

if TYPE_CHECKING:
    from plain_open_pdf.adapters.ocr.backend import PdfOcrBackend
    from plain_open_pdf.gui.models.document_session import DocumentSession


logger = logging.getLogger(__name__)

_PANE_SETTINGS_PATH = DATA_DIR / "ui-state.json"
_DOCUMENT_PASSWORDS_PATH = DATA_DIR / "document-passwords.json"
_OCR_CACHE_DIRECTORY = DATA_DIR / "ocr-cache"
_RENDER_HANDLE_RELEASE_TIMEOUT_MS = 5000


class _PreferredWidthPane(QWidget):
    """Use the preview width as the initial size of the thumbnail dock."""

    def __init__(self, preferred_width: int) -> None:
        super().__init__()
        self._preferred_width = preferred_width

    def sizeHint(self) -> QSize:  # noqa: N802
        return QSize(self._preferred_width, super().sizeHint().height())


class MainWindow(
    BookmarkNavigationMixin,
    TextEditingMixin,
    PageSelectionMixin,
    DocumentSyncMixin,
    DocumentTabsMixin,
    FileDropMixin,
    FileRenameWorkflowMixin,
    OcrWorkflowMixin,
    PageGeometryMixin,
    PageRegionQueueMixin,
    PageRenderCacheMixin,
    PersistenceMixin,
    PrintingWorkflowMixin,
    SearchHighlightMixin,
    SearchNavigationMixin,
    ThumbnailNavigationMixin,
    ZoomInteractionMixin,
    ZoomPreviewMixin,
    QMainWindow,
):
    """Desktop shell for viewing and lightly editing PDFs."""

    if TYPE_CHECKING:
        _open_action: QAction
        _save_action: QAction
        _save_as_action: QAction
        _save_continuous_page_action: QAction
        _export_notes_action: QAction
        _run_ocr_page_action: QAction
        _run_ocr_document_action: QAction
        _rename_file_action: QAction
        _print_action: QAction
        _properties_action: QAction
        _close_tab_action: QAction
        _settings_action: QAction
        _exit_action: QAction
        _history_back_shortcut_action: QAction
        _history_forward_shortcut_action: QAction
        _previous_page_shortcut_action: QAction
        _next_page_shortcut_action: QAction
        _zoom_out_shortcut_action: QAction
        _zoom_in_shortcut_action: QAction
        _actual_size_action: QAction
        _fit_width_action: QAction
        _fit_page_action: QAction
        _single_page_view_action: QAction
        _find_action: QAction
        _previous_match_action: QAction
        _next_match_action: QAction
        _edit_pdf_action: QAction
        _remove_selected_text_action: QAction
        _insert_page_before_action: QAction
        _insert_page_after_action: QAction
        _rotate_right_action: QAction
        _bookmarks_pane_action: QAction
        _thumbnails_pane_action: QAction
        _text_pane_action: QAction
        _notes_pane_action: QAction
        _switch_tabs_with_wheel_action: QAction
        _browse_mouse_mode_action: QAction
        _text_selection_mouse_mode_action: QAction
        _keyboard_shortcuts_action: QAction
        _about_action: QAction
        _mouse_mode_indicator: QToolButton
        _move_page_up_button: QToolButton
        _move_page_down_button: QToolButton
        _search_bar: QWidget
        _search_bar_action: QAction
        _search_status_label: QLabel
        _search_debounce_timer: QTimer
        _document_tabs: DocumentTabBar
        _document_tabs_toolbar: QToolBar

    def __init__(
        self,
        *,
        initial_path: Path | None = None,
        ocr_backend: PdfOcrBackend | None = None,
        ocr_cache: OcrResultStore | None = None,
        ocr_unavailable_message: str | None = None,
    ) -> None:
        """Initialize the main PDF viewer window.

        - Builds the navigation, page, and search widgets before the window is
          shown.
        - Opens `initial_path` immediately when provided.
        """
        super().__init__()
        self._ocr_backend = ocr_backend
        self._ocr_cache = (
            ocr_cache
            if ocr_cache is not None
            else local_ocr_result_store(_OCR_CACHE_DIRECTORY)
        )
        self._ocr_unavailable_message = ocr_unavailable_message
        self._initialize_state()
        self._configure_window_shell()
        self._build_document_view()
        self._build_side_panes()
        self._build_reading_panes()
        self._build_page_controls()
        self._build_toolbar()
        self._build_document_tabs()
        self._build_menu_bar()
        self._initialize_document_tabs()
        self._restore_pane_visibility_settings()
        self.setStatusBar(QStatusBar())
        self._refresh_actions()
        self._update_status_bar()

        if initial_path is not None:
            self._open_path_in_tab(initial_path)
            if self._document.state.current_page_index:
                # The scroll bars acquire their ranges when Qt shows the window.
                QTimer.singleShot(0, self._scroll_to_current_page)

    def _initialize_state(self) -> None:
        """Initialize transient viewer state used by the window."""
        self._document = self._new_document_reader()
        self._tab_sessions: list[DocumentSession] = []
        self._active_tab_index = -1
        self._ocr = OcrState()
        self._sync = SyncGuards()
        self._search = SearchState()
        self._generations = RenderGenerations()
        self._search_debounce_timer = QTimer(self)
        self._search_debounce_timer.setSingleShot(True)
        self._search_debounce_timer.setInterval(200)
        self._search_debounce_timer.timeout.connect(
            self._run_search,
        )
        self._pending_zoom_scroll_restore: ZoomScrollRestore | None = None
        self._zoom_preview_gesture: ZoomPreviewGesture | None = None
        self._zoom_settle_timer = QTimer(self)
        self._zoom_settle_timer.setSingleShot(True)
        self._zoom_settle_timer.setInterval(ZOOM_SETTLE_INTERVAL_MS)
        self._zoom_settle_timer.timeout.connect(
            self._settle_zoom_preview,
        )
        self._pending_page_indexes: dict[int, int] = {}
        self._desired_page_indexes: set[int] = set()
        self._render_request_counter = 0
        self._render_request_lock = Lock()
        self._render_scope_generation = 0
        self._render_scope_page_indexes: frozenset[int] = frozenset()
        self._initialize_region_state()
        self._thumbnail_pending_pages: set[int] = set()
        self._thumbnail_rerender_timer = QTimer(self)
        self._thumbnail_rerender_timer.setSingleShot(True)
        self._thumbnail_rerender_timer.setInterval(200)
        self._thumbnail_rerender_timer.timeout.connect(
            self._rerender_thumbnails,
        )
        self._page_top_offsets: list[int] = []
        self._page_bottom_offsets: list[int] = []
        self._bookmark_item_by_page = {}
        self._bookmark_pages_sorted = []
        self._is_text_selection_mode = True
        self._is_pdf_edit_mode = False
        self._edit_selection_summary = ""
        self._single_page_view_enabled = False
        self._mouse_mode_indicator = QToolButton()
        self._persistence = DesktopPersistence(
            preferences_path=_PANE_SETTINGS_PATH,
            passwords_path=_DOCUMENT_PASSWORDS_PATH,
        )
        self._file_renamer = DocumentFileRenamer()
        self._is_restoring_pane_visibility = True
        self._thread_pool = QThreadPool.globalInstance()

    def _initialize_region_state(self) -> None:
        """Initialize the bookkeeping for large pages rendered in part.

        - `_pending_page_regions` maps a page to the region request still
          running: its token, its rectangle, and whether that includes
          the scroll margins.
        - `_pending_base_pages` maps a page to the token of the blurry
          whole-page request still running.
        - `_failed_page_indexes` names the pages whose render failed
          since the pages were last laid out or zoomed. A large page in
          it shows its message and is not rendered again until then.
        """
        self._pending_page_regions: dict[int, tuple[int, QRect, bool]] = {}
        self._pending_base_pages: dict[int, int] = {}
        self._failed_page_indexes: set[int] = set()

    def _new_document_reader(self) -> PdfDocument:
        """Return one document reader configured with the OCR backend."""
        return PdfDocument(ocr_backend=self._ocr_backend)

    def _configure_window_shell(self) -> None:
        """Configure the top-level window frame."""
        self.setWindowTitle(APP_NAME)
        set_initial_size(self, 1100, 800)
        self.setAcceptDrops(True)

    def _render_device_pixel_ratio(self) -> float:
        """Return the screen scale used for PDF rasterization."""
        screen = self.screen()
        if screen is None:
            screen = QGuiApplication.primaryScreen()
        if screen is None:
            return 1.0

        return max(screen.devicePixelRatio(), 1.0)

    def _new_tab_view(self) -> TabView:
        """Build one independently scrollable page area and thumbnail list."""
        container = QWidget()
        layout = QVBoxLayout(container)
        layout.setContentsMargins(24, 24, 24, 24)
        layout.setSpacing(20)
        layout.setAlignment(Qt.AlignmentFlag.AlignTop)
        area = QScrollArea()
        area.setWidget(container)
        area.setWidgetResizable(True)
        area.viewport().setFocusPolicy(Qt.FocusPolicy.StrongFocus)
        area.viewport().installEventFilter(self)
        self._document_stack.addWidget(area)
        thumbnails = self._build_thumbnail_list()
        self._thumbnail_stack.addWidget(thumbnails)
        view = TabView(
            area=area,
            container=container,
            layout=layout,
            thumbnails=thumbnails,
            pixel_ratio=self._render_device_pixel_ratio(),
        )
        view.selection = DocumentSelection(view, self._ensure_page_words_loaded)
        return view

    def _bind_tab_view(self, view: TabView) -> None:
        """Point the window's rendering and navigation controls at one tab."""
        pixel_ratio = self._render_device_pixel_ratio()
        if view.pixel_ratio != pixel_ratio:
            view.pixel_ratio = pixel_ratio
            view.invalidate_page_images()
        self._tab_view = view
        self._document_scroll_area = view.area
        self._document_container = view.container
        self._document_layout = view.layout
        self._page_labels = view.labels
        self._visible_page_indexes = view.page_indexes
        self._rendered_page_indexes = view.rendered_pages
        self._region_page_indexes = view.region_pages
        self._sharp_regions = view.sharp_regions
        self._words_loaded_pages = view.words_loaded
        self._highlighted_page_index = view.highlighted_page
        self._thumbnail_list = view.thumbnails
        self._thumbnail_rendered_pages = view.rendered_thumbnails
        self._rebuild_page_geometry_cache()
        self._tab_connections = (
            view.area.verticalScrollBar().valueChanged.connect(
                self._handle_document_scrolled,
            ),
            view.area.horizontalScrollBar().valueChanged.connect(
                self._handle_document_scrolled,
            ),
            view.thumbnails.currentRowChanged.connect(
                self._handle_thumbnail_selected,
            ),
            view.thumbnails.verticalScrollBar().valueChanged.connect(
                self._handle_thumbnail_list_scrolled,
            ),
            view.thumbnails.horizontalScrollBar().valueChanged.connect(
                self._handle_thumbnail_list_scrolled,
            ),
        )

    def _unbind_tab_view(self) -> None:
        """Stop the outgoing tab's controls from navigating its successor."""
        for connection in self._tab_connections:
            QObject.disconnect(connection)
        self._clear_tab_selections()
        view = self._tab_view
        view.highlighted_page = self._highlighted_page_index
        view.edit_mode = self._is_pdf_edit_mode
        self._search_debounce_timer.stop()
        self._thumbnail_pending_pages.clear()
        self._trim_tab_thumbnails()
        if self._thumbnail_rerender_timer.isActive():
            self._thumbnail_rerender_timer.stop()
            view.rendered_thumbnails.clear()
        if self._zoom_preview_gesture is not None:
            # A scaled preview still needs a sharp render when it returns.
            self._cancel_zoom_preview()
            view.invalidate_page_images()
        self._cancel_pending_zoom_scroll_restore()
        self._desired_page_indexes.clear()

    def _show_tab_view(self) -> None:
        """Resume the tab at its own scroll position, including page offsets."""
        self._show_tab_bookmarks()
        self._orient_thumbnails(self.dockWidgetArea(self._panes.thumbnails))
        self._thumbnail_stack.setCurrentWidget(self._thumbnail_list)
        if not self._document.has_document():
            self._refresh_document_view(scroll_to_page=True)
            return

        previous = self._sync.scroll_position
        self._sync.scroll_position = True
        try:
            self._document_stack.setCurrentWidget(self._document_scroll_area)
        finally:
            self._sync.scroll_position = previous
        if self._tab_view.edit_mode != self._is_pdf_edit_mode:
            self._apply_text_selection_mode()
        self._sync_document_panels(scroll_to_page=False)
        self._refresh_visible_thumbnails()

    def _remove_tab_view(self, view: TabView) -> None:
        """Release the closed tab's widgets and all their page images."""
        self._document_stack.removeWidget(view.area)
        self._thumbnail_stack.removeWidget(view.thumbnails)
        view.area.deleteLater()
        view.thumbnails.deleteLater()

    def _build_document_view(self) -> None:
        """Set up the home screen and stacks for the tab-owned views."""
        # The home screen sits beside the page area, not inside it: hiding
        # its button there moves the focus to a page and scrolls to it.
        self._empty_state = self._build_empty_state()
        self._document_stack = QStackedWidget()
        self._document_stack.addWidget(self._empty_state)
        self._thumbnail_stack = QStackedWidget()
        self._bind_tab_view(self._new_tab_view())
        # Keeps the home screen text from limiting how narrow the page area
        # can get.
        self._document_stack.setMinimumSize(
            self._document_scroll_area.minimumSizeHint(),
        )
        self._edit_mode_bar = EditModeBar()
        self._edit_mode_bar.read_button.clicked.connect(
            self._set_browse_mouse_mode,
        )
        self._document_stack.currentChanged.connect(
            self._update_mouse_mode_indicator,
        )

    def _build_empty_state(self) -> QWidget:
        """Build the home screen shown while no PDF is open."""
        empty_state = QWidget()
        layout = QVBoxLayout(empty_state)
        layout.setSpacing(12)
        layout.addStretch()
        for text in (
            "Open a PDF to begin.",
            "Or drop one here, or use Open with in File Explorer.",
        ):
            label = QLabel(text)
            label.setAlignment(Qt.AlignmentFlag.AlignCenter)
            label.setWordWrap(True)
            layout.addWidget(label)
        send = QPushButton("Send Feedback...")
        send.setObjectName("homeFeedbackButton")
        send.clicked.connect(
            lambda: feedback.show_feedback_dialog(self, APP_NAME, DISTRIBUTION),
        )
        layout.addWidget(send, 0, Qt.AlignmentFlag.AlignHCenter)
        layout.addStretch()
        return empty_state

    def _build_thumbnail_controls(self, scrollbar_width: int) -> QHBoxLayout:
        """Keep page moves and the gap slider above the scrolling previews."""
        self._move_page_up_button = self._build_page_move_button(
            QStyle.StandardPixmap.SP_ArrowUp,
            "Move page up",
            self._move_current_page_up,
        )
        self._move_page_down_button = self._build_page_move_button(
            QStyle.StandardPixmap.SP_ArrowDown,
            "Move page down",
            self._move_current_page_down,
        )
        self._thumbnail_spacing = QSlider(Qt.Orientation.Horizontal)
        self._thumbnail_spacing.setMaximumWidth(180)
        self._thumbnail_spacing.setRange(0, MAX_THUMBNAIL_SPACING)
        self._thumbnail_spacing.setValue(
            self._thumbnail_list.style().pixelMetric(
                QStyle.PixelMetric.PM_LayoutVerticalSpacing,
                None,
                self._thumbnail_list,
            ),
        )
        self._thumbnail_spacing.setAccessibleName("Thumbnail spacing")
        self._thumbnail_spacing.setToolTip("Spacing between page thumbnails")
        self._thumbnail_spacing.valueChanged.connect(
            self._change_thumbnail_spacing,
        )
        self._thumbnail_spacing.sliderReleased.connect(
            self._persist_pane_visibility_settings,
        )
        gap = QLabel("Gap")
        gap.setBuddy(self._thumbnail_spacing)
        row = QHBoxLayout()
        # Leave a visible gap before the scrollbar, even in a narrow pane.
        row.setContentsMargins(0, 0, scrollbar_width + 8, 0)
        row.setSpacing(4)
        row.addWidget(self._move_page_up_button)
        row.addWidget(self._move_page_down_button)
        row.addSpacing(4)
        row.addWidget(gap)
        # Share extra width with the gap so the track stays clear of the edge.
        row.addWidget(self._thumbnail_spacing, 6)
        row.addStretch(1)
        return row

    def _build_side_panes(self) -> None:
        """Build the page thumbnails and bookmarks panes."""
        scrollbar_width = (
            self._thumbnail_list.verticalScrollBar().sizeHint().width()
        )
        controls = self._build_thumbnail_controls(scrollbar_width)
        self._update_thumbnail_grid_size()
        thumbnail_pane_width = (
            self._thumbnail_item_size().width() + scrollbar_width
        )
        self._thumbnail_pane: QWidget = _PreferredWidthPane(
            thumbnail_pane_width,
        )
        self._thumbnail_pane.setMinimumWidth(thumbnail_pane_width)
        thumbnail_layout = QVBoxLayout()
        thumbnail_layout.setContentsMargins(0, 0, 0, 0)
        thumbnail_layout.setSpacing(4)
        thumbnail_layout.addLayout(controls)
        thumbnail_layout.addWidget(self._thumbnail_stack)
        self._thumbnail_pane.setLayout(thumbnail_layout)

        self._bookmark_pane = BookmarkPane()
        self._bookmark_pane.expand_button.clicked.connect(
            lambda: self._set_bookmarks_expanded(expanded=True),
        )
        self._bookmark_pane.collapse_button.clicked.connect(
            lambda: self._set_bookmarks_expanded(expanded=False),
        )
        self._bookmark_tree = self._bookmark_pane.tree
        self._bookmark_tree.setContextMenuPolicy(
            Qt.ContextMenuPolicy.CustomContextMenu,
        )
        self._bookmark_tree.itemActivated.connect(
            self._handle_bookmark_selected,
        )
        self._bookmark_tree.itemClicked.connect(self._handle_bookmark_selected)
        self._bookmark_tree.customContextMenuRequested.connect(
            self._show_bookmark_context_menu,
        )

    def _build_thumbnail_list(self) -> QListWidget:
        """Build the thumbnail strip for one open tab."""
        thumbnails = ThumbnailList()
        thumbnails.setFrameShape(QFrame.Shape.NoFrame)
        # The default windows11 scrollbar collapses to a hairline inside
        # its reserved gutter, which reads as dead padding next to the
        # thumbnails. Style it slim with an always-visible handle instead.
        thumbnails.setStyleSheet(
            """
            QListWidget QScrollBar:vertical {
                background: transparent;
                width: 10px;
                margin: 0;
            }
            QListWidget QScrollBar::handle:vertical {
                background: rgba(128, 128, 128, 140);
                border-radius: 5px;
                min-height: 24px;
            }
            QListWidget QScrollBar::handle:vertical:hover {
                background: rgba(160, 160, 160, 200);
            }
            QListWidget QScrollBar::add-line:vertical,
            QListWidget QScrollBar::sub-line:vertical {
                height: 0;
            }
            QListWidget QScrollBar::add-page:vertical,
            QListWidget QScrollBar::sub-page:vertical {
                background: transparent;
            }
            """,
        )
        thumbnails.setHorizontalScrollBarPolicy(
            Qt.ScrollBarPolicy.ScrollBarAlwaysOff,
        )
        # Keep the scrollbar gutter reserved: icons scale with viewport
        # width, so a scrollbar that comes and goes would oscillate the
        # icon size (and recurse through the resize event filter).
        thumbnails.setVerticalScrollBarPolicy(
            Qt.ScrollBarPolicy.ScrollBarAlwaysOn,
        )
        thumbnails.setViewMode(QListView.ViewMode.IconMode)
        thumbnails.setFlow(QListView.Flow.TopToBottom)
        thumbnails.setWrapping(False)
        thumbnails.setMovement(QListView.Movement.Static)
        thumbnails.setResizeMode(QListView.ResizeMode.Adjust)
        thumbnails.setVerticalScrollMode(QListView.ScrollMode.ScrollPerPixel)
        thumbnails.setHorizontalScrollMode(QListView.ScrollMode.ScrollPerPixel)
        thumbnails.setIconSize(self._thumbnail_icon_size())
        thumbnails.setContextMenuPolicy(
            Qt.ContextMenuPolicy.CustomContextMenu,
        )
        thumbnails.customContextMenuRequested.connect(
            self._show_thumbnail_context_menu,
        )
        thumbnails.viewport().installEventFilter(self)
        return thumbnails

    def _build_reading_panes(self) -> None:
        """Keep the document at the center and dock the four reading panes."""
        self._page_text = QTextEdit()
        self._page_text.setReadOnly(True)
        self._page_text.setContextMenuPolicy(
            Qt.ContextMenuPolicy.CustomContextMenu,
        )
        self._page_text.customContextMenuRequested.connect(
            self._show_page_text_context_menu,
        )
        set_hint_text(
            self._page_text,
            "Extracted text for the current page appears here.",
        )
        self._apply_text_selection_mode()

        # Declared as QTextEdit because the menu protocol exposes it as
        # a mutable (therefore invariant) member.
        self._notes_text: QTextEdit = NotesTextEdit()
        self._notes_text.setAcceptRichText(False)
        set_hint_text(
            self._notes_text,
            "Plain-text document notes are stored inside this PDF.",
        )
        self._notes_text.textChanged.connect(self._handle_notes_changed)

        document_pane = QWidget()
        layout = QVBoxLayout(document_pane)
        layout.setContentsMargins(0, 0, 0, 0)
        layout.setSpacing(0)
        layout.addWidget(self._edit_mode_bar)
        layout.addWidget(self._document_stack, 1)

        self.setCentralWidget(document_pane)
        self._panes = PaneLayout(self, self._persist_pane_visibility_settings)
        area = Qt.DockWidgetArea
        self._bookmarks_pane_action = self._panes.add(
            "Bookmarks",
            self._bookmark_pane,
            area.LeftDockWidgetArea,
            self._bookmark_pane.expand_button,
            self._bookmark_pane.collapse_button,
        )
        self._thumbnails_pane_action = self._panes.add(
            "Thumbnails",
            self._thumbnail_pane,
            area.RightDockWidgetArea,
        )
        self._text_pane_action = self._panes.add(
            "Extracted Text",
            self._page_text,
            area.BottomDockWidgetArea,
        )
        self._notes_pane_action = self._panes.add(
            "Notes",
            self._notes_text,
            area.BottomDockWidgetArea,
        )
        self._panes.thumbnails.dockLocationChanged.connect(self._move_strip)

    def _move_strip(self, area: Qt.DockWidgetArea) -> None:
        """Reserve enough height to read the previews at the bottom."""
        if area == Qt.DockWidgetArea.NoDockWidgetArea:
            return
        bottom = area == Qt.DockWidgetArea.BottomDockWidgetArea
        self._thumbnail_stack.setMinimumHeight(110 if bottom else 0)
        self._orient_thumbnails(area)

    def _build_page_move_button(
        self,
        icon: QStyle.StandardPixmap,
        tooltip: str,
        handler: object,
    ) -> QToolButton:
        """Build one thumbnail-pane page move button."""
        button = QToolButton()
        button.setIcon(self.style().standardIcon(icon))
        button.setToolTip(tooltip)
        button.setAccessibleName(tooltip)
        button.clicked.connect(handler)
        return button

    def _build_page_controls(self) -> None:
        """Build the page selector and search input controls."""
        self._page_selector = QSpinBox()
        self._page_selector.setMinimum(1)
        self._page_selector.setMaximum(1)
        self._page_selector.valueChanged.connect(self._handle_page_selected)

        self._search_input = QLineEdit()
        self._search_input.setClearButtonEnabled(True)
        set_hint_text(self._search_input, "Find")
        self._search_input.installEventFilter(self)
        self._search_input.textChanged.connect(
            self._handle_search_text_changed,
        )
        self._search_input.returnPressed.connect(self._run_search)

        self._mouse_mode_indicator.setAutoRaise(True)
        self._mouse_mode_indicator.clicked.connect(self._toggle_mouse_mode)
        self._update_mouse_mode_indicator()

    def _update_mouse_mode_indicator(self) -> None:
        """Keep the toolbar and the cue above the active PDF in sync."""
        mode_name = "Edit PDF" if self._is_pdf_edit_mode else "Read"
        other_mode = "Read" if self._is_pdf_edit_mode else "Edit PDF"
        self._mouse_mode_indicator.setText(f"Mode: {mode_name}")
        self._mouse_mode_indicator.setToolTip(
            f"Switch to {other_mode} mode",
        )
        self._edit_mode_bar.setVisible(
            self._is_pdf_edit_mode
            and self._document_stack.currentWidget() is not self._empty_state,
        )

    def createPopupMenu(self) -> None:  # type: ignore[override]  # noqa: N802
        """Offer no menu that hides the tool bar or the document tabs.

        - Qt's default menu lists every tool bar with a check mark, and a
          bar hidden there has no other way back.
        """

    def _build_toolbar(self) -> None:
        """Build the tool bar and its action groups."""
        build_toolbar(self)

    def _handle_notes_changed(self) -> None:
        """Store edited notes in the active in-memory PDF document."""
        if self._sync.notes_text or not self._document.has_document():
            return

        try:
            changed = self._document.update_notes(
                self._notes_text.toPlainText(),
            )
        except PDF_IO_ERRORS as error:
            self._show_error(f"Failed to update PDF notes:\n{error}")
            return

        if changed:
            self._refresh_actions()

    def _build_menu_bar(self) -> None:
        """Build the top-level menu bar."""
        build_menu_bar(self)

    def _choose_pdf(self) -> None:
        chosen_path, _ = QFileDialog.getOpenFileName(
            self,
            "Open PDF",
            str(Path.home()),
            "PDF Files (*.pdf)",
        )
        if not chosen_path:
            return

        self._open_path_in_tab(Path(chosen_path))

    def _open_document(self, path: Path) -> bool:
        if not self._confirm_unsaved_changes():
            return False

        remembered_password = self._recall_document_password(path)
        password = remembered_password
        try:
            while True:
                try:
                    self._document.open_document_with_password(
                        path,
                        password=password,
                        initial_page_index=self._persistence.load_page_index(
                            path,
                        ),
                        initial_zoom=self._persistence.load_zoom(path),
                    )
                    break
                except IncorrectPasswordError:
                    if password is not None:
                        self._forget_document_password(path)
                    password = self._prompt_for_document_password(
                        path=path,
                        invalid_password=True,
                    )
                    if password is None:
                        return False
                except PasswordRequiredError:
                    password = self._prompt_for_document_password(
                        path=path,
                        invalid_password=password is not None,
                    )
                    if password is None:
                        return False
        except PDF_IO_ERRORS as error:
            self._show_error(f"Failed to open PDF:\n{error}")
            return False

        if password:
            self._remember_document_password(
                path=path,
                password=password,
            )

        self._load_cached_ocr_results(path)
        self._clear_search_results()
        self._populate_bookmarks()
        self._populate_thumbnails()
        self._refresh_document_view(scroll_to_page=True)
        logger.info(
            "Opened PDF with %d pages.",
            self._document.state.page_count,
        )
        return True

    def _load_cached_ocr_results(self, path: Path) -> None:
        """Seed the active document with any cached OCR output for `path`."""
        self._document.replace_ocr_results(self._ocr_cache.load_results(path))

    def _persist_document_ocr_cache(self) -> None:
        """Persist all OCR results for the active document when possible."""
        source_path = self._document.source_path
        if source_path is None:
            return

        self._ocr_cache.save_results(source_path, self._document.ocr_results())

    def _move_document_ocr_cache(self, *, source_path: Path) -> None:
        """Keep OCR results under the document's new path, not its old one."""
        self._ocr_cache.discard_results(source_path)
        if self._document.ocr_results():
            self._persist_document_ocr_cache()

    def _prompt_for_document_password(
        self,
        *,
        path: Path,
        invalid_password: bool,
    ) -> str | None:
        """Prompt for a PDF password, returning None when cancelled."""
        prompt = f"Enter the password for {path.name}:"
        if invalid_password:
            prompt = (
                f"Incorrect password.\n\nEnter the password for {path.name}:"
            )

        password, accepted = QInputDialog.getText(
            self,
            "Password Required",
            prompt,
            QLineEdit.EchoMode.Password,
        )
        if not accepted:
            return None

        return password

    def _show_previous_page(self) -> None:
        self._document.previous_page()
        self._sync_current_page_ui(scroll_to_page=True)

    def _show_next_page(self) -> None:
        self._document.next_page()
        self._sync_current_page_ui(scroll_to_page=True)

    def _set_single_page_view_enabled(self, *, enabled: bool) -> None:
        if self._single_page_view_enabled == enabled:
            return

        self._single_page_view_enabled = enabled
        if self._document.has_document():
            self._refresh_document_view(scroll_to_page=True)
        self._refresh_actions()

    def _rotate_current_page(self) -> None:
        try:
            self._document.rotate_clockwise()
        except PDF_IO_ERRORS as error:
            self._show_error(f"Failed to rotate page:\n{error}")
            return

        self._populate_thumbnails()
        self._refresh_document_view(scroll_to_page=True)

    def _move_current_page_up(self) -> None:
        self._move_current_page_by(-1)

    def _move_current_page_down(self) -> None:
        self._move_current_page_by(1)

    def _move_current_page_by(self, offset: int) -> None:
        page_index = self._document.state.current_page_index
        destination_index = page_index + offset
        if not 0 <= destination_index < self._document.state.page_count:
            return

        try:
            self._document.move_page(page_index, destination_index)
        except PDF_IO_ERRORS as error:
            self._show_error(f"Failed to move page:\n{error}")
            return

        self._clear_search_results()
        self._populate_bookmarks()
        self._populate_thumbnails()
        self._refresh_document_view(scroll_to_page=True)

    def _insert_blank_page_before(self) -> None:
        """Insert a blank page ahead of the current page."""
        self._insert_blank_page_at(self._document.state.current_page_index)

    def _insert_blank_page_after(self) -> None:
        """Insert a blank page behind the current page."""
        self._insert_blank_page_at(self._document.state.current_page_index + 1)

    def _insert_blank_page_at(self, at_index: int) -> None:
        if not self._document.has_document():
            return

        try:
            self._document.insert_blank_page(at_index=at_index)
        except PDF_IO_ERRORS as error:
            self._show_error(f"Failed to insert page:\n{error}")
            return

        self._clear_search_results()
        self._populate_bookmarks()
        self._populate_thumbnails()
        self._refresh_document_view(scroll_to_page=True)
        self._refresh_actions()
        self.statusBar().showMessage("Inserted a blank page.", 5000)

    def _release_background_render_handles(self) -> None:
        """Close cached render handles so on-disk file swaps can proceed.

        Waits for in-flight background renders first; skips the close when
        the pool does not drain in time so no handle is closed mid-render.
        """
        wait_for_done = getattr(self._thread_pool, "waitForDone", None)
        if wait_for_done is None or wait_for_done(
            _RENDER_HANDLE_RELEASE_TIMEOUT_MS,
        ):
            RENDER_HANDLE_CACHE.close_all()

    def _save(self) -> None:
        if not self._document.has_document():
            return

        source_path = self._document.source_path
        if source_path is None:
            return

        self._release_background_render_handles()
        try:
            self._document.save()
        except PDF_IO_ERRORS as error:
            self._show_error(f"Failed to save PDF:\n{error}")
            return

        self._refresh_actions()
        self._update_status_bar()
        self._persist_document_ocr_cache()
        self.statusBar().showMessage(f"Saved {source_path}", 5000)
        logger.info("Saved PDF.")
        self._warn_about_objects_left_out()

    def _warn_about_objects_left_out(self) -> None:
        """Say when a save had to leave damaged parts of the PDF out."""
        count = self._document.objects_left_out_by_save
        if not count:
            return
        logger.warning("Saved without %d unreadable objects.", count)
        part_word = "part" if count == 1 else "parts"
        QMessageBox.warning(
            self,
            APP_NAME,
            f"The PDF was saved, but {count} damaged {part_word} of it "
            "could not be read and are not in the saved file.\n\n"
            "Pages that showed correctly here are not affected. Keep a "
            "copy of the original if you may need what was damaged.",
        )

    def _save_as_continuous_page(self) -> None:
        """Save a copy with the pages joined into one tall page, and open it."""
        if not self._document.has_document():
            return

        trim_blank_space = ask_continuous_page_options(self)
        if trim_blank_space is None:
            return

        source_path = self._document.source_path
        base_path = source_path or (Path.home() / "document.pdf")
        default_path = base_path.with_name(
            f"{base_path.stem} - continuous{base_path.suffix}",
        )
        chosen_path, _ = QFileDialog.getSaveFileName(
            self,
            "Save as One Continuous Page",
            str(default_path),
            "PDF Files (*.pdf)",
        )
        if not chosen_path:
            return

        target_path = Path(chosen_path)
        try:
            result = self._document.save_continuous_page_copy(
                target_path,
                trim_blank_space=trim_blank_space,
            )
        except PDF_IO_ERRORS as error:
            self._show_error(f"Failed to save the continuous page:\n{error}")
            return

        logger.info("Saved a continuous-page copy.")
        if result.pages > 1:
            QMessageBox.information(
                self,
                APP_NAME,
                "This document is too long for one page: many PDF readers "
                f"stop at 200 inches. The copy has {result.pages} tall pages.",
            )
        self.open_document_in_tab(target_path)
        message = f"Saved one continuous page as {target_path}"
        if result.blank_left_out:
            page_word = "page" if result.blank_left_out == 1 else "pages"
            message += f"; left out {result.blank_left_out} blank {page_word}"
        self.statusBar().showMessage(message, 8000)

    def _export_notes(self) -> None:
        """Export the active tab's notes without saving or switching PDFs."""
        document = self._document
        source = document.source_path
        if source is None or not document.notes_text():
            return

        suggested = source.with_name(f"{source.stem}_notes.txt")
        chosen_path, _ = QFileDialog.getSaveFileName(
            self,
            "Export Notes",
            str(suggested),
            "Text Files (*.txt)",
        )
        if not chosen_path:
            return

        try:
            target = document.export_notes(Path(chosen_path))
        except PDF_IO_ERRORS as error:
            self._show_error(f"Failed to export notes:\n{error}")
            return
        self.statusBar().showMessage(f"Exported notes to {target}", 5000)

    def _save_as(self) -> None:
        if not self._document.has_document():
            return

        source_path = self._document.source_path
        default_path = source_path or (Path.home() / "document.pdf")

        chosen_path, _ = QFileDialog.getSaveFileName(
            self,
            "Save As",
            str(default_path),
            "PDF Files (*.pdf)",
        )
        if not chosen_path:
            return

        target_path = Path(chosen_path)
        if source_path is not None and self._normalize_document_path(
            target_path,
        ) == self._normalize_document_path(source_path):
            self._save()
            return

        try:
            self._document.save_as(target_path)
        except PDF_IO_ERRORS as error:
            self._show_error(f"Failed to save PDF as:\n{error}")
            return

        self._refresh_actions()
        self._update_status_bar()
        self._persist_document_ocr_cache()
        self.statusBar().showMessage(f"Saved as {chosen_path}", 5000)
        logger.info("Saved PDF as a new file.")
        self._warn_about_objects_left_out()

    def _edit_document_properties(self) -> None:
        """Prompt for and update the active PDF's editable metadata."""
        if not self._document.has_document():
            return

        current_metadata = self._document.metadata()
        updated_properties = self._prompt_for_document_properties(
            current_info_dict=current_metadata.info_dict,
            current_custom_info_dict=current_metadata.custom_info_dict,
            current_xmp_xml=current_metadata.xmp_xml,
        )
        if updated_properties is None:
            return

        updated_info_dict, updated_custom_info, updated_xmp_xml = (
            updated_properties
        )
        try:
            self._document.update_metadata(
                info_dict=updated_info_dict,
                custom_info_dict=updated_custom_info,
                xmp_xml=updated_xmp_xml,
            )
        except PDF_IO_ERRORS as error:
            self._show_error(f"Failed to update PDF properties:\n{error}")
            return

        self._refresh_actions()
        self._update_status_bar()
        self.statusBar().showMessage("Updated PDF properties", 5000)

    def _prompt_for_document_properties(
        self,
        *,
        current_info_dict: dict[str, str],
        current_custom_info_dict: dict[str, str],
        current_xmp_xml: str,
    ) -> DocumentPropertyValues | None:
        """Prompt for editable standard, custom, and XMP metadata."""
        return prompt_document_properties(
            current_info_dict=current_info_dict,
            current_custom_info_dict=current_custom_info_dict,
            current_xmp_xml=current_xmp_xml,
            parent=self,
        )

    def _confirm_unsaved_changes(self) -> bool:
        if not self._document.is_dirty():
            return True

        path = self._document.source_path
        question = "Save changes to the current PDF before continuing?"
        if path is not None:
            question = f"Save changes to “{path.name}”?"
            if self._has_duplicate_filename(path):
                question += f"\n\n{path}"
            # QMessageBox detects rich text even in literal filenames.
            if QtGui.Qt.mightBeRichText(question):
                question = QtGui.Qt.convertFromPlainText(question)

        response = QMessageBox.question(
            self,
            "Unsaved Changes",
            question,
            (
                QMessageBox.StandardButton.Save
                | QMessageBox.StandardButton.Discard
                | QMessageBox.StandardButton.Cancel
            ),
            QMessageBox.StandardButton.Save,
        )
        if response == QMessageBox.StandardButton.Cancel:
            return False

        if response == QMessageBox.StandardButton.Save:
            if self._document.can_save():
                self._save()
            else:
                self._save_as()
            return not self._document.is_dirty()

        return True

    def _handle_page_selected(self, page_number: int) -> None:
        if self._sync.page_selector or not self._document.has_document():
            return

        self._document.go_to_page(page_number - 1)
        self._sync_current_page_ui(scroll_to_page=True)

    def _focus_search_input(self) -> None:
        if not self._document.has_document():
            return

        self._set_search_bar_visible(visible=True)
        self._search_debounce_timer.stop()
        self._update_search_bar_state()
        self._search_input.setFocus()
        self._search_input.selectAll()

    def _set_search_bar_visible(self, *, visible: bool) -> None:
        """Show or hide the search bar through its tool bar action."""
        self._search_bar_action.setVisible(visible)
        self._search_bar.setVisible(visible)

    def _hide_search_bar(self) -> None:
        self._search_debounce_timer.stop()
        if self._search_input.text() or self._search.matches:
            self._search_input.clear()
            self._clear_search_results()
            if self._document.has_document():
                self._refresh_document_view(scroll_to_page=False)

        self._set_search_bar_visible(visible=False)
        self._update_search_bar_state()
        self._refresh_actions()

    def _handle_search_text_changed(self, text: str) -> None:
        if self._search_bar.isHidden() or not self._document.has_document():
            return

        if not text.strip():
            self._search_debounce_timer.stop()
            self._run_search()
            return

        self._search_debounce_timer.start()

    def _update_search_bar_state(self) -> None:
        query = self._search_input.text().strip()
        if self._search_bar.isHidden() or not query:
            self._search_status_label.clear()
            return

        if query != self._search.last_query:
            self._search_status_label.clear()
            return

        if self._search.matches and self._search.match_index >= 0:
            self._search_status_label.setText(
                f"{self._search.match_index + 1}/{len(self._search.matches)}",
            )
            return

        self._search_status_label.setText("No results")

    def _go_back_history(self) -> None:
        self._record_history_scroll_position()
        self._restore_history_scroll_state(self._document.go_back_history())

    def _go_forward_history(self) -> None:
        self._record_history_scroll_position()
        self._restore_history_scroll_state(self._document.go_forward_history())

    def _refresh_actions(self) -> None:
        has_document = self._document.has_document()
        ocr_enabled = (
            has_document
            and not self._document.is_dirty()
            and not self._ocr.active
        )
        self._save_action.setEnabled(self._document.can_save())
        self._save_as_action.setEnabled(has_document)
        self._save_continuous_page_action.setEnabled(has_document)
        self._export_notes_action.setEnabled(
            has_document and bool(self._document.notes_text()),
        )
        self._run_ocr_page_action.setEnabled(ocr_enabled)
        self._run_ocr_document_action.setEnabled(ocr_enabled)
        self._rename_file_action.setEnabled(has_document)
        self._print_action.setEnabled(has_document)
        self._properties_action.setEnabled(has_document)
        self._close_tab_action.setEnabled(
            has_document or len(self._tab_sessions) > 1,
        )
        self._history_back_shortcut_action.setEnabled(
            self._document.can_go_back_history(),
        )
        self._history_forward_shortcut_action.setEnabled(
            self._document.can_go_forward_history(),
        )
        self._previous_page_shortcut_action.setEnabled(has_document)
        self._next_page_shortcut_action.setEnabled(has_document)
        self._zoom_in_shortcut_action.setEnabled(has_document)
        self._zoom_out_shortcut_action.setEnabled(has_document)
        self._actual_size_action.setEnabled(has_document)
        self._fit_width_action.setEnabled(has_document)
        self._fit_page_action.setEnabled(has_document)
        self._single_page_view_action.setEnabled(has_document)
        self._rotate_right_action.setEnabled(has_document)
        self._page_selector.setEnabled(has_document)
        self._thumbnail_spacing.setEnabled(self._document.state.page_count > 1)
        page_index = self._document.state.current_page_index
        self._move_page_up_button.setEnabled(has_document and page_index > 0)
        self._move_page_down_button.setEnabled(
            has_document and page_index < self._document.state.page_count - 1,
        )
        has_search_matches = bool(self._search.matches)
        self._find_action.setEnabled(has_document)
        self._previous_match_action.setEnabled(has_search_matches)
        self._next_match_action.setEnabled(has_search_matches)
        self._edit_pdf_action.setEnabled(has_document)
        self._remove_selected_text_action.setEnabled(has_document)
        if not has_document:
            self._set_search_bar_visible(visible=False)
        self._update_search_bar_state()
        self._sync_active_tab_caption()

    def _update_status_bar(self) -> None:
        state = self._document.state
        search_status = ""
        if self._search.matches and self._search.match_index >= 0:
            search_status = (
                f" | Match {self._search.match_index + 1} / "
                f"{len(self._search.matches)}"
            )

        ocr_status = ""
        if self._ocr.active:
            ocr_status = (
                f" | OCR {self._ocr.completed_pages} / {self._ocr.total_pages}"
            )

        self.statusBar().showMessage(
            f"{state.page_label()} | Zoom {state.zoom:.2f}x"
            f"{search_status}{ocr_status}{self._edit_status_hint()}",
        )

    def _show_error(self, message: str) -> None:
        logger.error("%s", message)
        QMessageBox.critical(self, APP_NAME, message)

    def _show_about_dialog(self) -> None:
        show_about_plain_open_pdf_dialog(self)

    def _close_reader(self, document: PdfDocument) -> None:
        """Save the page and zoom only after the user accepts closing."""
        if document.source_path is not None and document.state.has_pages():
            self._persistence.save_page_index(
                document.source_path,
                document.state.current_page_index,
            )
            self._persistence.save_zoom(
                document.source_path,
                document.state.zoom,
            )
        document.close_document()

    def closeEvent(self, event: QCloseEvent) -> None:  # noqa: N802
        """Prompt before closing a window with unsaved PDF edits."""
        if not self._confirm_close_all_tabs():
            event.ignore()
            return

        # A splitter resize alone does not emit a dock location change.
        try:
            self._persist_pane_visibility_settings()
        except OSError:
            logger.warning("Could not save the pane layout.")
        self._retire_async_generations()
        for session in self._tab_sessions:
            self._close_reader(session.document)
        super().closeEvent(event)

    def _confirm_close_all_tabs(self) -> bool:
        """Prompt through each tab before closing the entire window."""
        original_index = self._active_tab_index
        for index in range(len(self._tab_sessions)):
            if not self._tab_sessions[index].document.is_dirty():
                continue
            self._activate_document_tab(index)
            if not self._confirm_unsaved_changes():
                if 0 <= original_index < len(self._tab_sessions):
                    self._activate_document_tab(original_index)
                return False

        if 0 <= original_index < len(self._tab_sessions):
            self._activate_document_tab(original_index)

        return True

    def _refresh_pages_for_resized_viewport(
        self,
        watched: QObject,
        event: QEvent,
    ) -> None:
        """Render what a resized document viewport newly shows.

        - A larger view shows pages, and parts of large pages, that no
          scroll signal announces.
        - Skipped during a zoom gesture, which renders once it settles,
          while the window is still being built, and while pages are
          being laid out.
        """
        document_scroll_area = getattr(self, "_document_scroll_area", None)
        if (
            document_scroll_area is None
            or watched is not document_scroll_area.viewport()
            or event.type() != QEvent.Type.Resize
            or getattr(self, "_zoom_preview_gesture", None) is not None
            or not getattr(self, "_page_labels", None)
            or not self._document.has_document()
            or not self._geometry_cache_is_ready()
        ):
            return

        self._refresh_visible_pages()

    def _refresh_thumbnail_viewport(
        self,
        watched: QObject,
        event: QEvent,
    ) -> None:
        """Refresh previews exposed by showing or resizing the pane."""
        thumbnails = getattr(self, "_thumbnail_list", None)
        if (
            thumbnails is None
            or watched is not thumbnails.viewport()
            or event.type() not in {QEvent.Type.Resize, QEvent.Type.Show}
        ):
            return
        previous = None
        if isinstance(event, QtGui.QResizeEvent):
            previous = event.oldSize()
        self._update_thumbnail_grid_size(previous)
        self._refresh_visible_thumbnails()

    def eventFilter(  # noqa: N802
        self,
        watched: QObject,
        event: QEvent,
    ) -> bool:
        """Handle Ctrl+wheel zoom gestures for the document viewport.

        - Consumes wheel events only when the document viewport receives a
          Ctrl-modified wheel gesture.
        - Delegates all other events to the Qt base implementation.

        Returns:
            True when the zoom gesture is consumed by the viewport filter.

        """
        search_input = getattr(self, "_search_input", None)
        if (
            search_input is not None
            and watched is search_input
            and event.type() == QEvent.Type.KeyPress
        ):
            key_event = event if isinstance(event, QKeyEvent) else None
            if key_event is not None and key_event.key() == Qt.Key.Key_Escape:
                self._hide_search_bar()
                event.accept()
                return True

        document_scroll_area = getattr(self, "_document_scroll_area", None)
        if (
            document_scroll_area is not None
            and watched is document_scroll_area.viewport()
            and event.type() == QEvent.Type.KeyPress
            and self._single_page_view_enabled
        ):
            key_event = event if isinstance(event, QKeyEvent) else None
            if (
                key_event is not None
                and key_event.modifiers() == Qt.KeyboardModifier.NoModifier
                and key_event.key() in {Qt.Key.Key_Up, Qt.Key.Key_Down}
            ):
                if key_event.key() == Qt.Key.Key_Up:
                    self._show_previous_page()
                else:
                    self._show_next_page()
                key_event.accept()
                return True

        if (
            document_scroll_area is not None
            and watched is document_scroll_area.viewport()
            and event.type() == QEvent.Type.Wheel
        ):
            wheel_event = event if isinstance(event, QWheelEvent) else None
            if (
                wheel_event is not None
                and wheel_event.modifiers()
                & Qt.KeyboardModifier.ControlModifier
            ):
                target_zoom = self._ctrl_wheel_zoom_target(
                    angle_delta_y=wheel_event.angleDelta().y(),
                    pixel_delta_y=wheel_event.pixelDelta().y(),
                )
                if target_zoom is None:
                    return False

                self._apply_zoom_preview(
                    target_zoom,
                    anchor_position=wheel_event.position(),
                )
                wheel_event.accept()
                return True

        self._refresh_pages_for_resized_viewport(watched, event)
        self._refresh_thumbnail_viewport(watched, event)
        return super().eventFilter(watched, event)
