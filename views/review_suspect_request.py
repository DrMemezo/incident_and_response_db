import sys
from dataclasses import dataclass
from typing import Optional, Sequence

from PyQt6 import uic
from PyQt6.QtCore import QBuffer, QByteArray, QEvent, QIODevice, QObject, QRectF, Qt, pyqtSignal
from PyQt6.QtGui import QColor, QImage, QPainter, QPixmap
from PyQt6.QtWidgets import (
    QApplication,
    QLabel,
    QListWidget,
    QListWidgetItem,
    QMainWindow,
    QPlainTextEdit,
    QPushButton,
    QSizePolicy,
    QWidget,
)

from src.utils import UI_DIR
UI_FILE = UI_DIR / "review_suspect_request.ui"

# Role used to store each ``SuspectRequest`` on its list item, so the details
# can be shown without a separate lookup table.
REQUEST_ROLE = Qt.ItemDataRole.UserRole

# Shown in the detail labels while no request is selected.
EMPTY_TEXT = "—"

# Colour of the placeholder image used when a request has no (valid) photo.
# This is the theme's border grey, so it blends into the dark UI.
PLACEHOLDER_GREY = QColor("#3a4552")


@dataclass(frozen=True)
class SuspectRequest:
    """A fieldworker's request to add a suspect, awaiting review.

    Attributes:
        suspect_id: ID of the suspect.
        codename: The suspect's codename.
        case_id: ID of the case the suspect would be linked to.
        case_name: Name of that case.
        requested_by: Who made the request, already formatted for display,
            e.g. ``"Ayesha Khan (Fieldworker)"``.
        description: Free-text description of the suspect.
        photo: Raw image bytes (e.g. a SQLite BLOB), or ``None`` if the
            request has no photo.
    """

    suspect_id: str
    codename: str
    case_id: int
    case_name: str
    requested_by: str
    description: str
    photo: Optional[bytes] = None


class ReviewSuspectRequest(QMainWindow):
    """View for reviewing pending suspect requests.

    The list on the left shows every pending request; selecting one fills
    the detail card on the right. The view holds the requests it was given
    (see :meth:`populate_requests`), so selecting is instant and the
    controller only has to supply data and react to the signals.

    Signals
    -------
    back_requested
        "Back" was clicked.
    accept_requested(SuspectRequest)
        "Accept Suspect" was clicked; carries the selected request.
    reject_requested(SuspectRequest)
        "Reject" was clicked; carries the selected request.

    After handling accept / reject, the controller should call
    :meth:`populate_requests` again with the updated list.
    """

    back_requested = pyqtSignal()
    accept_requested = pyqtSignal(object)  # SuspectRequest
    reject_requested = pyqtSignal(object)  # SuspectRequest

    lstSuspectRequests: QListWidget

    lblCodename: QLabel
    lblCase: QLabel
    lblRequestedBy: QLabel
    txtDescription: QPlainTextEdit
    lblPhoto: QLabel

    btnBack: QPushButton
    btnReject: QPushButton
    btnAccept: QPushButton

    def __init__(self, parent: Optional[QWidget] = None) -> None:
        super().__init__(parent)

        # Create all widgets from the .ui file and attach them to ``self``.
        uic.loadUi(UI_FILE, self)  # type: ignore

        self.setWindowTitle("Asche Yiu Police Department - Review Suspect Request")

        # The photo currently shown (``None`` = show the grey placeholder).
        self._photo: Optional[QPixmap] = None

        # Let the photo label shrink with the window instead of being forced
        # to the pixmap's size (otherwise a big photo would grow the window).
        self.lblPhoto.setSizePolicy(
            QSizePolicy.Policy.Ignored, QSizePolicy.Policy.Ignored
        )
        self.lblPhoto.setMinimumSize(1, 1)

        # Redraw the photo whenever the label's size changes (including the
        # first layout when the window is shown, and window resizes).
        self.lblPhoto.installEventFilter(self)

        # The .ui file contains placeholder content for the designer preview;
        # replace it with the empty state.
        self.clear_requests()

        self._connect_signals()

    def _connect_signals(self) -> None:
        """Wire widget events to the handler methods below."""
        self.lstSuspectRequests.currentItemChanged.connect(self._on_selection_changed)

        self.btnBack.clicked.connect(self.back_requested)
        self.btnAccept.clicked.connect(self._on_accept_clicked)
        self.btnReject.clicked.connect(self._on_reject_clicked)

    # ------------------------------------------------------------------
    # Public API
    # ------------------------------------------------------------------

    def clear_requests(self) -> None:
        """Remove every request from the list and reset the detail card."""
        self.lstSuspectRequests.clear()
        self._show_request(None)

    def populate_requests(self, requests: Sequence[SuspectRequest]) -> None:
        """Replace the list with ``requests``.

        If the request that was selected before is still present it stays
        selected; otherwise the first request is selected. With an empty
        sequence the detail card is reset.

        Args:
            requests: The pending requests, in the order they should appear.
        """
        previous = self.selected_request()
        self.clear_requests()

        row_to_select = 0
        for row, request in enumerate(requests):
            self._add_item(request)
            if previous is not None and request.suspect_id == previous.suspect_id:
                row_to_select = row

        if requests:
            # Triggers _on_selection_changed, which fills the detail card.
            self.lstSuspectRequests.setCurrentRow(row_to_select)

    def selected_request(self) -> Optional[SuspectRequest]:
        """Return the request currently selected in the list, if any."""
        item = self.lstSuspectRequests.currentItem()
        if item is None:
            return None
        return item.data(REQUEST_ROLE)

    # ------------------------------------------------------------------
    # Slots
    # ------------------------------------------------------------------

    def _on_selection_changed(
        self, current: Optional[QListWidgetItem], _previous: Optional[QListWidgetItem]
    ) -> None:
        """Slot: show the details of the newly selected request."""
        request = current.data(REQUEST_ROLE) if current is not None else None
        self._show_request(request)

    def _on_accept_clicked(self) -> None:
        """Slot: tell the controller the selected request was accepted."""
        request = self.selected_request()
        if request is not None:
            self.accept_requested.emit(request)

    def _on_reject_clicked(self) -> None:
        """Slot: tell the controller the selected request was rejected."""
        request = self.selected_request()
        if request is not None:
            self.reject_requested.emit(request)

    # ------------------------------------------------------------------
    # Internal helpers
    # ------------------------------------------------------------------

    def _add_item(self, request: SuspectRequest) -> None:
        """Append ``request`` to the list as a two-line item."""
        item = QListWidgetItem(f"{request.codename}\nCase {request.case_id:04d}")
        item.setData(REQUEST_ROLE, request)
        self.lstSuspectRequests.addItem(item)

    def _show_request(self, request: Optional[SuspectRequest]) -> None:
        """Fill the detail card from ``request``, or reset it if ``None``.

        Accept / Reject are only enabled while a request is shown.
        """
        if request is None:
            self.lblCodename.setText(EMPTY_TEXT)
            self.lblCase.setText(EMPTY_TEXT)
            self.lblRequestedBy.setText(EMPTY_TEXT)
            self.txtDescription.clear()
        else:
            self.lblCodename.setText(request.codename)
            self.lblCase.setText(f"{request.case_id:04d}  ·  {request.case_name}")
            self.lblRequestedBy.setText(request.requested_by)
            self.txtDescription.setPlainText(request.description)

        self.btnAccept.setEnabled(request is not None)
        self.btnReject.setEnabled(request is not None)

        self._set_photo(request.photo if request is not None else None)

    # ------------------------------------------------------------------
    # Photo handling
    # ------------------------------------------------------------------

    def _set_photo(self, data: Optional[bytes]) -> None:
        """Remember the photo to show; ``None`` or unreadable bytes mean
        "no photo", which is displayed as a grey placeholder."""
        pixmap = QPixmap()
        if data and pixmap.loadFromData(data):
            self._photo = pixmap
        else:
            self._photo = None
        self._refresh_photo()

    def _refresh_photo(self) -> None:
        """Draw the photo (or grey placeholder) to fill the photo label.

        Photos are scaled to fit the label without distorting them
        (aspect ratio is kept). The size is multiplied by the screen's
        device-pixel ratio so the image stays sharp on high-DPI displays.
        """
        ratio = self.devicePixelRatioF()
        target = self.lblPhoto.size() * ratio

        if self._photo is None:
            pixmap = QPixmap(target)
            pixmap.fill(PLACEHOLDER_GREY)
        else:
            pixmap = self._photo.scaled(
                target,
                Qt.AspectRatioMode.KeepAspectRatio,
                Qt.TransformationMode.SmoothTransformation,
            )

        pixmap.setDevicePixelRatio(ratio)
        self.lblPhoto.setPixmap(pixmap)

    def eventFilter(self, watched: QObject, event: QEvent) -> bool:  # noqa: N802 (Qt naming)
        """Re-scale the photo whenever ``lblPhoto`` is resized."""
        if watched is self.lblPhoto and event.type() == QEvent.Type.Resize:
            self._refresh_photo()
        return super().eventFilter(watched, event)


def _demo_photo(width: int, height: int, colour: str) -> bytes:
    """A PNG with a white circle on a flat background, for the demo.

    The circle makes any stretching or cropping easy to spot.
    """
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


def main() -> None:
    app = QApplication(sys.argv)
    window = ReviewSuspectRequest()

    # Demo data: a portrait photo, a landscape photo and a request without
    # any photo (which shows the grey placeholder).
    window.populate_requests([
        SuspectRequest(
            "0001", "Red Cap", 5, "Blue Harbor", "Ayesha Khan (Fieldworker)",
            "Seen on dock 3 CCTV wearing a red cap. Unidentified male, mid 30s.",
            _demo_photo(300, 400, "#8a3b3b"),
        ),
        SuspectRequest(
            "0002", "Night Janitor", 9, "Gilded Cage", "Omar Siddiqui (Fieldworker)",
            "Works the night shift at the warehouse. Has keys to every door.",
        ),
        SuspectRequest(
            "0003", "The Magpie", 5, "Blue Harbor", "Ayesha Khan (Fieldworker)",
            "Collects shiny things. Last seen near the harbour.",
            _demo_photo(400, 250, "#3b6a8a"),
        ),
    ])

    window.accept_requested.connect(lambda r: print("Accept:", r.suspect_id, r.codename))
    window.reject_requested.connect(lambda r: print("Reject:", r.suspect_id, r.codename))
    window.back_requested.connect(lambda: print("Back requested"))

    window.show()
    sys.exit(app.exec())


if __name__ == "__main__":
    main()
