"""Coordinate page selection modes, overlays, and context menus."""

from __future__ import annotations

import logging
from functools import partial
from typing import TYPE_CHECKING, Protocol

from PySide6.QtCore import QPoint, QPointF, Qt

from plain_open_pdf.adapters.document.errors import PDF_IO_ERRORS
from plain_open_pdf.gui.views.rendering.page_surface import PageSurfaceLabel

if TYPE_CHECKING:
    from PySide6.QtWidgets import (
        QLabel,
        QMenu,
        QStatusBar,
        QTextEdit,
        QWidget,
    )

    from plain_open_pdf.application.document.session import PdfDocument
    from plain_open_pdf.domains.document.models import (
        PdfPageLink,
    )
    from plain_open_pdf.gui.models.document_session import TabView


logger = logging.getLogger(__name__)

#: The most characters of caught text the status bar quotes.
_EDIT_SUMMARY_LIMIT = 60


class _PageSelectionHost(Protocol):
    """Describe the window operations required by this workflow."""

    _document: PdfDocument
    _tab_view: TabView

    _page_text: QTextEdit

    _page_labels: list[QLabel]

    _visible_page_indexes: list[int]

    _is_text_selection_mode: bool

    _is_pdf_edit_mode: bool

    _edit_selection_summary: str

    _rendered_page_indexes: set[int]

    _region_page_indexes: set[int]

    _words_loaded_pages: set[int]

    _active_page_surface_context_menu: QMenu | None

    def _handle_page_link_activated(self, link: PdfPageLink) -> None: ...

    def _persist_pane_visibility_settings(self) -> None: ...

    def statusBar(self) -> QStatusBar: ...  # noqa: N802

    def _label_index_for_page(
        self,
        page_index: int | None,
    ) -> int | None: ...

    def _add_bookmark_from_selected_text(
        self,
        title: str | None = None,
        *,
        page_index: int | None = None,
    ) -> None: ...

    def _apply_context_menu_theme(
        self,
        menu: QMenu,
        *,
        source_widget: QWidget,
    ) -> None: ...

    def _apply_text_selection_mode(self) -> None: ...

    def _refresh_document_view(self, *, scroll_to_page: bool) -> None: ...

    def _bookmark_title_from_text(
        self,
        selected_text: str,
    ) -> str | None: ...

    def _ensure_page_words_loaded(
        self,
        page_index: int,
    ) -> None: ...

    def _remove_selected_text(
        self,
        *,
        page_index: int | None = None,
        page_label: PageSurfaceLabel | None = None,
    ) -> None: ...

    def _replace_selected_text(
        self,
        *,
        page_index: int | None = None,
        page_label: PageSurfaceLabel | None = None,
    ) -> None: ...

    def _set_browse_mouse_mode(self) -> None: ...

    def _enter_pdf_edit_mode(self) -> None: ...

    def _show_page_surface_context_menu(
        self,
        *,
        page_index: int,
        page_label: PageSurfaceLabel,
        position: QPoint,
    ) -> None: ...

    def _update_mouse_mode_indicator(self) -> None: ...

    def _update_status_bar(self) -> None: ...

    def _handle_edit_region_selected(
        self,
        *,
        page_index: int,
        page_label: PageSurfaceLabel,
        position: QPointF,
    ) -> None: ...


class PageSelectionMixin:
    """Coordinate page selection and interaction."""

    if TYPE_CHECKING:
        _active_page_surface_context_menu: QMenu | None

    def _set_browse_mouse_mode(self: _PageSelectionHost) -> None:
        self._is_pdf_edit_mode = False
        self._is_text_selection_mode = True
        self._edit_selection_summary = ""
        self._apply_text_selection_mode()
        self._persist_pane_visibility_settings()
        self._update_status_bar()

    def _set_text_selection_mouse_mode(self: _PageSelectionHost) -> None:
        self._is_pdf_edit_mode = False
        self._is_text_selection_mode = True
        self._apply_text_selection_mode()
        self._persist_pane_visibility_settings()

    def _enter_pdf_edit_mode(self: _PageSelectionHost) -> None:
        """Enter the text-selection mode used for content edits."""
        if not self._document.has_document():
            return

        self._is_pdf_edit_mode = True
        self._is_text_selection_mode = False
        self._edit_selection_summary = ""
        self._apply_text_selection_mode()
        self._update_status_bar()

    def _edit_status_hint(self: _PageSelectionHost) -> str:
        """Return the status bar's Edit PDF part, empty in Read mode.

        - The status bar is rewritten on every page and zoom change, so
          the hint is part of that line and stays while the mode is on.
        """
        if not self._is_pdf_edit_mode:
            return ""
        if self._edit_selection_summary:
            return f" | Edit PDF: {self._edit_selection_summary}"
        return " | Edit PDF: drag a rectangle over text or content"

    def _handle_edit_region_selected(
        self: _PageSelectionHost,
        *,
        page_index: int,
        page_label: PageSurfaceLabel,
        position: QPointF,
    ) -> None:
        """Say what a finished Edit PDF drag caught and open its menu.

        - The menu with Replace Text and Remove Content opens where the
          pointer was let go, so the next step needs no right-click.
        """
        text_layer = page_label.text_layer()
        text_layer.set_edit_highlight(None)
        rectangles = page_label.selected_redaction_rectangles()
        if not rectangles:
            self._edit_selection_summary = ""
            self._update_status_bar()
            return

        try:
            span = self._document.span_for_rectangles(
                page_index=page_index,
                rectangles=rectangles,
            )
        except PDF_IO_ERRORS:
            logger.exception(
                "Failed to read the text under an edit rectangle on page %d",
                page_index + 1,
            )
            span = None

        if span is None or not span.text.strip():
            self._edit_selection_summary = (
                "no editable text in the rectangle; choose Remove Content "
                "(right-click to reopen the menu)"
            )
        else:
            text_layer.set_edit_highlight(span.bounds)
            caught = " ".join(span.text.split())
            if len(caught) > _EDIT_SUMMARY_LIMIT:
                caught = caught[: _EDIT_SUMMARY_LIMIT - 1] + "…"
            self._edit_selection_summary = (
                f'selected "{caught}"; choose Replace Text or Remove '
                "Content (right-click to reopen the menu)"
            )
        self._update_status_bar()
        self._show_page_surface_context_menu(
            page_index=page_index,
            page_label=page_label,
            position=position.toPoint(),
        )

    def _toggle_mouse_mode(self: _PageSelectionHost) -> None:
        """Switch between reading and editing the PDF."""
        if self._is_pdf_edit_mode:
            self._set_browse_mouse_mode()
        else:
            self._enter_pdf_edit_mode()

    def _clear_tab_selections(self: _PageSelectionHost) -> None:
        """Drop text and edit selections before the page widgets are hidden."""
        self._tab_view.selection.finish()
        self._edit_selection_summary = ""
        for label in self._page_labels:
            if isinstance(label, PageSurfaceLabel):
                label.text_layer().clear_selection()

    def _refresh_zoomed_view(
        self: _PageSelectionHost,
        *,
        scroll_to_page: bool,
    ) -> None:
        """Carry word selections across a zoom that rebuilds the labels.

        - Only a change of scale guarantees the same text and word order.
          Document edits and tab changes keep their normal selection reset.
        """
        selections: dict[int, tuple[int, int]] = {}
        for index, label in enumerate(self._page_labels):
            if isinstance(label, PageSurfaceLabel):
                bounds = label.text_layer().selected_word_range()
                if bounds is not None:
                    selections[self._visible_page_indexes[index]] = bounds

        self._refresh_document_view(scroll_to_page=scroll_to_page)

        for page_index, bounds in selections.items():
            label_index = self._label_index_for_page(page_index)
            if label_index is None or label_index >= len(self._page_labels):
                continue
            label = self._page_labels[label_index]
            if isinstance(label, PageSurfaceLabel):
                self._ensure_page_words_loaded(page_index)
                label.text_layer().select_word_range(*bounds)

    def _apply_text_selection_mode(self: _PageSelectionHost) -> None:
        self._tab_view.selection.finish()
        if self._is_text_selection_mode:
            interaction_flags = (
                Qt.TextInteractionFlag.TextSelectableByMouse
                | Qt.TextInteractionFlag.TextSelectableByKeyboard
            )
        else:
            interaction_flags = Qt.TextInteractionFlag.NoTextInteraction
            text_cursor = self._page_text.textCursor()
            text_cursor.clearSelection()
            self._page_text.setTextCursor(text_cursor)

        self._page_text.setTextInteractionFlags(interaction_flags)
        for label_index, page_label in enumerate(self._page_labels):
            if not isinstance(page_label, PageSurfaceLabel):
                continue
            page_index = self._visible_page_indexes[label_index]
            page_label.set_text_selection_enabled(enabled=False)
            page_label.set_edit_selection_enabled(enabled=False)
            if self._is_pdf_edit_mode:
                page_label.set_edit_selection_enabled(enabled=True)
                continue

            page_label.set_text_selection_enabled(
                enabled=self._is_text_selection_mode,
            )
            if self._is_text_selection_mode and (
                page_index in self._rendered_page_indexes
                or page_index in self._region_page_indexes
            ):
                self._ensure_page_words_loaded(page_index)

        self._update_mouse_mode_indicator()

    def _show_page_text_context_menu(
        self: _PageSelectionHost,
        position: QPoint,
    ) -> None:
        menu = self._page_text.createStandardContextMenu()
        self._apply_context_menu_theme(menu, source_widget=self._page_text)
        bookmark_title = self._bookmark_title_from_text(
            self._page_text.textCursor().selectedText(),
        )
        bookmark_action = None
        if bookmark_title is not None:
            menu.addSeparator()
            bookmark_action = menu.addAction("Add Bookmark From Selection")

        selected_action = menu.exec(
            self._page_text.viewport().mapToGlobal(position),
        )
        if selected_action is bookmark_action and bookmark_title is not None:
            self._add_bookmark_from_selected_text(bookmark_title)

    def _configure_page_surface(
        self: _PageSelectionHost,
        page_label: PageSurfaceLabel,
        page_index: int,
    ) -> None:
        # Word boxes are loaded lazily (see _ensure_page_words_loaded) when
        # the page enters the render window, so opening/zooming a large PDF
        # does not extract text for every page up front.
        # A discrete zoom rebuilds the labels, so a new label takes
        # the current mode: without this, a zoom in Edit PDF mode left pages
        # that ignored the drag while the tool bar still showed the mode.
        # A rebuilt label has no rectangle, so nothing is selected.
        self._edit_selection_summary = ""
        if self._is_pdf_edit_mode:
            page_label.set_edit_selection_enabled(enabled=True)
        else:
            page_label.set_text_selection_enabled(
                enabled=self._is_text_selection_mode,
            )
        page_label.text_layer().document_selection = self._tab_view.selection
        page_label.link_activated.connect(self._handle_page_link_activated)
        page_label.text_layer().edit_region_selected.connect(
            lambda position, current_page_index=page_index, current_label=page_label: (  # noqa: E501
                self._handle_edit_region_selected(
                    page_index=current_page_index,
                    page_label=current_label,
                    position=position,
                )
            ),
        )
        page_label.text_layer().customContextMenuRequested.connect(
            lambda position, current_page_index=page_index, current_label=page_label: (  # noqa: E501
                self._show_page_surface_context_menu(
                    page_index=current_page_index,
                    page_label=current_label,
                    position=position,
                )
            ),
        )

    def _ensure_page_words_loaded(
        self: _PageSelectionHost,
        page_index: int,
    ) -> None:
        """Load text-overlay word boxes for one page on first need.

        - Rebuilt labels load words on demand. Wheel zoom reuses each
          label and the overlay maps the same PDF points at its new zoom.
        """
        if not self._is_text_selection_mode:
            return
        if page_index in self._words_loaded_pages:
            return
        label_index = self._label_index_for_page(page_index)
        if label_index is None:
            return

        page_label = self._page_labels[label_index]
        if not isinstance(page_label, PageSurfaceLabel):
            return

        try:
            page_text_words = self._document.page_words(page_index)
        except PDF_IO_ERRORS:
            logger.exception(
                "Failed to load text overlay for page %d",
                page_index + 1,
            )
            # Mark handled so a deterministic extraction failure does not
            # re-raise on every re-render/scroll. The set is cleared when
            # labels rebuild (zoom/rotate/open), which retries then.
            self._words_loaded_pages.add(page_index)
            return

        page_label.set_page_text_words(
            page_text_words,
            zoom=self._document.state.zoom,
        )
        self._words_loaded_pages.add(page_index)

    def _show_page_surface_context_menu(
        self: _PageSelectionHost,
        *,
        page_index: int,
        page_label: PageSurfaceLabel,
        position: QPoint,
    ) -> None:
        text_layer = page_label.text_layer()
        multiple = self._tab_view.selection.spans_pages()
        selected_text = "" if multiple else page_label.selected_text()
        menu = text_layer.createStandardContextMenu()
        if self._is_pdf_edit_mode:
            # Copy and Select All act on words, which this mode does not
            # select, so the menu holds only the edit actions.
            menu.clear()
        self._apply_context_menu_theme(menu, source_widget=text_layer)

        bookmark_title = self._bookmark_title_from_text(selected_text)
        if bookmark_title is not None:
            menu.addSeparator()
            bookmark_action = menu.addAction("Add Bookmark From Selection")
            bookmark_action.triggered.connect(
                partial(
                    self._add_bookmark_from_selected_text,
                    bookmark_title,
                    page_index=page_index,
                ),
            )

        if not multiple and page_label.selected_redaction_rectangles():
            if bookmark_title is None:
                menu.addSeparator()
            replace_text_action = menu.addAction("Replace Text...")
            replace_text_action.triggered.connect(
                partial(
                    self._replace_selected_text,
                    page_index=page_index,
                    page_label=page_label,
                ),
            )
            remove_text_action = menu.addAction("Remove Content")
            remove_text_action.triggered.connect(
                partial(
                    self._remove_selected_text,
                    page_index=page_index,
                    page_label=page_label,
                ),
            )

        menu.aboutToHide.connect(menu.deleteLater)
        self._active_page_surface_context_menu = menu
        menu.aboutToHide.connect(
            lambda: setattr(
                self,
                "_active_page_surface_context_menu",
                None,
            ),
        )
        menu.popup(text_layer.viewport().mapToGlobal(position))
