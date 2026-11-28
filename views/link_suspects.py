import sys
from dataclasses import dataclass
from enum import Enum
from typing import Optional, Sequence

from PyQt6 import uic
from PyQt6.QtCore import Qt, pyqtSignal
from PyQt6.QtGui import QColor
from PyQt6.QtWidgets import (
    QApplication,
    QComboBox,
    QLineEdit,
    QMainWindow,
    QMessageBox,
    QPushButton,
    QTableWidget,
    QTableWidgetItem,
)

from src.utils import UI_DIR
UI_FILE = UI_DIR / "link_suspects_v2.ui"

# Column indices of tblSuspects
ID_COL = 0
NAME_COL = 1
GUILTY_COL = 2
APPREHENDED_COL = 3


AT_LARGE = "At large"
NOT_APPLICABLE = "N/A"
UNKNOWN = "—"
IN_CUSTODY = "In custody"
ALL_STATUSES = "All statuses"


# Foreground colour of the "Apprehended" cell, from the app's dark / gold theme.
APPREHENDED_COLORS = {
    AT_LARGE: QColor(207, 125, 114),       # red
    NOT_APPLICABLE: QColor(139, 148, 163),  # muted grey
    UNKNOWN: QColor(139, 148, 163),         # muted grey
    IN_CUSTODY: QColor(127, 176, 140),      # green
}



@dataclass()
class Suspect:
    """A single row of the suspects table.

    Attributes:
        suspect_id: Unique identifier, e.g. ``"S-001"``.
        name: Suspect's name or alias.
        guilty: Whether the suspect has been found guilty.
        apprehended: Apprehension status of the suspect.
    """

    suspect_id: str
    name: str
    guilty: bool
    apprehended: str

class FWLinkSuspects(QMainWindow):
    """View for choosing which suspects to link to a case.

    The user can search the list by name or ID, narrow it by apprehension
    status, tick one or more suspects and submit them. The view only
    displays data and emits signals; a controller is expected to call
    :meth:`populate_table` and to react to the signals below.

    Signals:
        new_suspect_requested: "Create New Suspect" was clicked.
        cancel_requested: "Cancel" was clicked.
        submit_requested(list): "Submit Request(s)" was clicked with at least
            one suspect ticked. Carries the ticked ``Suspect`` objects.
    """

    new_suspect_requested = pyqtSignal()
    cancel_requested = pyqtSignal()
    submit_requested = pyqtSignal(list)

    tblSuspects: QTableWidget

    txtSearch: QLineEdit
    cmbApprehended: QComboBox

    btnNewSuspect: QPushButton
    btnCancel: QPushButton
    btnSubmit: QPushButton


    def __init__(self, parent=None) -> None:
        super().__init__(parent)

        # Create all widgets from the .ui file and attach them to ``self``.
        uic.loadUi(UI_FILE, self) # type: ignore

        self.setWindowTitle("Asche Yiu Police Department - Link Suspects")

        # The .ui file contains placeholder rows for the designer preview;
        # remove them so the table starts empty.
        self.clear_table()

        self._connect_signals()

    def _connect_signals(self) -> None:
        """Wire widget events to the handler methods below."""
        self.btnNewSuspect.clicked.connect(self.new_suspect_requested)
        self.btnCancel.clicked.connect(self.cancel_requested)
        self.btnSubmit.clicked.connect(self._on_submit_clicked)

        self.txtSearch.textChanged.connect(self._on_filter_changed)
        self.cmbApprehended.currentTextChanged.connect(self._on_filter_changed)


    # ------------------------------------------------------------------
    # Public API
    # ------------------------------------------------------------------

    def clear_table(self) -> None:
        """Remove every row from the table.

        Only the rows are removed; the column headers defined in the .ui
        file are kept.
        """
        self.tblSuspects.setRowCount(0)

    def populate_table(self, suspects: Sequence[Suspect]) -> None:
        """Replace the table contents with ``suspects``.

        Existing rows are cleared first, so every suspect starts unticked.
        The current search text and status filter are re-applied afterwards.

        Args:
            suspects: The suspects to display, in the order they should
                appear (top to bottom).
        """
        self.clear_table()
        self.tblSuspects.setRowCount(len(suspects))

        for row, suspect in enumerate(suspects):
            self._set_row(row, suspect)

        self.apply_filters()

    def checked_suspects(self) -> list[Suspect]:
        """Return every suspect whose check box is ticked, in table order.

        Hidden rows are included: a tick survives changing the search or
        the status filter, so nothing the user ticked is silently dropped.
        """
        checked = []
        for row in range(self.tblSuspects.rowCount()):
            id_item = self.tblSuspects.item(row, ID_COL)
            if id_item is not None and id_item.checkState() == Qt.CheckState.Checked:
                checked.append(id_item.data(Qt.ItemDataRole.UserRole))
        return checked

    def apply_filters(self) -> None:
        """Show only the rows matching both the search text and the status filter.

        A row is visible when:

        * the search text is contained (case-insensitively) in the suspect's
          name or ID, or the search box is empty, **and**
        * the suspect's status equals the one selected in the combo box, or
          "All statuses" is selected.

        Rows are hidden rather than deleted, so ticks are preserved.
        """
        query = self.txtSearch.text().strip().casefold()
        status = self.cmbApprehended.currentText()

        for row in range(self.tblSuspects.rowCount()):
            suspect = self._suspect_at(row)
            if suspect is None:
                continue

            matches_text = (
                not query
                or query in suspect.name.casefold()
                or query in suspect.suspect_id.casefold()
            )
            matches_status = status is None or status == ALL_STATUSES or suspect.apprehended == status 

            self.tblSuspects.setRowHidden(row, not (matches_text and matches_status))

    def show_error(self, message: str) -> None:
        """Show ``message`` to the user in a modal warning dialog."""
        QMessageBox.warning(self, "Link Suspects", message)

    # ------------------------------------------------------------------
    # Internal helpers
    # ------------------------------------------------------------------

    def _on_filter_changed(self, _value: str) -> None:
        """Slot: re-filter when the search text or status selection changes."""
        self.apply_filters()

    def _on_submit_clicked(self) -> None:
        """Slot: emit the ticked suspects, or show an error if there are none."""
        checked = self.checked_suspects()
        if not checked:
            self.show_error("Please select at least one suspect before submitting.")
            return
        self.submit_requested.emit(checked)

    def _set_row(self, row: int, suspect: Suspect) -> None:
        """Write one ``Suspect`` into ``row`` of the table.

        The ID cell carries the (initially unticked) check box and keeps the
        ``Suspect`` object in its ``UserRole`` data, so it can be handed back
        by :meth:`checked_suspects` without a separate lookup list.
        """
        id_item = QTableWidgetItem(suspect.suspect_id)
        id_item.setFlags(id_item.flags() | Qt.ItemFlag.ItemIsUserCheckable)
        id_item.setCheckState(Qt.CheckState.Unchecked)
        id_item.setData(Qt.ItemDataRole.UserRole, suspect)
        self.tblSuspects.setItem(row, ID_COL, id_item)

        self.tblSuspects.setItem(row, NAME_COL, QTableWidgetItem(suspect.name))
        self.tblSuspects.setItem(
            row, GUILTY_COL, QTableWidgetItem("Guilty" if suspect.guilty else "Not guilty")
        )

        status_item = QTableWidgetItem(suspect.apprehended)
        status_item.setForeground(APPREHENDED_COLORS[suspect.apprehended])
        self.tblSuspects.setItem(row, APPREHENDED_COL, status_item)

    def _suspect_at(self, row: int) -> Optional[Suspect]:
        """Return the ``Suspect`` stored in ``row``, or ``None`` if unavailable."""
        id_item = self.tblSuspects.item(row, ID_COL)
        if id_item is None:
            return None
        return id_item.data(Qt.ItemDataRole.UserRole)


def main() -> None:
    app = QApplication(sys.argv)
    window = FWLinkSuspects()

    # Demo data and signal handlers. Try searching, filtering and submitting
    # with and without ticked suspects.
    window.populate_table([
        Suspect("S-001", "Dock Worker X", True, AT_LARGE),
        Suspect("S-002", "Great White (shark)", True, NOT_APPLICABLE),
        Suspect("S-003", "Harbor Master", False, UNKNOWN),
        Suspect("S-004", "Red Cap", True, IN_CUSTODY),
        Suspect("S-005", "Night Janitor", False, UNKNOWN),
    ])
    window.submit_requested.connect(
        lambda suspects: print("Submitted:", [s.suspect_id for s in suspects])
    )
    window.cancel_requested.connect(lambda: print("Cancel requested"))
    window.new_suspect_requested.connect(lambda: print("New suspect requested"))

    window.show()
    sys.exit(app.exec())


if __name__ == "__main__":
    main()
