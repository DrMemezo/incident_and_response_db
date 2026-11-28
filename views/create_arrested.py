import random
import sqlite3
import sys
from dataclasses import dataclass, field
from datetime import datetime
from typing import Iterable, List, Optional, Tuple

from PyQt6 import uic
from PyQt6.QtCore import QBuffer, QByteArray, QEvent, QIODevice, QObject, Qt, pyqtSignal
from PyQt6.QtGui import QImage, QPixmap
from PyQt6.QtWidgets import (
    QApplication,
    QDateTimeEdit,
    QFileDialog,
    QLabel,
    QLineEdit,
    QListWidget,
    QListWidgetItem,
    QMainWindow,
    QMessageBox,
    QPlainTextEdit,
    QPushButton,
    QSizePolicy,
    QSpinBox,
    QWidget,
)

from src.utils import UI_DIR
UI_FILE = UI_DIR / "create_arrested_v3.ui"

APP_NAME = "Asche Yiu Police Department"

# Role used to store each linked case's integer ID on its list item.
CASE_ID_ROLE = Qt.ItemDataRole.UserRole

# Uploaded photos are shrunk so their longest side is at most this many
# pixels before being stored. Keeps the SQLite BLOBs small.
MAX_PHOTO_SIDE = 800

IMAGE_FILTER = "Images (*.png *.jpg *.jpeg *.bmp *.gif *.webp)"


@dataclass
class ArrestData:
    """Everything entered in the window, ready to be saved.

    Both photos are PNG-encoded ``bytes``, so they can go straight into
    SQLite BLOB columns. The linked cases belong in a separate table, one row
    per case::

        cur = db.execute(
            "INSERT INTO arrests (name, ethnicity, arrest_time, height_cm,"
            " weight_kg, arrested_for, front_photo, side_photo)"
            " VALUES (?, ?, ?, ?, ?, ?, ?, ?)",
            (d.name, d.ethnicity, d.arrest_time.isoformat(), d.height_cm,
             d.weight_kg, d.arrested_for, d.front_photo, d.side_photo),
        )
        db.executemany(
            "INSERT INTO arrest_cases (arrest_id, case_id) VALUES (?, ?)",
            [(cur.lastrowid, case_id) for case_id in d.linked_case_ids],
        )
    """

    name: str
    ethnicity: str
    arrest_time: datetime
    height_cm: int
    weight_kg: int
    arrested_for: str
    front_photo: bytes
    side_photo: bytes
    linked_case_ids: List[int] = field(default_factory=list)
    linked_suspect_ids: List[int] = field(default_factory=list)


@dataclass
class _PhotoSlot:
    """One of the two photo areas (front / side) and what it currently shows."""

    label: QLabel
    placeholder: str  # the label's original text, e.g. "Front Shot"
    data: Optional[bytes] = None  # PNG bytes, or None if nothing uploaded
    pixmap: Optional[QPixmap] = None  # decoded ``data``, for drawing


class CreateArrested(QMainWindow):
    """Form for creating an arrest record.

    Every field is required; "Submit" lists whatever is missing instead of
    submitting. The time, height and weight boxes always hold a value, so
    only the text fields, the linked cases and both photos can be missing.

    Signals
    -------
    submit_requested(ArrestData)
        Submit pressed with a complete form; carries every value entered,
        including the photos and the linked case IDs.
    cancel_requested
        Cancel pressed; the owner should close this window.
    link_case_requested
        "Link Case" pressed; the owner should let the user pick a case and
        then call ``add_linked_case(case_id, codename)``.
    """

    edtName: QLineEdit
    edtEthnicity: QLineEdit
    dteArrest: QDateTimeEdit
    spnHeight: QSpinBox
    spnWeight: QSpinBox
    txtArrestedFor: QPlainTextEdit

    lstLinkedCases: QListWidget
    btnLinkCase: QPushButton

    lblFront: QLabel
    lblSide: QLabel
    btnUploadFront: QPushButton
    btnUploadSide: QPushButton

    btnCancel: QPushButton
    btnSubmit: QPushButton

    cancel_requested = pyqtSignal()
    submit_requested = pyqtSignal(object)  # ArrestData
    link_case_requested = pyqtSignal()

    def __init__(self, parent: Optional[QWidget] = None) -> None:
        super().__init__(parent)

        # Create all widgets from the .ui file and attach them to ``self``.
        uic.loadUi(UI_FILE, self)  # type: ignore

        self.setWindowTitle("Asche Yiu Police Department - Arrest Details")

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

        self._connect_signals()

    def _connect_signals(self) -> None:
        """Wire button clicks to their handlers."""
        self.btnCancel.clicked.connect(self.cancel_requested)
        self.btnLinkCase.clicked.connect(self.link_case_requested)
        self.btnUploadFront.clicked.connect(lambda: self._on_upload(self._front))
        self.btnUploadSide.clicked.connect(lambda: self._on_upload(self._side))
        self.btnSubmit.clicked.connect(self._on_submit)

    # ------------------------------------------------------------------
    # Linked cases
    # ------------------------------------------------------------------

    def add_linked_case(self, case_id: int, codename: str) -> None:
        """Add one case to the list, shown as ``<id> : <codename>``.

        A case that is already linked is ignored.
        """
        if case_id in self.linked_case_ids():
            return
        item = QListWidgetItem(f"{case_id} : {codename}")
        item.setData(CASE_ID_ROLE, case_id)
        self.lstLinkedCases.addItem(item)

    def set_linked_cases(self, cases: Iterable[Tuple[int, str]]) -> None:
        """Replace the list with ``(case_id, codename)`` pairs."""
        self.lstLinkedCases.clear()
        for case_id, codename in cases:
            self.add_linked_case(case_id, codename)

    def linked_case_ids(self) -> List[int]:
        """The ID of every case in the list, in display order."""
        return [
            self.lstLinkedCases.item(i).data(CASE_ID_ROLE)  # type: ignore
            for i in range(self.lstLinkedCases.count())
        ]

    # ------------------------------------------------------------------
    # Photos
    # ------------------------------------------------------------------

    def set_front_photo(self, data: Optional[bytes]) -> bool:
        """Show the front photo from raw image bytes; ``None`` clears it.

        Returns False (and leaves the current photo untouched) if the bytes
        aren't a readable image.
        """
        return self._set_photo(self._front, data)

    def set_side_photo(self, data: Optional[bytes]) -> bool:
        """Show the side photo from raw image bytes; ``None`` clears it.

        Returns False (and leaves the current photo untouched) if the bytes
        aren't a readable image.
        """
        return self._set_photo(self._side, data)

    def _set_photo(self, slot: _PhotoSlot, data: Optional[bytes]) -> bool:
        """Store ``data`` in ``slot`` and draw it (or restore the placeholder)."""
        if not data:
            slot.data = None
            slot.pixmap = None
            slot.label.clear()
            slot.label.setText(slot.placeholder)
            return True

        pixmap = QPixmap()
        if not pixmap.loadFromData(data):
            return False

        slot.data = bytes(data)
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

    @staticmethod
    def _encode_photo(path: str) -> Optional[bytes]:
        """Load an image file, shrink it if large, return PNG bytes.

        Re-encoding means whatever format the user picked (jpg, webp, ...)
        is stored uniformly, and big camera photos don't bloat the DB.
        Returns None if the file isn't a readable image.
        """
        image = QImage(path)
        if image.isNull():
            return None

        if max(image.width(), image.height()) > MAX_PHOTO_SIDE:
            image = image.scaled(
                MAX_PHOTO_SIDE,
                MAX_PHOTO_SIDE,
                Qt.AspectRatioMode.KeepAspectRatio,
                Qt.TransformationMode.SmoothTransformation,
            )

        raw = QByteArray()
        buffer = QBuffer(raw)
        buffer.open(QIODevice.OpenModeFlag.WriteOnly)
        image.save(buffer, "PNG")
        buffer.close()
        return bytes(raw.data())

    def _on_upload(self, slot: _PhotoSlot) -> None:
        """Slot: let the user pick an image file for ``slot``."""
        path, _ = QFileDialog.getOpenFileName(
            self, "Select mugshot", "", IMAGE_FILTER
        )
        if not path:
            return  # dialog cancelled

        data = self._encode_photo(path)
        if data is None or not self._set_photo(slot, data):
            self.show_error("That file could not be read as an image.")

    # ------------------------------------------------------------------
    # Validation and submit
    # ------------------------------------------------------------------

    def show_error(self, message: str) -> None:
        """Show ``message`` to the user in a modal warning dialog."""
        QMessageBox.warning(self, APP_NAME, message)

    def _missing_fields(self) -> List[Tuple[str, QWidget]]:
        """Return a ``(label, widget to focus)`` pair for each empty required field."""
        missing: List[Tuple[str, QWidget]] = []

        if not self.edtName.text().strip():
            missing.append(("Name", self.edtName))
        if not self.edtEthnicity.text().strip():
            missing.append(("Ethnicity", self.edtEthnicity))
        if not self.txtArrestedFor.toPlainText().strip():
            missing.append(("Arrested for", self.txtArrestedFor))
        if self.lstLinkedCases.count() == 0:
            missing.append(("At least one linked case", self.btnLinkCase))
        if self._front.data is None:
            missing.append(("Front photo", self.btnUploadFront))
        if self._side.data is None:
            missing.append(("Side photo", self.btnUploadSide))

        return missing

    def _on_submit(self) -> None:
        """Slot: emit the form's data, or list what is still missing."""
        missing = self._missing_fields()
        if missing:
            bullets = "\n".join(f"• {label}" for label, _ in missing)
            self.show_error(f"Please complete the following required fields:\n{bullets}")
            missing[0][1].setFocus()
            return

        # _missing_fields() guarantees both photos exist.
        assert self._front.data is not None and self._side.data is not None
        self.submit_requested.emit(
            ArrestData(
                name=self.edtName.text().strip(),
                ethnicity=self.edtEthnicity.text().strip(),
                arrest_time=self.dteArrest.dateTime().toPyDateTime(),
                height_cm=self.spnHeight.value(),
                weight_kg=self.spnWeight.value(),
                arrested_for=self.txtArrestedFor.toPlainText().strip(),
                front_photo=self._front.data,
                side_photo=self._side.data,
                linked_case_ids=self.linked_case_ids(),
            )
        )


# ----------------------------------------------------------------------
# Demo (not part of the view)
# ----------------------------------------------------------------------

def _demo_save_to_sqlite(data: ArrestData) -> None:
    """Store ``data`` in an in-memory SQLite DB and read it back.

    Shows that the photos fit in BLOB columns and survive the round trip.
    """
    db = sqlite3.connect(":memory:")
    db.executescript(
        """
        CREATE TABLE arrests (
            id INTEGER PRIMARY KEY, name TEXT NOT NULL, ethnicity TEXT NOT NULL,
            arrest_time TEXT NOT NULL, height_cm INTEGER NOT NULL,
            weight_kg INTEGER NOT NULL, arrested_for TEXT NOT NULL,
            front_photo BLOB NOT NULL, side_photo BLOB NOT NULL);
        CREATE TABLE arrest_cases (
            arrest_id INTEGER NOT NULL REFERENCES arrests(id),
            case_id INTEGER NOT NULL);
        """
    )
    cur = db.execute(
        "INSERT INTO arrests (name, ethnicity, arrest_time, height_cm, weight_kg,"
        " arrested_for, front_photo, side_photo) VALUES (?, ?, ?, ?, ?, ?, ?, ?)",
        (data.name, data.ethnicity, data.arrest_time.isoformat(), data.height_cm,
         data.weight_kg, data.arrested_for, data.front_photo, data.side_photo),
    )
    db.executemany(
        "INSERT INTO arrest_cases (arrest_id, case_id) VALUES (?, ?)",
        [(cur.lastrowid, case_id) for case_id in data.linked_case_ids],
    )

    name, arrest_time, front, side = db.execute(
        "SELECT name, arrest_time, front_photo, side_photo FROM arrests"
    ).fetchone()
    case_ids = [row[0] for row in db.execute("SELECT case_id FROM arrest_cases")]

    front_ok = QPixmap()
    front_ok.loadFromData(front)
    print(f"Saved '{name}' ({arrest_time}), cases {case_ids}")
    print(f"  front photo: {len(front)} bytes, reloads as {front_ok.width()}x{front_ok.height()}")
    print(f"  side photo:  {len(side)} bytes")


def main() -> None:
    app = QApplication(sys.argv)
    window = CreateArrested()

    # Simulate the owner's side of the signals. "Link Case" adds a random
    # case; a real controller would let the user pick one from the database.
    def on_link_case() -> None:
        codename = random.choice(
            ["Night Heron", "Red Kestrel", "Blue Harbor", "Paper Lantern", "Rusty Anchor"]
        )
        window.add_linked_case(random.randint(1, 999), codename)

    window.link_case_requested.connect(on_link_case)
    window.link_case_requested.connect(lambda: print("Link case requested"))
    window.submit_requested.connect(_demo_save_to_sqlite)
    window.cancel_requested.connect(lambda: print("Cancel requested"))

    window.show()
    sys.exit(app.exec())


if __name__ == "__main__":
    main()
