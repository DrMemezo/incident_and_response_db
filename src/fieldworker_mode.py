import datetime as dt

from PyQt6.QtWidgets import QStackedWidget

from src.mode_base import Mode

from views.dashboard_FW import FieldworkerDashboardWindow
from views.view_cases import ViewCases
from views.case_details import CaseDetails
from views.create_suspect import CreateSuspect
from views.case_requests import FWCaseRequests
from views.edit_case import CaseEdit, CaseMode
from src.database.case_requests import submit_new_case, submit_case_change
from PyQt6.QtWidgets import QMessageBox
import sqlite3


class FieldworkerMode(Mode):

    def __init__(self, stack: QStackedWidget, name: str, s_id: int):
        super().__init__(stack)
        self.name = name
        self.id = s_id

    def start(self):
        self.dashboard_view: FieldworkerDashboardWindow = self.add_view(FieldworkerDashboardWindow()) # type:ignore
        self.dashboard_view.set_staff_id(self.id)
        self.dashboard_view.set_staff_name(self.name)
        self.dashboard_view.set_open_requests(0)  # TODO: count this staff member's open requests

        self.view_cases_view: ViewCases = self.add_view(ViewCases()) # type:ignore
        self.case_details_view: CaseDetails = self.add_view(CaseDetails()) # type:ignore
        self.create_suspect_view: CreateSuspect = self.add_view(CreateSuspect()) # type:ignore
        self.case_requests_view: FWCaseRequests = self.add_view(FWCaseRequests()) # type:ignore
        self.edit_case_view: CaseEdit = self.add_view(CaseEdit()) # type:ignore

        self.case_return = self._to_dash

        self._connect_slots()

        self._to_dash()

    def _connect_slots(self):
        # Dashboard buttons
        self.dashboard_view.view_cases_requested.connect(self._to_view_cases)
        self.dashboard_view.rqst_open_case_requested.connect(self._to_request_open_case)
        self.dashboard_view.rqst_create_suspect_requested.connect(self._to_create_suspect)
        self.dashboard_view.view_requests_requested.connect(self._to_case_requests)
        self.dashboard_view.logout_requested.connect(lambda: self.finished.emit(None))

        # View cases and case details
        self.view_cases_view.back_requested.connect(self._to_dash)
        self.view_cases_view.see_case_details_requested.connect(self._to_view_case_details)
        self.view_cases_view.edit_case_requested.connect(self._to_edit_case)
        self.case_details_view.back_requested.connect(lambda: self.case_return())

        # Open or edit a case
        self.edit_case_view.cancel_requested.connect(lambda: self.case_return())
        self.edit_case_view.submit_requested.connect(self._save_case)

        # Create suspect
        self.create_suspect_view.cancel_requested.connect(self._to_dash)
        self.create_suspect_view.submit_requested.connect(self._save_suspect)

        # Own requests
        self.case_requests_view.back_requested.connect(self._to_dash)

    def _to_dash(self):
        self.show(self.dashboard_view)

    def _to_view_cases(self):
        self.view_cases_view.set_cases([])  # TODO: pass the real case rows from the database
        self.show(self.view_cases_view)

    def _to_view_case_details(self, case):
        self.case_return = self._to_view_cases
        self.case_details_view.clear_case()  # TODO: fill with the selected case
        self.case_details_view.set_editable(False)
        self.show(self.case_details_view)

    def _to_request_open_case(self):
        # Requesting to open a case uses the edit screen in Open mode.
        # TODO: Submit this as a request for the chief to review
        self.case_return = self._to_dash
        self.edit_case_view.set_mode(CaseMode.OPEN)
        self.edit_case_view.set_case_info("", "", dt.datetime.now())
        self.edit_case_view.set_case_files([])
        self.edit_case_view.set_version_info(None)
        self.show(self.edit_case_view)

    def _to_edit_case(self, case):
        # Editing an existing case uses the edit screen in Edit mode.
        self.case_return = self._to_view_cases
        self.edit_case_view.set_mode(CaseMode.EDIT)
        # TODO: fill codename, time, files and version from the selected case
        self.show(self.edit_case_view)

    def _save_case(self, data):
        # Saved as a draft for the chief to accept or decline.
        files = [str(f) for f in data.case_files]
        try:
            if data.case_id in ("", 0, None):
                submit_new_case(data.codename, data.time_of_incident, self.id,
                                data.change_summary, files)
            else:
                submit_case_change(data.case_id, 1,  # TODO: use the case's real major version
                                   data.codename, data.time_of_incident, self.id,
                                   data.change_summary, files)
        except sqlite3.IntegrityError:
            QMessageBox.warning(self.edit_case_view, "Case", "A case with this codename already exists.")
            return
        self._to_dash()

    def _to_create_suspect(self):
        self.create_suspect_view.clear_form()
        self.show(self.create_suspect_view)

    def _save_suspect(self, data):
        # TODO: Submit this suspect as a request for the chief to review
        self._to_dash()

    def _to_case_requests(self):
        # TODO: Fill the list with this staff member's requests
        self.show(self.case_requests_view)
