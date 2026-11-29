import sys
from dataclasses import dataclass
from datetime import datetime
from enum import Enum
from typing import Optional, Sequence

from PyQt6 import uic
from PyQt6.QtCore import Qt, pyqtSignal
from PyQt6.QtWidgets import (
    QApplication,
    QComboBox,
    QLineEdit,
    QMainWindow,
    QMessageBox,
    QPushButton,
    QTableWidget,
    QTableWidgetItem,
    QWidget,
)

from src.utils import UI_DIR
UI_FILE = UI_DIR / "manage_arrested.ui"

# Column indices of ``tblArrested`` (must match the column order in the .ui file).
ARREST_ID_COL = 0
NAME_COL = 1
ETHNICITY_COL = 2
TIME_COL = 3
LINKED_CASES_COL = 4

# Role used to store each ``ArrestSummary`` on its table row (in the ID cell).
# Hidden from the user.
DATA_ROLE = Qt.ItemDataRole.UserRole

# How the time of arrest is displayed, e.g. "17/10/2026 23:05".
TIME_FORMAT = "%d/%m/%Y %H:%M"


class SearchField(Enum):
    """What the search text is compared against."""

    ID = "id"
    NAME = "name"


# Maps each ``cmbSearchBy`` entry (as defined in the .ui file) to the field
# it searches.
SEARCH_FIELDS = {
    "Search by ID": SearchField.ID,
    "Search by name": SearchField.NAME,
}


def format_arrest_id(arrest_id: int) -> str:
    """Return the displayed form of an arrest ID, e.g. ``14`` -> ``A-0014``."""
    return f"A-{arrest_id:04d}"


@dataclass(frozen=True)
class ArrestSummary:
    """A single row of the arrested table.

    This is what :attr:`ManageArrested.view_details_requested` carries.

    Attributes:
        arrest_id: Unique identifier of the arrest.
        name: The arrested person's name.
        ethnicity: The arrested person's ethnicity.
        arrest_time: When the arrest happened.
        linked_cases: Number of cases the arrest is linked to.
    """

    arrest_id: int
    name: str
    ethnicity: str
    arrest_time: datetime
    linked_cases: int


class ManageArrested(QMainWindow):
    """View listing every arrest, with a search box to narrow the list.

    The view holds the rows it was given (see :meth:`populate_arrests`), so
    searching is instant. The controller supplies the data and reacts to the
    signals below.

    Searching: the table is filtered as the user types, or changes the
    "search by" entry. With no text (or only spaces) nothing is filtered.
    Matching is case-insensitive and looks for the text *anywhere* in the
    arrest ID (``A-0014``) or in the name.

    Signals
    -------
    back_requested
        "Back" was clicked.
    search_requested(SearchField, str)
        "Search" was clicked (or Enter pressed in the search box); carries
        what is searched and the text. The view has already filtered its
        rows; this lets a controller log the search or run a wider one.
    view_details_requested(ArrestSummary)
        "View Details" was clicked with a row selected; carries that row.
    """

    back_requested = pyqtSignal()
    search_requested = pyqtSignal(object, str)  # SearchField, text
    view_details_requested = pyqtSignal(object)  # ArrestSummary

    cmbSearchBy: QComboBox
    edtSearch: QLineEdit
    btnSearch: QPushButton

    tblArrested: QTableWidget

    btnBack: QPushButton
    btnViewDetails: QPushButton

    def __init__(self, parent: Optional[QWidget] = None) -> None:
        super().__init__(parent)

        # Create all widgets from the .ui file and attach them to ``self``.
        uic.loadUi(UI_FILE, self)  # type: ignore

        self.setWindowTitle("Asche Yiu Police Department - Manage Arrested")

        # The .ui file contains placeholder rows for the designer preview;
        # remove them so the view starts empty.
        self.clear_arrests()

        self._connect_signals()

    def _connect_signals(self) -> None:
        """Wire widget events to the handler methods below."""
        self.btnBack.clicked.connect(self.back_requested)
        self.btnViewDetails.clicked.connect(self._on_view_details_clicked)

        # Filter live, so clearing the text restores the full list.
        self.edtSearch.textChanged.connect(self._on_filter_changed)
        self.cmbSearchBy.currentTextChanged.connect(self._on_filter_changed)

        # Explicit "submit" of a search: also tell the controller.
        self.btnSearch.clicked.connect(self._on_search_clicked)
        self.edtSearch.returnPressed.connect(self._on_search_clicked)

    # ------------------------------------------------------------------
    # Public API
    # ------------------------------------------------------------------

    def clear_arrests(self) -> None:
        """Remove every row from the table.

        Only the rows are removed; the column headers defined in the .ui
        file are kept.
        """
        self.tblArrested.setRowCount(0)

    def populate_arrests(self, arrests: Sequence[ArrestSummary]) -> None:
        """Replace the table contents with ``arrests``.

        Existing rows are cleared first. The current search is re-applied
        afterwards, so new rows that don't match it stay hidden.

        Args:
            arrests: The arrests to display, in the order they should appear
                (top to bottom).
        """
        self.clear_arrests()
        self.tblArrested.setRowCount(len(arrests))

        for row, arrest in enumerate(arrests):
            self._set_row(row, arrest)

        self.apply_filter()

    def selected_arrest(self) -> Optional[ArrestSummary]:
        """Return the arrest selected in the table, or ``None`` if none is."""
        rows = self.tblArrested.selectionModel().selectedRows() #type:ignore
        if not rows:
            return None
        id_item = self.tblArrested.item(rows[0].row(), ARREST_ID_COL)
        return id_item.data(DATA_ROLE) if id_item is not None else None

    def current_search(self) -> tuple[SearchField, str]:
        """Return the selected search field and the (trimmed) search text."""
        field = SEARCH_FIELDS[self.cmbSearchBy.currentText()]
        return field, self.edtSearch.text().strip()

    def apply_filter(self) -> None:
        """Show only the rows matching the search box.

        With no search text every row is shown. Otherwise a row is shown
        when the text (case-insensitive) appears in its arrest ID or in its
        name, depending on the selected "search by" entry. Rows are hidden
        rather than deleted, so no data is lost.
        """
        field, text = self.current_search()
        query = text.casefold()

        for row in range(self.tblArrested.rowCount()):
            arrest = self._arrest_at(row)
            if arrest is None:
                continue

            if not query:
                matches = True
            elif field is SearchField.ID:
                matches = query in format_arrest_id(arrest.arrest_id).casefold()
            else:
                matches = query in arrest.name.casefold()

            self.tblArrested.setRowHidden(row, not matches)

        # A selected row that just got hidden must not stay selected, or
        # "View Details" would act on a row the user can't see.
        selected_rows = self.tblArrested.selectionModel().selectedRows()#type:ignore
        if selected_rows and self.tblArrested.isRowHidden(selected_rows[0].row()):
            self.tblArrested.clearSelection()

    def show_error(self, message: str) -> None:
        """Show ``message`` to the user in a modal warning dialog."""
        QMessageBox.warning(self, "Manage Arrested", message)

    # ------------------------------------------------------------------
    # Slots
    # ------------------------------------------------------------------

    def _on_filter_changed(self, _value: str) -> None:
        """Slot: re-filter when the search text or "search by" entry changes."""
        self.apply_filter()

    def _on_search_clicked(self) -> None:
        """Slot: apply the search and announce it to the controller."""
        self.apply_filter()
        field, text = self.current_search()
        self.search_requested.emit(field, text)

    def _on_view_details_clicked(self) -> None:
        """Slot: emit the selected row, or ask the user to select one."""
        arrest = self.selected_arrest()
        if arrest is None:
            self.show_error("Please select an arrest first.")
            return
        self.view_details_requested.emit(arrest)

    # ------------------------------------------------------------------
    # Helpers
    # ------------------------------------------------------------------

    def _set_row(self, row: int, arrest: ArrestSummary) -> None:
        """Write one ``ArrestSummary`` into ``row`` of the table.

        The ID cell keeps the ``ArrestSummary`` in its hidden data role, so
        :meth:`selected_arrest` can hand it back without a separate lookup list.
        """
        id_item = QTableWidgetItem(format_arrest_id(arrest.arrest_id))
        id_item.setData(DATA_ROLE, arrest)
        self.tblArrested.setItem(row, ARREST_ID_COL, id_item)

        self.tblArrested.setItem(row, NAME_COL, QTableWidgetItem(arrest.name))
        self.tblArrested.setItem(row, ETHNICITY_COL, QTableWidgetItem(arrest.ethnicity))
        self.tblArrested.setItem(
            row, TIME_COL, QTableWidgetItem(arrest.arrest_time.strftime(TIME_FORMAT))
        )
        self.tblArrested.setItem(
            row, LINKED_CASES_COL, QTableWidgetItem(str(arrest.linked_cases))
        )

    def _arrest_at(self, row: int) -> Optional[ArrestSummary]:
        """Return the ``ArrestSummary`` stored in ``row``, or ``None``."""
        id_item = self.tblArrested.item(row, ARREST_ID_COL)
        return id_item.data(DATA_ROLE) if id_item is not None else None


def main() -> None:
    app = QApplication(sys.argv)
    window = ManageArrested()

    # Demo data. Try searching "marcus" by name, or "13" by ID.
    window.populate_arrests([
        ArrestSummary(14, "Marcus Dell", "Caucasian", datetime(2026, 10, 17, 23, 5), 2),
        ArrestSummary(13, "Omar Siddiqui", "South Asian", datetime(2026, 10, 14, 8, 40), 1),
        ArrestSummary(12, "Jin-ho Park", "East Asian", datetime(2026, 10, 9, 19, 15), 1),
        ArrestSummary(11, "Lena Okafor", "Black", datetime(2026, 10, 1, 13, 50), 3),
        ArrestSummary(10, "Marcus Webb", "Black", datetime(2026, 9, 22, 6, 30), 1),
    ])

    # Simulate the controller's side of the signals.
    window.view_details_requested.connect(lambda arrest: print("View details:", arrest))
    window.search_requested.connect(
        lambda field, text: print(f"Search requested: {field.name} / {text!r}")
    )
    window.back_requested.connect(lambda: print("Back requested"))

    window.show()
    sys.exit(app.exec())


if __name__ == "__main__":
    main()
