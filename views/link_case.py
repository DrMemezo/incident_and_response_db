import sys
from dataclasses import dataclass, field
from typing import List, Optional, Sequence

from PyQt6 import uic
from PyQt6.QtCore import Qt, pyqtSignal
from PyQt6.QtGui import QColor
from PyQt6.QtWidgets import (
    QApplication,
    QMainWindow,
    QMessageBox,
    QPushButton,
    QTableWidget,
    QTableWidgetItem,
    QWidget,
)

from src.utils import UI_DIR
UI_FILE = UI_DIR / "link_case.ui"

# Column indices of ``tblCases`` and ``tblSuspects`` (must match the .ui file).
CASE_ID_COL = 0
CODENAME_COL = 1

SUSPECT_NAME_COL = 0
GUILTY_COL = 1

# Role used to store each ``LinkableCase`` on its row in the cases table
# and each ``CaseSuspect`` on its row in the suspects table (hidden data).
DATA_ROLE = Qt.ItemDataRole.UserRole

# Foreground colour of a "Guilty" verdict, from the app's dark / gold theme.
GUILTY_COLOR = QColor(207, 125, 114)


@dataclass(frozen=True)
class CaseSuspect:
    """A suspect of a case, as listed in the suspects table.

    Attributes:
        suspect_id: Unique identifier of the suspect.
        name: Suspect's name or alias.
        guilty: Whether the suspect has been found guilty. Only guilty
            suspects can actually be linked.
    """

    suspect_id: int
    name: str
    guilty: bool


@dataclass(frozen=True)
class LinkableCase:
    """An ongoing case together with the suspects to offer for it.

    Attributes:
        case_id: Unique identifier of the case.
        codename: The case's codename.
        suspects: The case's suspects who are still at large. (The view
            shows exactly what it is given; deciding who is "at large" is
            up to whoever builds this list.)
    """

    case_id: int
    codename: str
    suspects: Sequence[CaseSuspect] = field(default_factory=list)


class LinkCase(QMainWindow):
    """View for linking something to one suspect of an ongoing case.

    The view holds the cases *and* their suspects (see :meth:`populate_cases`),
    so clicking a case fills the suspects table instantly and the controller
    only has to supply the data and react to the signals.

    Signals
    -------
    link_requested(int, int)
        "Link" was clicked with a case and a guilty suspect selected;
        carries ``(case_id, suspect_id)``.
    cancel_requested
        "Cancel" was clicked.
    """

    link_requested = pyqtSignal(int, int)
    cancel_requested = pyqtSignal()

    tblCases: QTableWidget
    tblSuspects: QTableWidget

    btnCancel: QPushButton
    btnLink: QPushButton

    def __init__(self, parent: Optional[QWidget] = None) -> None:
        super().__init__(parent)

        # Create all widgets from the .ui file and attach them to ``self``.
        uic.loadUi(UI_FILE, self)  # type: ignore

        self.setWindowTitle("Asche Yiu Police Department - Link to Case")

        # The .ui file contains placeholder rows for the designer preview;
        # remove them so the view starts empty.
        self.clear_cases()

        self._connect_signals()

    def _connect_signals(self) -> None:
        """Wire widget events to the handler methods below."""
        self.tblCases.itemSelectionChanged.connect(self._on_case_selection_changed)
        self.btnLink.clicked.connect(self._on_link_clicked)
        self.btnCancel.clicked.connect(self.cancel_requested)

    # ------------------------------------------------------------------
    # Public API
    # ------------------------------------------------------------------

    def clear_cases(self) -> None:
        """Remove every case, and with it every suspect, from the view.

        Only the rows are removed; the column headers defined in the .ui
        file are kept.
        """
        self.tblCases.setRowCount(0)
        self.tblSuspects.setRowCount(0)

    def populate_cases(self, cases: Sequence[LinkableCase]) -> None:
        """Replace the cases table with ``cases``.

        Each case brings its own suspects, which are shown when the user
        selects it. Nothing is selected afterwards, so the suspects table
        starts empty.

        Args:
            cases: The ongoing cases, in the order they should appear.
        """
        self.clear_cases()
        self.tblCases.setRowCount(len(cases))

        for row, case in enumerate(cases):
            self._set_case_row(row, case)

    def selected_case(self) -> Optional[LinkableCase]:
        """Return the case selected in the cases table, or ``None``."""
        return self._selected_data(self.tblCases, CASE_ID_COL)

    def selected_suspect(self) -> Optional[CaseSuspect]:
        """Return the suspect selected in the suspects table, or ``None``."""
        return self._selected_data(self.tblSuspects, SUSPECT_NAME_COL)

    def show_error(self, message: str) -> None:
        """Show ``message`` to the user in a modal warning dialog."""
        QMessageBox.warning(self, "Link to Case", message)

    # ------------------------------------------------------------------
    # Slots
    # ------------------------------------------------------------------

    def _on_case_selection_changed(self) -> None:
        """Slot: show the suspects of the newly selected case."""
        case = self.selected_case()
        self._populate_suspects(case.suspects if case is not None else [])

    def _on_link_clicked(self) -> None:
        """Slot: emit the chosen case and suspect, or explain what is missing."""
        case = self.selected_case()
        if case is None:
            self.show_error("Please select a case first.")
            return

        suspect = self.selected_suspect()
        if suspect is None:
            self.show_error("Please select a suspect.")
            return

        if not suspect.guilty:
            self.show_error("Only guilty suspects can be linked.")
            return

        self.link_requested.emit(case.case_id, suspect.suspect_id)

    # ------------------------------------------------------------------
    # Helpers
    # ------------------------------------------------------------------

    @staticmethod
    def _selected_data(table: QTableWidget, data_col: int):
        """Return the object stored on the selected row of ``table``, if any.

        ``data_col`` is the column whose cell holds the hidden data.
        """
        rows = table.selectionModel().selectedRows() #type:ignore
        if not rows:
            return None
        item = table.item(rows[0].row(), data_col)
        return item.data(DATA_ROLE) if item is not None else None

    def _set_case_row(self, row: int, case: LinkableCase) -> None:
        """Write one ``LinkableCase`` into ``row`` of the cases table.

        The ID cell keeps the case object in its hidden data role, so
        selecting a row gives access to the case's suspects without a
        separate lookup list.
        """
        id_item = QTableWidgetItem(f"{case.case_id:04d}")
        id_item.setData(DATA_ROLE, case)
        self.tblCases.setItem(row, CASE_ID_COL, id_item)
        self.tblCases.setItem(row, CODENAME_COL, QTableWidgetItem(case.codename))

    def _populate_suspects(self, suspects: Sequence[CaseSuspect]) -> None:
        """Replace the suspects table contents with ``suspects``."""
        self.tblSuspects.setRowCount(0)
        self.tblSuspects.setRowCount(len(suspects))

        for row, suspect in enumerate(suspects):
            name_item = QTableWidgetItem(suspect.name)
            name_item.setData(DATA_ROLE, suspect)
            self.tblSuspects.setItem(row, SUSPECT_NAME_COL, name_item)

            verdict_item = QTableWidgetItem("Guilty" if suspect.guilty else "Not guilty")
            if suspect.guilty:
                verdict_item.setForeground(GUILTY_COLOR)
            self.tblSuspects.setItem(row, GUILTY_COL, verdict_item)


def main() -> None:
    app = QApplication(sys.argv)
    window = LinkCase()

    # Demo data: ongoing cases, each with its at-large suspects. In the real
    # app the controller would query these from the database.
    window.populate_cases([
        LinkableCase(5, "Blue Harbor", [
            CaseSuspect(101, "Dock Worker X", guilty=True),
            CaseSuspect(102, "Pier Lookout", guilty=True),
            CaseSuspect(103, "Harbor Master", guilty=False),
        ]),
        LinkableCase(9, "Paper Lantern", [
            CaseSuspect(201, "Night Janitor", guilty=True),
            CaseSuspect(202, "Lantern Maker", guilty=False),
        ]),
        LinkableCase(12, "Silent Pier", [
            CaseSuspect(301, "Red Cap", guilty=True),
        ]),
        LinkableCase(14, "Iron Gull"),  # no suspects at large
    ])

    # Simulate the controller's side of the signals.
    window.link_requested.connect(
        lambda case_id, suspect_id: print(f"Link case {case_id} / suspect {suspect_id}")
    )
    window.cancel_requested.connect(lambda: print("Cancel requested"))

    window.show()
    sys.exit(app.exec())


if __name__ == "__main__":
    main()
