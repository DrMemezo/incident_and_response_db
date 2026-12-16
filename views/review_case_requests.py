import sys
from datetime import datetime
from typing import Iterable, List, Optional, Union

from PyQt6 import uic
from PyQt6.QtCore import Qt, pyqtSignal
from PyQt6.QtWidgets import (
    QApplication,
    QLabel,
    QListWidget,
    QListWidgetItem,
    QMainWindow,
    QPushButton,
    QWidget,
    QFrame
)

from src.utils import UI_DIR

UI_FILE = UI_DIR / "review_case_request.ui"

APP_NAME = "Asche Yiu Police Department"

SUSPECT_ID_ROLE = Qt.ItemDataRole.UserRole
CASE_FILE_ID_ROLE = Qt.ItemDataRole.UserRole

# Matches the "19/10/2026 02:15" style used in the .ui file.
INCIDENT_TIME_FORMAT = "%d/%m/%Y %H:%M"


class ReviewCaseRequest(QMainWindow):
    """Window for reviewing a case request before accepting or declining it.

    The window is a passive view: it displays what the owner gives it and
    reports button presses through signals.

    Signals
    -------
    back_requested
        Back pressed; the owner should return to the previous screen.
    decline_requested
        Decline pressed; the owner should decline the request.
    accept_case_requested(object, int)
        Accept pressed; carries ``(case_id, version)`` as set by
        ``set_case_identity``. Neither value is shown to the user.
    """

    lblCodename: QLabel
    lblFiledBy: QLabel
    lblIncidentTime: QLabel

    lstSuspects: QListWidget
    lstCaseFiles: QListWidget
    lblWorkloadMessage: QLabel
    frameWorkload: QFrame

    btnBack: QPushButton
    btnDecline: QPushButton
    btnAcceptCase: QPushButton

    back_requested = pyqtSignal()
    decline_requested = pyqtSignal()
    accept_case_requested = pyqtSignal(object, object)  # (case_id, version such as "1.1")

    def __init__(self, parent: Optional[QWidget] = None) -> None:
        super().__init__(parent)

        uic.loadUi(UI_FILE, self)  # type: ignore

        # Hidden state; never displayed, only forwarded when Accept is pressed.
        self._case_id: Optional[object] = None
        self._version: Optional[int] = None

        self.btnBack.clicked.connect(self.back_requested.emit)
        self.btnDecline.clicked.connect(self.decline_requested.emit)
        self.btnAcceptCase.clicked.connect(self._on_accept_clicked)

    # ------------------------------------------------------------------
    # Editable header fields
    # ------------------------------------------------------------------
    def clear_request(self) -> None:
        """Empty every field. Used before a request is loaded, so no sample data shows."""
        self.set_codename("")
        self.set_incident_time("")
        self.set_filed_by("")
        self.clear_suspects()
        self.set_case_files([])
        self.hide_workload_message()

    def set_codename(self, codename: str) -> None:
        self.lblCodename.setText(codename)

    def codename(self) -> str:
        return self.lblCodename.text()

    def set_incident_time(self, incident_time: Union[datetime, str]) -> None:
        """Show the time of incident.

        A ``datetime`` is formatted as ``dd/mm/yyyy hh:mm``; a string is
        displayed as given.
        """
        if isinstance(incident_time, datetime):
            incident_time = incident_time.strftime(INCIDENT_TIME_FORMAT)
        self.lblIncidentTime.setText(incident_time)

    def incident_time(self) -> str:
        return self.lblIncidentTime.text()

    def set_filed_by(self, name: str, role: Optional[str] = None) -> None:
        """Show who filed the request, e.g. ``set_filed_by("Ayesha Khan", "Fieldworker")``
        displays ``Ayesha Khan (Fieldworker)``."""
        self.lblFiledBy.setText(f"{name} ({role})" if role else name)

    def filed_by(self) -> str:
        return self.lblFiledBy.text()

    def set_workload_message(self, message: str) -> None:
        self.lblWorkloadMessage.setText(message)
        self.frameWorkload.setVisible(True)

    def hide_workload_message(self) -> None: 
        self.frameWorkload.setVisible(False)

    # ------------------------------------------------------------------
    # Suspects list
    # ------------------------------------------------------------------
    def add_suspect(self, name: str, suspect_id: Optional[object] = None) -> QListWidgetItem:
        """Append a suspect. ``suspect_id`` is stored on the item (not shown)."""
        item = QListWidgetItem(name)
        if suspect_id is not None:
            item.setData(SUSPECT_ID_ROLE, suspect_id)
        self.lstSuspects.addItem(item)
        return item

    def add_suspects(self, names: Iterable[str]) -> None:
        for name in names:
            self.add_suspect(name)

    def clear_suspects(self) -> None:
        self.lstSuspects.clear()

    def set_suspects(self, names: Iterable[str]) -> None:
        """Replace the whole list."""
        self.clear_suspects()
        self.add_suspects(names)

    def suspects(self) -> List[str]:
        return [self.lstSuspects.item(i).text() for i in range(self.lstSuspects.count())] #type: ignore

    # ------------------------------------------------------------------
    # Case files list
    # ------------------------------------------------------------------
    def add_case_file(self, filename: str, file_id: Optional[object] = None) -> QListWidgetItem:
        """Append a case file. ``file_id`` is stored on the item (not shown)."""
        item = QListWidgetItem(filename)
        if file_id is not None:
            item.setData(CASE_FILE_ID_ROLE, file_id)
        self.lstCaseFiles.addItem(item)
        return item

    def add_case_files(self, filenames: Iterable[str]) -> None:
        for filename in filenames:
            self.add_case_file(filename)

    def clear_case_files(self) -> None:
        self.lstCaseFiles.clear()

    def set_case_files(self, filenames: Iterable[str]) -> None:
        """Replace the whole list."""
        self.clear_case_files()
        self.add_case_files(filenames)

    def case_files(self) -> List[str]:
        return [self.lstCaseFiles.item(i).text() for i in range(self.lstCaseFiles.count())] #type:ignore

    # ------------------------------------------------------------------
    # Hidden case identity
    # ------------------------------------------------------------------
    def set_case_identity(self, case_id: object, version: int) -> None:
        """Store the case id and version. Not displayed anywhere."""
        self._case_id = case_id
        self._version = version

    def case_id(self) -> Optional[object]:
        return self._case_id

    def version(self) -> Optional[int]:
        return self._version

    def _on_accept_clicked(self) -> None:
        # Emitted as stored; if set_case_identity was never called this is
        # (None, 0), which the owner can treat as "no case loaded".
        self.accept_case_requested.emit(
            self._case_id, self._version if self._version is not None else 0
        )

    # ------------------------------------------------------------------
    # Convenience
    # ------------------------------------------------------------------
    def clear(self) -> None:
        """Reset every field, both lists and the hidden identity."""
        self.set_codename("")
        self.set_incident_time("")
        self.set_filed_by("")
        self.clear_suspects()
        self.clear_case_files()
        self._case_id = None
        self._version = None


def main() -> None:
    """Preview the window with demo data."""
    app = QApplication(sys.argv)
    window = ReviewCaseRequest()

    window.clear()
    window.set_codename("Night Heron")
    window.set_incident_time(datetime(2026, 10, 19, 2, 15))
    window.set_filed_by("Ayesha Khan", "Fieldworker")
    window.add_suspect("Unknown Intruder", suspect_id=101)
    window.add_suspect("Marcus Hale", suspect_id=102)
    window.add_case_file("initial_report.pdf")
    window.add_case_file("cctv_footage_0215.mp4")
    window.set_case_identity(case_id=42, version=3)

    window.accept_case_requested.connect(
        lambda case_id, version: print(f"Accept: case_id={case_id}, version={version}")
    )
    window.back_requested.connect(lambda: print("Back"))
    window.decline_requested.connect(lambda: print("Decline"))

    window.show()
    sys.exit(app.exec())


if __name__ == "__main__":
    main()