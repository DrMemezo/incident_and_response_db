import sys
from dataclasses import dataclass
from typing import Optional, Sequence

from PyQt6 import uic
from PyQt6.QtCore import Qt, pyqtSignal
from PyQt6.QtGui import QColor
from PyQt6.QtWidgets import (
    QApplication,
    QComboBox,
    QMainWindow,
    QMessageBox,
    QPushButton,
    QTableWidget,
    QTableWidgetItem,
    QWidget,
)

from src.utils import UI_DIR
UI_FILE = UI_DIR / "assign_case.ui"

# Column indices of ``tblUnassigned`` (must match the column order in the .ui file).
CASE_ID_COL = 0
CODENAME_COL = 1
STATUS_COL = 2
TIME_COL = 3

# Role used to store each ``UnassignedCase`` on its table row (in the ID cell)
# and each ``Detective`` on its combo box entry. Hidden from the user.
DATA_ROLE = Qt.ItemDataRole.UserRole

# Text shown in the combo box while no detective is chosen.
DETECTIVE_PLACEHOLDER = "Select a detective"

# Every case in this table is waiting for a detective, so every status cell
# uses the theme's gold.
STATUS_COLOR = QColor(195, 164, 89)


@dataclass()
class Detective:
    """A detective who can be assigned to a case.

    This is what :attr:`AssignCase.assign_requested` carries.

    Attributes:
        detective_id: Unique identifier of the detective.
        name: The detective's display name.
    """

    detective_id: int
    name: str


@dataclass()
class UnassignedCase:
    """A single row of the "cases without a detective" table.

    Attributes:
        case_id: Unique identifier of the case.
        codename: The case's codename.
        status: Human-readable status, e.g. ``"Awaiting"``.
        incident_time: Human-readable time of the incident,
            e.g. ``"19/10/2026 02:15"``.
    """

    case_id: int
    codename: str
    status: str
    incident_time: str


class AssignCase(QMainWindow):
    """View for assigning a detective to a case that has none yet.

    The user selects a case in the table, picks a detective from the drop
    down and clicks "Assign Detective". The view only displays data and
    emits signals; a controller is expected to call :meth:`populate_cases`
    and :meth:`populate_detectives` and to react to the signals below.

    Signals
    -------
    back_requested
        "Back" was clicked.
    assign_requested(Detective)
        "Assign Detective" was clicked with a case and a detective chosen.
        Carries the chosen detective (ID and name). To find out *which*
        case, call :meth:`selected_case`.
    """

    back_requested = pyqtSignal()
    assign_requested = pyqtSignal(object)  # Detective

    tblUnassigned: QTableWidget

    cmbDetective: QComboBox
    btnAssign: QPushButton

    btnBack: QPushButton

    def __init__(self, parent: Optional[QWidget] = None) -> None:
        super().__init__(parent)

        # Create all widgets from the .ui file and attach them to ``self``.
        uic.loadUi(UI_FILE, self)  # type: ignore

        self.setWindowTitle("Asche Yiu Police Department - Assign Detective")

        # The .ui file contains placeholder rows / entries for the designer
        # preview; remove them so the view starts empty.
        self.clear_cases()
        self.clear_detectives()

        self._connect_signals()

    def _connect_signals(self) -> None:
        """Wire widget events to the handler methods below."""
        self.btnBack.clicked.connect(self.back_requested)
        self.btnAssign.clicked.connect(self._on_assign_clicked)

    # ------------------------------------------------------------------
    # Cases table
    # ------------------------------------------------------------------

    def clear_cases(self) -> None:
        """Remove every row from the cases table.

        Only the rows are removed; the column headers defined in the .ui
        file are kept.
        """
        self.tblUnassigned.setRowCount(0)

    def populate_cases(self, cases: Sequence[UnassignedCase]) -> None:
        """Replace the table contents with ``cases``.

        Existing rows are cleared first, so nothing is selected afterwards.

        Args:
            cases: The cases to display, in the order they should appear
                (top to bottom).
        """
        self.clear_cases()
        self.tblUnassigned.setRowCount(len(cases))

        for row, case in enumerate(cases):
            self._set_row(row, case)

    def selected_case(self) -> Optional[UnassignedCase]:
        """Return the case selected in the table, or ``None`` if none is."""
        selected_rows = self.tblUnassigned.selectionModel().selectedRows() #type:ignore
        if not selected_rows:
            return None
        id_item = self.tblUnassigned.item(selected_rows[0].row(), CASE_ID_COL)
        return id_item.data(DATA_ROLE) if id_item is not None else None

    # ------------------------------------------------------------------
    # Detectives drop down
    # ------------------------------------------------------------------

    def clear_detectives(self) -> None:
        """Remove every detective from the drop down.

        The drop down goes back to showing its placeholder text.
        """
        self.cmbDetective.clear()
        self.cmbDetective.setPlaceholderText(DETECTIVE_PLACEHOLDER)
        self.cmbDetective.setCurrentIndex(-1)

    def populate_detectives(self, detectives: Sequence[Detective]) -> None:
        """Replace the drop down entries with ``detectives``.

        Each entry shows the detective's name; the full :class:`Detective`
        (ID and name) is stored on the entry in a hidden data role, so the
        ID is never shown but always travels with the name. Nothing is
        chosen afterwards, so the placeholder text is shown.

        Args:
            detectives: The detectives to offer, in the order they should
                appear.
        """
        self.clear_detectives()
        for detective in detectives:
            self.cmbDetective.addItem(detective.name, userData=detective)
        self.cmbDetective.setCurrentIndex(-1)

    def selected_detective(self) -> Optional[Detective]:
        """Return the detective chosen in the drop down, or ``None``."""
        return self.cmbDetective.currentData(DATA_ROLE)

    # ------------------------------------------------------------------
    # Feedback
    # ------------------------------------------------------------------

    def show_error(self, message: str) -> None:
        """Show ``message`` to the user in a modal warning dialog."""
        QMessageBox.warning(self, "Assign Detective", message)

    # ------------------------------------------------------------------
    # Slots and helpers
    # ------------------------------------------------------------------

    def _on_assign_clicked(self) -> None:
        """Slot: emit the chosen detective, or explain what is missing."""
        if self.selected_case() is None:
            self.show_error("Please select a case first.")
            return

        detective = self.selected_detective()
        if detective is None:
            self.show_error("Please select a detective.")
            return

        self.assign_requested.emit(detective)

    def _set_row(self, row: int, case: UnassignedCase) -> None:
        """Write one ``UnassignedCase`` into ``row`` of the table.

        The ID cell keeps the ``UnassignedCase`` object in its hidden data
        role, so :meth:`selected_case` can hand it back without a separate
        lookup list.
        """
        id_item = QTableWidgetItem(f"{case.case_id:04d}")
        id_item.setData(DATA_ROLE, case)
        self.tblUnassigned.setItem(row, CASE_ID_COL, id_item)

        self.tblUnassigned.setItem(row, CODENAME_COL, QTableWidgetItem(case.codename))

        status_item = QTableWidgetItem(case.status)
        status_item.setForeground(STATUS_COLOR)
        self.tblUnassigned.setItem(row, STATUS_COL, status_item)

        self.tblUnassigned.setItem(row, TIME_COL, QTableWidgetItem(case.incident_time))


def main() -> None:
    app = QApplication(sys.argv)
    window = AssignCase()

    window.populate_cases([
        UnassignedCase(7, "Night Heron", "Awaiting", "19/10/2026 02:15"),
        UnassignedCase(10, "Red Kestrel", "Awaiting", "19/10/2026 11:20"),
    ])
    window.populate_detectives([
        Detective(21, "Nadia Farooq"),
        Detective(34, "Imran Qazi"),
        Detective(48, "Sana Mirza"),
    ])

    # Simulate the controller's side of the signals.
    window.assign_requested.connect(
        lambda detective: print("Assign", detective, "to", window.selected_case())
    )
    window.back_requested.connect(lambda: print("Back requested"))

    window.show()
    sys.exit(app.exec())


if __name__ == "__main__":
    main()
