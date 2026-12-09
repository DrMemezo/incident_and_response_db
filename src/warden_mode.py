from PyQt6.QtWidgets import QStackedWidget

from src.mode_base import Mode

from views.dashboard_warden import WardenDashboardWindow
from views.create_arrested import CreateArrested
from views.manage_arrested import ManageArrested
from views.arrest_details import ArrestDetails


class WardenMode(Mode):

    def __init__(self, stack: QStackedWidget, name: str, s_id: int):
        super().__init__(stack)
        self.name = name
        self.id = s_id

    def start(self):
        self.dashboard_view: WardenDashboardWindow = self.add_view(WardenDashboardWindow()) # type:ignore
        self.dashboard_view.set_staff_id(self.id)
        self.dashboard_view.set_staff_name(self.name)
        self.dashboard_view.set_arrests_filed(0)  #count the arrests this warden filed

        self.create_arrested_view: CreateArrested = self.add_view(CreateArrested()) # type:ignore
        self.manage_arrested_view: ManageArrested = self.add_view(ManageArrested()) # type:ignore
        self.arrest_details_view: ArrestDetails = self.add_view(ArrestDetails()) # type:ignore

        self._connect_slots()

        self._to_dash()

    def _connect_slots(self):
        # Dashboard buttons
        self.dashboard_view.create_arrest_requested.connect(self._to_create_arrested)
        self.dashboard_view.manage_arrested_requested.connect(self._to_manage_arrested)
        self.dashboard_view.logout_requested.connect(lambda: self.finished.emit(None))

        # Create arrested
        self.create_arrested_view.cancel_requested.connect(self._to_dash)
        self.create_arrested_view.submit_requested.connect(self._save_arrest)

        # Manage arrested and arrest details
        self.manage_arrested_view.back_requested.connect(self._to_dash)
        self.manage_arrested_view.view_details_requested.connect(self._to_arrest_details)
        self.arrest_details_view.back_requested.connect(self._to_manage_arrested)

    def _to_dash(self):
        self.show(self.dashboard_view)

    def _to_create_arrested(self):
        self.show(self.create_arrested_view)

    def _save_arrest(self, data):
        #Save the arrest to the database
        self._to_dash()

    def _to_manage_arrested(self):
        #Fill the list from the database
        self.show(self.manage_arrested_view)

    def _to_arrest_details(self, summary):
        #Fill the details from the selected arrest
        self.show(self.arrest_details_view)