"""Dialog that asks how to save a PDF as one continuous page."""

from __future__ import annotations

from PySide6.QtWidgets import (
    QCheckBox,
    QDialog,
    QDialogButtonBox,
    QLabel,
    QVBoxLayout,
    QWidget,
)

_EXPLANATION = (
    "Saves a copy of this PDF with its pages joined into one tall page, "
    "for reading on screen without page breaks. The original file is not "
    "changed.\n\n"
    "Text stays selectable. A document longer than 200 inches becomes "
    "several tall pages, because many PDF readers stop at that length."
)
_TRIM_LABEL = "Trim blank space above and below each page"
_TRIM_TIP = (
    "Leaves out each page's top and bottom margins and any blank pages. "
    "A header or footer printed on every page stays."
)


class ContinuousPageDialog(QDialog):
    """Explain the continuous-page copy and offer the trim option."""

    def __init__(self, parent: QWidget | None = None) -> None:
        """Build the dialog with the trim option ticked."""
        super().__init__(parent)
        self.setWindowTitle("Save as One Continuous Page")

        explanation = QLabel(_EXPLANATION, self)
        explanation.setWordWrap(True)

        self.trim_checkbox = QCheckBox(_TRIM_LABEL, self)
        self.trim_checkbox.setChecked(True)
        self.trim_checkbox.setToolTip(_TRIM_TIP)

        buttons = QDialogButtonBox(
            QDialogButtonBox.StandardButton.Save
            | QDialogButtonBox.StandardButton.Cancel,
            parent=self,
        )
        buttons.accepted.connect(self.accept)
        buttons.rejected.connect(self.reject)

        layout = QVBoxLayout(self)
        layout.addWidget(explanation)
        layout.addWidget(self.trim_checkbox)
        layout.addWidget(buttons)
        self.setMinimumWidth(420)


def ask_continuous_page_options(parent: QWidget | None) -> bool | None:
    """Return whether to trim blank space, or None when cancelled."""
    dialog = ContinuousPageDialog(parent)
    if dialog.exec() != QDialog.DialogCode.Accepted:
        return None
    return dialog.trim_checkbox.isChecked()
