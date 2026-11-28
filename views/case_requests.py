import sys
from dataclasses import dataclass
from enum import Enum
from typing import Optional, Sequence

from PyQt6 import uic
from PyQt6.QtCore import Qt, pyqtSignal
from PyQt6.QtGui import QColor
from PyQt6.QtWidgets import (
    QApplication,
    QMainWindow,
    QPushButton,
    QTableWidget,
    QTableWidgetItem,
    QComboBox
)

from src.utils import UI_DIR
UI_FILE = UI_DIR / "case_requests.ui"

# Column indices of ``tblRequests`` (must match the column order in the .ui file).
TYPE_COL = 0
SUBJECT_COL = 1
SUBMITTED_COL = 2
STATUS_COL = 3


PENDING = "Pending"
ACCEPTED = "Accepted"
REJECTED = "Rejected"


# Foreground colour of the status cell, taken from the app's dark / gold theme
# (same colours the .ui file uses for its placeholder rows).
STATUS_COLORS = {
    PENDING: QColor(195, 164, 89),    # gold
    ACCEPTED: QColor(127, 176, 140),  # green
    REJECTED: QColor(207, 125, 114),  # red
}

# Maps the text of each ``cmbFilter`` entry (as defined in the .ui file) to the
# status it filters on. ``None`` means "do not filter" (show every request).
FILTER_OPTIONS = {
    "All requests": None,
    "Pending": PENDING,
    "Accepted": ACCEPTED,
    "Rejected": REJECTED,
}


@dataclass()
class CaseRequest:
    """A single row of the requests table.

    Attributes:
        request_type: Kind of request, e.g. ``"New case"`` or ``"Link suspect"``.
        subject: What the request is about, e.g. the case or suspect name.
        submitted: Human-readable submission time, e.g. ``"Today, 02:20"``.
        status: Current state of the request.
    """

    request_type: str
    subject: str
    submitted: str
    status: str 

class FWCaseRequests(QMainWindow):
    """View listing the user's case requests, filterable by status.
    """

    back_requested = pyqtSignal()

    tblRequests: QTableWidget

    btnBack: QPushButton

    cmbFilter: QComboBox


    def __init__(self, parent=None) -> None:
        super().__init__(parent)

        # Create all widgets from the .ui file and attach them to ``self``.
        uic.loadUi(UI_FILE, self) # type: ignore

        self.setWindowTitle("Asche Yiu Police Department - Pending Requests")

        # The .ui file contains placeholder rows for the designer preview;
        # remove them so the table starts empty.
        self.clear_table()

        self._connect_signals()

    def _connect_signals(self) -> None:
        """Wire widget events to the handler methods below."""
        self.btnBack.clicked.connect(self.back_requested)
        self.cmbFilter.currentTextChanged.connect(self._on_filter_changed)

    # ------------------------------------------------------------------
    # Public API
    # ------------------------------------------------------------------

    def clear_table(self) -> None:
        """Remove every row from the table.
        """
        self.tblRequests.setRowCount(0)

    def populate_table(self, requests: Sequence[CaseRequest]) -> None:
        """Replace the table contents with ``requests``.

        Any existing rows are cleared first. The currently selected filter
        is re-applied afterwards, so newly added rows that do not match it
        stay hidden.

        Args:
            requests: The requests to display, in the order they should
                appear (top to bottom).
        """
        self.clear_table()
        self.tblRequests.setRowCount(len(requests))

        for row, request in enumerate(requests):
            self._set_row(row, request)

        self.apply_status_filter(self.current_filter())

    def apply_status_filter(self, status: Optional[str]) -> None:
        """Show only the rows whose status equals ``status``.

        Rows are hidden rather than deleted, so no data is lost and
        switching filters is instant.

        Args:
            status: The status to show, or ``None`` to show every row.
        """
        for row in range(self.tblRequests.rowCount()):
            row_status = self._status_at(row)
            hidden = status is not None and row_status != status
            self.tblRequests.setRowHidden(row, hidden)

    def current_filter(self) -> Optional[str]:
        """Return the status selected in the combo box (``None`` = all)."""
        return FILTER_OPTIONS.get(self.cmbFilter.currentText())

    # ------------------------------------------------------------------
    # Internal helpers
    # ------------------------------------------------------------------

    def _on_filter_changed(self) -> None:
        """Slot: re-filter the table when the user picks another option."""
        self.apply_status_filter(self.current_filter())

    def _set_row(self, row: int, request: CaseRequest) -> None:
        """Write one ``CaseRequest`` into ``row`` of the table.
        """
        self.tblRequests.setItem(row, TYPE_COL, QTableWidgetItem(request.request_type))
        self.tblRequests.setItem(row, SUBJECT_COL, QTableWidgetItem(request.subject))
        self.tblRequests.setItem(row, SUBMITTED_COL, QTableWidgetItem(request.submitted))

        status_item = QTableWidgetItem(request.status)
        status_item.setForeground(STATUS_COLORS[request.status])
        self.tblRequests.setItem(row, STATUS_COL, status_item)

    def _status_at(self, row: int) -> Optional[str]:
        """Read the status back from the table for ``row``.

        Returns ``None`` if the cell is missing or holds unknown text.
        """
        item = self.tblRequests.item(row, STATUS_COL)
        if item is None:
            return None
        try:
            return item.text()
        except ValueError:
            return None


def main() -> None:
    app = QApplication(sys.argv)
    window = FWCaseRequests()

    # Demo data. Try the "All requests / Pending / Accepted / Rejected"
    # combo box to see the filtering in action.
    window.back_requested.connect(lambda: print("Back Requested"))
    window.populate_table([
        CaseRequest("New case", "Night Heron", "Today, 02:20", PENDING),
        CaseRequest("Case change", "Blue Harbor (v2.1)", "Today, 10:42", PENDING),
        CaseRequest("New suspect", "Red Cap", "Yesterday, 16:05", ACCEPTED),
        CaseRequest("Link suspect", "Dock Worker X → 0005", "17/10/2026", ACCEPTED),
        CaseRequest("New case", "Rusty Anchor", "12/10/2026", REJECTED),
    ])

    window.show()
    sys.exit(app.exec())


if __name__ == "__main__":
    main()