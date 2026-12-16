import sys
from dataclasses import dataclass, field
from typing import Iterable, List, Optional, Tuple

from PyQt6 import uic
from PyQt6.QtCore import QBuffer, QByteArray, QIODevice, Qt, pyqtSignal
from PyQt6.QtGui import QColor, QImage, QPixmap
from PyQt6.QtWidgets import (
    QApplication,
    QCheckBox,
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
    QWidget,
)

from src.utils import UI_DIR

UI_FILE = UI_DIR / "create_suspect_v2.ui"

APP_NAME = "Asche Yiu Police Department"

# Role used to store each linked case's integer ID on its list item.
CASE_ID_ROLE = Qt.ItemDataRole.UserRole

# Uploaded photos are shrunk so their longest side is at most this many
# pixels before being stored. Keeps the SQLite BLOB small.
MAX_PHOTO_SIDE = 800

IMAGE_FILTER = "Images (*.png *.jpg *.jpeg *.bmp *.gif *.webp)"


@dataclass
class SuspectData:
    """Everything entered in the window, ready to be saved.

    ``photo`` is PNG-encoded ``bytes`` (or ``None``), so it can go straight
    into a SQLite BLOB column::

        cur.execute(
            "INSERT INTO suspects (codename, guilty, unapprehendable,"
            " description, photo) VALUES (?, ?, ?, ?, ?)",
            (d.codename, d.guilty, d.unapprehendable, d.description, d.photo),
        )
    """

    codename: str
    guilty: bool
    unapprehendable: bool
    description: str
    photo: Optional[bytes]
    linked_case_ids: List[int] = field(default_factory=list)


class CreateSuspect(QMainWindow):
    """Form for creating a suspect.

    Signals
    -------
    submit_requested(SuspectData)
        Submit pressed; carries every value entered in the window.
    cancel_requested
        Cancel pressed; the owner should close this window.
    link_case_requested
        "Link Case" pressed; the owner should let the user pick a case and
        then call ``add_linked_case(case_id, codename)``.
    """

    edtCodename: QLineEdit
    lstLinkedCases: QListWidget
    btnLinkCase: QPushButton

    chkGuilty: QCheckBox
    chkUnapprehendable: QCheckBox
    txtDescription: QPlainTextEdit

    lblPhoto: QLabel  # Label for showing the photo
    btnUploadImage: QPushButton

    btnCancel: QPushButton
    btnSubmit: QPushButton

    cancel_requested = pyqtSignal()
    submit_requested = pyqtSignal(object)  # SuspectData
    link_case_requested = pyqtSignal()

    def __init__(self, parent: Optional[QWidget] = None) -> None:
        super().__init__(parent)

        uic.loadUi(UI_FILE, self)  # type: ignore

        self._photo: Optional[bytes] = None
        self._photo_pixmap: Optional[QPixmap] = None

        # Let the label shrink with the window instead of being forced to
        # the pixmap's size (otherwise a big photo would grow the window).
        self.lblPhoto.setSizePolicy(
            QSizePolicy.Policy.Ignored, QSizePolicy.Policy.Ignored
        )
        self.lblPhoto.setMinimumSize(1, 1)

        self._connect_signals()

    def _connect_signals(self) -> None:
        """Wire button clicks to their handlers."""
        self.btnCancel.clicked.connect(self.cancel_requested)
        self.btnLinkCase.clicked.connect(self.link_case_requested)
        self.btnUploadImage.clicked.connect(self._on_upload_image)
        self.btnSubmit.clicked.connect(self._on_submit)

    def clear_form(self) -> None:
        """Empty every field. Used when the form opens, so no sample data shows."""
        self.set_codename("")
        self.set_guilty(False)
        self.set_unapprehendable(False)
        self.set_description("")
        self.set_photo(None)
        self.set_linked_cases([])

    def set_codename(self, codename: str) -> None:
        self.edtCodename.setText(codename)

    def set_guilty(self, guilty: bool) -> None:
        self.chkGuilty.setChecked(guilty)

    def set_unapprehendable(self, unapprehendable: bool) -> None:
        self.chkUnapprehendable.setChecked(unapprehendable)

    def set_description(self, description: str) -> None:
        self.txtDescription.setPlainText(description)

    def set_photo(self, data: Optional[bytes]) -> bool:
        """Show a photo from raw image bytes (e.g. a SQLite BLOB).

        Pass ``None`` to clear it. Returns False (and leaves the current
        photo untouched) if the bytes aren't a readable image.
        """
        if not data:
            self._photo = None
            self._photo_pixmap = None
            self.lblPhoto.clear()
            self.lblPhoto.setText("No image")
            return True

        pixmap = QPixmap()
        if not pixmap.loadFromData(data):
            return False

        self._photo = bytes(data)
        self._photo_pixmap = pixmap
        self._refresh_photo_label()
        return True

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
            self.lstLinkedCases.item(i).data(CASE_ID_ROLE) #type:ignore
            for i in range(self.lstLinkedCases.count())
        ]

    # ------------------------------------------------------------------
    # Reading the form
    # ------------------------------------------------------------------
    def get_data(self) -> SuspectData:
        return SuspectData(
            codename=self.edtCodename.text().strip(),
            guilty=self.chkGuilty.isChecked(),
            unapprehendable=self.chkUnapprehendable.isChecked(),
            description=self.txtDescription.toPlainText().strip(),
            photo=self._photo,
            linked_case_ids=self.linked_case_ids(),
        )

    # ------------------------------------------------------------------
    # Photo handling
    # ------------------------------------------------------------------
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

    def _on_upload_image(self) -> None:
        path, _ = QFileDialog.getOpenFileName(
            self, "Select suspect image", "", IMAGE_FILTER
        )
        if not path:
            return  # dialog cancelled

        data = self._encode_photo(path)
        if data is None or not self.set_photo(data):
            QMessageBox.warning(
                self, APP_NAME, "That file could not be read as an image."
            )

    def _refresh_photo_label(self) -> None:
        """Scale the stored pixmap to fit the label, keeping aspect ratio."""
        if self._photo_pixmap is None:
            return
        self.lblPhoto.setPixmap(
            self._photo_pixmap.scaled(
                self.lblPhoto.size(),
                Qt.AspectRatioMode.KeepAspectRatio,
                Qt.TransformationMode.SmoothTransformation,
            )
        )

    def resizeEvent(self, event) -> None:  # noqa: N802 (Qt naming)
        super().resizeEvent(event)
        self._refresh_photo_label()

    # ------------------------------------------------------------------
    # Submit
    # ------------------------------------------------------------------
    def _on_submit(self) -> None:
        if not self.edtCodename.text().strip():
            QMessageBox.warning(self, APP_NAME, "Please enter a codename.")
            self.edtCodename.setFocus()
            return
        self.submit_requested.emit(self.get_data())


def _demo_photo() -> bytes:
    """A flat-colour placeholder image, PNG-encoded."""
    image = QImage(300, 400, QImage.Format.Format_RGB32)
    image.fill(QColor("#3a4552"))
    raw = QByteArray()
    buffer = QBuffer(raw)
    buffer.open(QIODevice.OpenModeFlag.WriteOnly)
    image.save(buffer, "PNG")
    buffer.close()
    return bytes(raw.data())


def main() -> None:
    """Preview the window with demo data."""
    app = QApplication(sys.argv)
    window = CreateSuspect()

    window.set_codename("The Magpie")
    window.set_guilty(False)
    window.set_unapprehendable(True)
    window.set_description("Male, mid-30s, 180cm. Last seen near the harbour.")
    window.set_photo(_demo_photo())
    window.set_linked_cases([(101, "Harbour Heist"), (117, "Gilded Cage")])

    # Simulate the owner's side of the signals.
    window.link_case_requested.connect(
        lambda: print("Link Case Requested")
    )
    window.submit_requested.connect(lambda data: print(data))
    window.cancel_requested.connect(lambda: print("Cancel Requested"))

    window.show()
    sys.exit(app.exec())


if __name__ == "__main__":
    main()