import sys
from dataclasses import dataclass
from typing import Optional, Sequence

from PyQt6 import uic
from PyQt6.QtCore import Qt, pyqtSignal
from PyQt6.QtGui import QColor
from PyQt6.QtWidgets import (
    QApplication,
    QComboBox,
    QFrame,
    QMainWindow,
    QMessageBox,
    QPlainTextEdit,
    QPushButton,
    QTableWidget,
    QTableWidgetItem,
    QWidget,
)

from src.utils import UI_DIR
UI_FILE = UI_DIR / "resolve_case_v2.ui"

# Column indices of ``tblSuspectInfo`` (must match the column order in the .ui file).
NAME_COL = 0
VERDICT_COL = 1
APPREHENDED_COL = 2

# Role used to store each ``Incident`` on its combo box entry (hidden from the user).
DATA_ROLE = Qt.ItemDataRole.UserRole

# Text shown in the combo box while no incident is chosen.
INCIDENT_PLACEHOLDER = "Select an incident"

# Foreground colours, from the app's dark / gold theme.
RED = QColor(207, 125, 114)
GREEN = QColor(127, 176, 140)
MUTED = QColor(139, 148, 163)


AT_LARGE = "At large"
NOT_APPLICABLE = "N/A"
UNKNOWN = "—"
IN_CUSTODY = "In custody"


# Foreground colour of the "Apprehended" cell for each status.
APPREHENDED_COLORS = {
    AT_LARGE: RED,
    NOT_APPLICABLE: MUTED,
    UNKNOWN: MUTED,
    IN_CUSTODY: GREEN,
}


@dataclass(frozen=True)
class Incident:
    """An incident (case) that can be resolved.

    Attributes:
        case_id: Unique identifier of the case.
        codename: The case's codename.
    """

    case_id: int
    codename: str


@dataclass(frozen=True)
class SuspectInfo:
    """A single row of the suspect information table.

    Attributes:
        name: Suspect's name or alias.
        guilty: Whether the suspect has been found guilty.
        apprehended: Apprehension status of the suspect.
        detail: Optional extra text shown after the status, e.g. an arrest
            ID (``"A-0014"``) or a reason (``"non-human"``).
    """

    name: str
    guilty: bool
    apprehended:str 
    detail: str = ""


class ResolveCase(QMainWindow):
    """View for resolving an incident.

    Workflow: the user picks an incident from the drop down and clicks
    "Select Incident"; the controller answers by calling
    :meth:`populate_suspects` with that case's suspects. The user then
    writes the (required) case summary and clicks "Resolve Case".

    "Resolve Case" always applies to the incident that was last loaded with
    "Select Incident", never to a drop down entry that was merely
    highlighted afterwards, so the wrong case can't be resolved by accident.

    A case can only be resolved while it is marked closable. The controller
    decides that (see :meth:`set_closable`); until it says so, "Resolve
    Case" shows an error instead of emitting a signal.

    Signals
    -------
    incident_selected(int)
        "Select Incident" was clicked; carries the case ID.
    resolve_requested(int, str)
        "Resolve Case" was clicked with a loaded, closable incident and a
        non-empty summary; carries the case ID and the summary.
    cancel_requested
        "Cancel" was clicked.
    """

    incident_selected = pyqtSignal(int)
    resolve_requested = pyqtSignal(int, str)
    cancel_requested = pyqtSignal()

    cmbIncident: QComboBox
    btnSelectIncident: QPushButton

    tblSuspectInfo: QTableWidget

    frameClosable: QFrame  # "this case can be closed" notice
    txtSummary: QPlainTextEdit

    btnCancel: QPushButton
    btnResolve: QPushButton

    def __init__(self, parent: Optional[QWidget] = None) -> None:
        super().__init__(parent)

        # Create all widgets from the .ui file and attach them to ``self``.
        uic.loadUi(UI_FILE, self)  # type: ignore

        self.setWindowTitle("Asche Yiu Police Department - Resolve Incident")

        # ID of the incident currently loaded via "Select Incident".
        self._active_case_id: Optional[int] = None

        # Whether the controller has marked the loaded incident as closable.
        self._closable = False

        # The .ui file contains placeholder rows / entries for the designer
        # preview; remove them so the view starts empty.
        self.clear_incidents()

        self._connect_signals()

    def _connect_signals(self) -> None:
        """Wire widget events to the handler methods below."""
        self.btnSelectIncident.clicked.connect(self._on_select_clicked)
        self.btnResolve.clicked.connect(self._on_resolve_clicked)
        self.btnCancel.clicked.connect(self.cancel_requested)

    # ------------------------------------------------------------------
    # Incidents drop down
    # ------------------------------------------------------------------

    def clear_incidents(self) -> None:
        """Remove every incident from the drop down and reset the form.

        The suspect table, the "can be closed" notice and the summary are
        cleared too, since they belonged to the old list.
        """
        self.cmbIncident.clear()
        self.cmbIncident.setPlaceholderText(INCIDENT_PLACEHOLDER)
        self.cmbIncident.setCurrentIndex(-1)

        self._active_case_id = None
        self.clear_suspects()
        self.set_closable(False)
        self.txtSummary.clear()

    def populate_incidents(self, incidents: Sequence[Incident]) -> None:
        """Replace the drop down entries with ``incidents``.

        Each entry reads ``0005  ·  Blue Harbor``; the full :class:`Incident`
        is stored on the entry in a hidden data role. The rest of the form
        is reset (see :meth:`clear_incidents`) and nothing is chosen
        afterwards.

        Args:
            incidents: The incidents to offer, in the order they should appear.
        """
        self.clear_incidents()
        for incident in incidents:
            text = f"{incident.case_id:04d}  ·  {incident.codename}"
            self.cmbIncident.addItem(text, userData=incident)
        self.cmbIncident.setCurrentIndex(-1)

    # ------------------------------------------------------------------
    # Suspect table
    # ------------------------------------------------------------------

    def clear_suspects(self) -> None:
        """Remove every row from the suspect table.

        Only the rows are removed; the column headers defined in the .ui
        file are kept.
        """
        self.tblSuspectInfo.setRowCount(0)

    def populate_suspects(self, suspects: Sequence[SuspectInfo]) -> None:
        """Replace the suspect table contents with ``suspects``.

        Args:
            suspects: The suspects of the loaded incident, in display order.
        """
        self.clear_suspects()
        self.tblSuspectInfo.setRowCount(len(suspects))

        for row, suspect in enumerate(suspects):
            self._set_row(row, suspect)

    def set_closable(self, closable: bool) -> None:
        """Mark the loaded incident as closable (or not).

        This shows or hides the "this case can be closed" notice and decides
        whether "Resolve Case" is allowed: while the incident is not
        closable, resolving is blocked with an error message.

        The view does not know the closing rule; the controller does, and
        must call this with ``True`` after :meth:`populate_suspects` for a
        case that may be closed. It is reset to ``False`` whenever an
        incident is (re)selected or the incident list is replaced.
        """
        self._closable = closable
        self.frameClosable.setVisible(closable)

    # ------------------------------------------------------------------
    # Feedback
    # ------------------------------------------------------------------

    def show_error(self, message: str) -> None:
        """Show ``message`` to the user in a modal warning dialog."""
        QMessageBox.warning(self, "Resolve Incident", message)

    # ------------------------------------------------------------------
    # Slots and helpers
    # ------------------------------------------------------------------

    def _on_select_clicked(self) -> None:
        """Slot: load the chosen incident and announce its case ID."""
        incident: Optional[Incident] = self.cmbIncident.currentData(DATA_ROLE)
        if incident is None:
            self.show_error("Please choose an incident from the list.")
            return

        # A summary written for another case doesn't belong to this one.
        if incident.case_id != self._active_case_id:
            self.txtSummary.clear()

        # Stale information is hidden until the controller supplies the new one.
        self.clear_suspects()
        self.set_closable(False)

        self._active_case_id = incident.case_id
        self.incident_selected.emit(incident.case_id)

    def _on_resolve_clicked(self) -> None:
        """Slot: emit the loaded case ID and the summary, if resolving is allowed."""
        if self._active_case_id is None:
            self.show_error("Please select an incident first.")
            return

        if not self._closable:
            self.show_error(
                "This case cannot be resolved yet. All guilty human suspects "
                "must be in custody first."
            )
            return

        summary = self.txtSummary.toPlainText().strip()
        if not summary:
            self.show_error("Please enter a case summary.")
            self.txtSummary.setFocus()
            return

        self.resolve_requested.emit(self._active_case_id, summary)

    def _set_row(self, row: int, suspect: SuspectInfo) -> None:
        """Write one ``SuspectInfo`` into ``row`` of the table.

        "Guilty" and the apprehension status are coloured; the status text
        gets the optional detail appended (``In custody  ·  A-0014``).
        """
        self.tblSuspectInfo.setItem(row, NAME_COL, QTableWidgetItem(suspect.name))

        verdict_item = QTableWidgetItem("Guilty" if suspect.guilty else "Not guilty")
        if suspect.guilty:
            verdict_item.setForeground(RED)
        self.tblSuspectInfo.setItem(row, VERDICT_COL, verdict_item)

        text = suspect.apprehended
        if suspect.detail:
            text += f"  ·  {suspect.detail}"
        status_item = QTableWidgetItem(text)
        status_item.setForeground(APPREHENDED_COLORS[suspect.apprehended])
        self.tblSuspectInfo.setItem(row, APPREHENDED_COL, status_item)


# ----------------------------------------------------------------------
# Demo (not part of the view)
# ----------------------------------------------------------------------

def _demo_is_closable(suspects: Sequence[SuspectInfo]) -> bool:
    """Demo rule: every guilty human suspect is in custody.

    ("N/A" stands for suspects that can't be apprehended, e.g. non-humans.)
    """
    return all(
        s.apprehended in (IN_CUSTODY, NOT_APPLICABLE)
        for s in suspects
        if s.guilty
    )


def main() -> None:
    app = QApplication(sys.argv)
    window = ResolveCase()

    # Demo data: the suspects of each incident, keyed by case ID. In the real
    # app the controller would query these from the database.
    suspects_by_case = {
        5: [
            SuspectInfo("Dock Worker X", True, IN_CUSTODY, "A-0014"),
            SuspectInfo("Great White (shark)", True, NOT_APPLICABLE, "non-human"),
            SuspectInfo("Harbor Master", False, UNKNOWN),
        ],
        9: [
            SuspectInfo("Night Janitor", True, AT_LARGE),
            SuspectInfo("Paper Tiger", True, IN_CUSTODY, "A-0021"),
            SuspectInfo("Lantern Maker", False, UNKNOWN),
        ],
    }
    window.populate_incidents([
        Incident(5, "Blue Harbor"),
        Incident(9, "Paper Lantern"),
    ])

    # Simulate the controller's side of the signals.
    def on_incident_selected(case_id: int) -> None:
        print("Incident selected:", case_id)
        suspects = suspects_by_case[case_id]
        window.populate_suspects(suspects)
        window.set_closable(_demo_is_closable(suspects))

    window.incident_selected.connect(on_incident_selected)
    window.resolve_requested.connect(
        lambda case_id, summary: print("Resolve case", case_id, "with summary:", summary)
    )
    window.cancel_requested.connect(lambda: print("Cancel requested"))

    window.show()
    sys.exit(app.exec())


if __name__ == "__main__":
    main()
