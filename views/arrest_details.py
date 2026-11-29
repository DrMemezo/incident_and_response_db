import random
import sqlite3
import sys
from dataclasses import dataclass
from datetime import datetime
from typing import Optional, Sequence

from PyQt6 import uic
from PyQt6.QtCore import QBuffer, QByteArray, QEvent, QIODevice, QObject, QRectF, Qt, pyqtSignal
from PyQt6.QtGui import QColor, QImage, QPainter, QPixmap
from PyQt6.QtWidgets import (
    QApplication,
    QLabel,
    QMainWindow,
    QPushButton,
    QSizePolicy,
    QTableWidget,
    QTableWidgetItem,
    QWidget,
)

from src.utils import UI_DIR
UI_FILE = UI_DIR / "arrest_details.ui"

# Column indices of ``tblLinkedCases`` (must match the column order in the .ui file).
CASE_ID_COL = 0
CODENAME_COL = 1
SUSPECT_COL = 2
STATUS_COL = 3

# Shown in the detail labels while nothing has been set.
EMPTY_TEXT = "—"

# How the time of arrest is displayed, e.g. "17/10/2026 23:05".
TIME_FORMAT = "%d/%m/%Y %H:%M"

# Foreground colour of the "Case status" cell, from the app's dark / gold
# theme. Statuses not listed here use ``DEFAULT_STATUS_COLOR``.
STATUS_COLORS = {
    "Ongoing": QColor(127, 176, 140),  # green
    "Closed": QColor(139, 148, 163),   # muted grey
}
DEFAULT_STATUS_COLOR = QColor(139, 148, 163)


@dataclass()
class LinkedCase:
    """A single row of the linked cases table.

    Attributes:
        case_id: Unique identifier of the case.
        codename: The case's codename.
        suspect: Name of the suspect the arrest is linked to in that case.
        status: Human-readable case status, e.g. ``"Ongoing"`` or ``"Closed"``.
    """

    case_id: int
    codename: str
    suspect: str
    status: str


@dataclass
class _PhotoSlot:
    """One of the two photo areas (front / side) and what it currently shows."""

    label: QLabel
    placeholder: str  # the label's original text, e.g. "Front profile"
    pixmap: Optional[QPixmap] = None  # decoded photo, or None if there is none


class ArrestDetails(QMainWindow):
    """Read-only view of one arrest record.

    The view only displays data: a controller loads the record (for example
    from SQLite) and fills the view through the ``set_*`` methods and
    :meth:`populate_linked_cases`.

    Signals
    -------
    back_requested
        "Back" was clicked.
    link_case_requested
        "Link Another Case" was clicked; the controller should let the user
        pick a case and then call :meth:`add_linked_case`.
    """

    back_requested = pyqtSignal()
    link_case_requested = pyqtSignal()

    lblArrestId: QLabel
    lblFiledBy: QLabel

    lblName: QLabel
    lblEthnicity: QLabel
    lblHeight: QLabel
    lblWeight: QLabel
    lblArrestTime: QLabel

    lblFront: QLabel
    lblSide: QLabel

    tblLinkedCases: QTableWidget

    btnBack: QPushButton
    btnLinkCase: QPushButton

    def __init__(self, parent: Optional[QWidget] = None) -> None:
        super().__init__(parent)

        # Create all widgets from the .ui file and attach them to ``self``.
        uic.loadUi(UI_FILE, self)  # type: ignore

        self.setWindowTitle("Asche Yiu Police Department - Arrest Record")

        self._front = _PhotoSlot(self.lblFront, self.lblFront.text())
        self._side = _PhotoSlot(self.lblSide, self.lblSide.text())

        for slot in (self._front, self._side):
            # Let the label shrink with the window instead of being forced to
            # the pixmap's size (otherwise a big photo would grow the window).
            slot.label.setSizePolicy(
                QSizePolicy.Policy.Ignored, QSizePolicy.Policy.Ignored
            )
            slot.label.setMinimumSize(1, 1)
            # Redraw the photo whenever its label changes size.
            slot.label.installEventFilter(self)

        # The .ui file contains placeholder text and rows for the designer
        # preview; replace them with the empty state.
        self._reset()

        self._connect_signals()

    def _connect_signals(self) -> None:
        """Wire button clicks to the signals above."""
        self.btnBack.clicked.connect(self.back_requested)
        self.btnLinkCase.clicked.connect(self.link_case_requested)

    def _reset(self) -> None:
        """Show the empty state: no text, no photos, no linked cases."""
        self.lblArrestId.setText(EMPTY_TEXT)
        self.lblFiledBy.setText("")
        for label in (
            self.lblName,
            self.lblEthnicity,
            self.lblHeight,
            self.lblWeight,
            self.lblArrestTime,
        ):
            label.setText(EMPTY_TEXT)
        self.set_front_photo(None)
        self.set_side_photo(None)
        self.clear_linked_cases()

    # ------------------------------------------------------------------
    # Header
    # ------------------------------------------------------------------

    def set_arrest_id(self, arrest_id: int) -> None:
        """Show the arrest's ID in the gold badge, e.g. ``14`` -> ``A-0014``."""
        self.lblArrestId.setText(f"A-{arrest_id:04d}")

    def set_filed_by(self, filed_by: str) -> None:
        """Show who filed the record, e.g. ``"Warden Tariq Baig"``."""
        self.lblFiledBy.setText(f"Filed by {filed_by}")

    # ------------------------------------------------------------------
    # Details card
    # ------------------------------------------------------------------

    def set_name(self, name: str) -> None:
        """Show the arrested person's name."""
        self.lblName.setText(name)

    def set_ethnicity(self, ethnicity: str) -> None:
        """Show the arrested person's ethnicity."""
        self.lblEthnicity.setText(ethnicity)

    def set_height(self, height_cm: int) -> None:
        """Show the height, e.g. ``182`` -> ``182 cm``."""
        self.lblHeight.setText(f"{height_cm} cm")

    def set_weight(self, weight_kg: int) -> None:
        """Show the weight, e.g. ``84`` -> ``84 kg``."""
        self.lblWeight.setText(f"{weight_kg} kg")

    def set_arrest_time(self, arrest_time: datetime) -> None:
        """Show the time of arrest, e.g. ``17/10/2026 23:05``.

        If the time is stored in SQLite as an ISO string (as written by
        ``create_arrested.py``), convert it first with
        ``datetime.fromisoformat(text)``.
        """
        self.lblArrestTime.setText(arrest_time.strftime(TIME_FORMAT))

    # ------------------------------------------------------------------
    # Mugshots
    # ------------------------------------------------------------------

    def set_front_photo(self, data: Optional[bytes]) -> bool:
        """Show the front mugshot from raw image bytes; ``None`` clears it.

        ``data`` is exactly what the SQLite BLOB column holds (the PNG bytes
        produced by ``create_arrested.py``); any bytes-like object works.
        Returns False (and leaves the current photo untouched) if the bytes
        aren't a readable image.
        """
        return self._set_photo(self._front, data)

    def set_side_photo(self, data: Optional[bytes]) -> bool:
        """Show the side mugshot from raw image bytes; ``None`` clears it.

        See :meth:`set_front_photo` for the accepted data.
        """
        return self._set_photo(self._side, data)

    def _set_photo(self, slot: _PhotoSlot, data: Optional[bytes]) -> bool:
        """Decode ``data`` into ``slot`` and draw it (or restore the placeholder)."""
        if not data:
            slot.pixmap = None
            slot.label.clear()
            slot.label.setText(slot.placeholder)
            return True

        pixmap = QPixmap()
        if not pixmap.loadFromData(bytes(data)):
            return False

        slot.pixmap = pixmap
        self._refresh_photo(slot)
        return True

    def _refresh_photo(self, slot: _PhotoSlot) -> None:
        """Scale the slot's photo to fit its label, keeping the aspect ratio.

        The size is multiplied by the screen's device-pixel ratio so the image
        stays sharp on high-DPI displays.
        """
        if slot.pixmap is None:
            return

        ratio = self.devicePixelRatioF()
        scaled = slot.pixmap.scaled(
            slot.label.size() * ratio,
            Qt.AspectRatioMode.KeepAspectRatio,
            Qt.TransformationMode.SmoothTransformation,
        )
        scaled.setDevicePixelRatio(ratio)
        slot.label.setPixmap(scaled)

    def eventFilter(self, watched: QObject, event: QEvent) -> bool:  # noqa: N802 (Qt naming)
        """Re-scale a photo whenever its label is resized."""
        if event.type() == QEvent.Type.Resize:
            for slot in (self._front, self._side):
                if watched is slot.label:
                    self._refresh_photo(slot)
        return super().eventFilter(watched, event)

    # ------------------------------------------------------------------
    # Linked cases table
    # ------------------------------------------------------------------

    def clear_linked_cases(self) -> None:
        """Remove every row from the linked cases table.

        Only the rows are removed; the column headers defined in the .ui
        file are kept.
        """
        self.tblLinkedCases.setRowCount(0)

    def populate_linked_cases(self, cases: Sequence[LinkedCase]) -> None:
        """Replace the table contents with ``cases``.

        Args:
            cases: The linked cases, in the order they should appear
                (top to bottom).
        """
        self.clear_linked_cases()
        for case in cases:
            self.add_linked_case(case)

    def add_linked_case(self, case: LinkedCase) -> None:
        """Append one row to the end of the linked cases table.

        The status cell is coloured according to :data:`STATUS_COLORS`.
        """
        row = self.tblLinkedCases.rowCount()
        self.tblLinkedCases.insertRow(row)

        self.tblLinkedCases.setItem(row, CASE_ID_COL, QTableWidgetItem(f"{case.case_id:04d}"))
        self.tblLinkedCases.setItem(row, CODENAME_COL, QTableWidgetItem(case.codename))
        self.tblLinkedCases.setItem(row, SUSPECT_COL, QTableWidgetItem(case.suspect))

        status_item = QTableWidgetItem(case.status)
        status_item.setForeground(STATUS_COLORS.get(case.status, DEFAULT_STATUS_COLOR))
        self.tblLinkedCases.setItem(row, STATUS_COL, status_item)


# ----------------------------------------------------------------------
# Demo (not part of the view)
# ----------------------------------------------------------------------

def _demo_photo(width: int, height: int, colour: str) -> bytes:
    """A PNG with a white circle on a flat background, for the demo."""
    image = QImage(width, height, QImage.Format.Format_RGB32)
    image.fill(QColor(colour))

    painter = QPainter(image)
    painter.setRenderHint(QPainter.RenderHint.Antialiasing)
    painter.setBrush(QColor("white"))
    painter.setPen(Qt.PenStyle.NoPen)
    diameter = min(width, height) * 0.6
    painter.drawEllipse(
        QRectF((width - diameter) / 2, (height - diameter) / 2, diameter, diameter)
    )
    painter.end()

    raw = QByteArray()
    buffer = QBuffer(raw)
    buffer.open(QIODevice.OpenModeFlag.WriteOnly)
    image.save(buffer, "PNG")
    buffer.close()
    return bytes(raw.data())


def _demo_photos_from_sqlite() -> tuple[bytes, bytes]:
    """Store two photos in a SQLite BLOB column and read them back.

    This is the same round trip the real app does: the bytes that come out
    of the database are passed straight to ``set_front_photo`` /
    ``set_side_photo``.
    """
    db = sqlite3.connect(":memory:")
    db.execute("CREATE TABLE arrests (front_photo BLOB, side_photo BLOB)")
    db.execute(
        "INSERT INTO arrests VALUES (?, ?)",
        (_demo_photo(300, 400, "#8a3b3b"), _demo_photo(400, 400, "#3b6a8a")),
    )
    return db.execute("SELECT front_photo, side_photo FROM arrests").fetchone()


def main() -> None:
    app = QApplication(sys.argv)
    window = ArrestDetails()

    front, side = _demo_photos_from_sqlite()

    window.set_arrest_id(14)
    window.set_filed_by("Warden Tariq Baig")
    window.set_name("Marcus Dell")
    window.set_ethnicity("Caucasian")
    window.set_height(182)
    window.set_weight(84)
    window.set_arrest_time(datetime(2026, 10, 17, 23, 5))
    window.set_front_photo(front)
    window.set_side_photo(side)
    window.populate_linked_cases([
        LinkedCase(5, "Blue Harbor", "Dock Worker X", "Ongoing"),
        LinkedCase(3, "Glass Orchid", "Dock Worker X", "Closed"),
    ])

    # Simulate the controller's side of the signals. "Link Another Case"
    # adds a random case; a real controller would let the user pick one.
    def on_link_case() -> None:
        window.add_linked_case(
            LinkedCase(
                random.randint(1, 999),
                random.choice(["Night Heron", "Red Kestrel", "Paper Lantern", "Silent Pier"]),
                "Dock Worker X",
                random.choice(["Ongoing", "Closed"]),
            )
        )

    window.link_case_requested.connect(on_link_case)
    window.back_requested.connect(lambda: print("Back requested"))

    window.show()
    sys.exit(app.exec())


if __name__ == "__main__":
    main()
