import datetime as dt

from PyQt6.QtWidgets import QStackedWidget

from src.mode_base import Mode
from PyQt6.QtCore import pyqtSignal

from views.dashboard_chief import ChiefDashboardWindow
from views.appoint import AppointWindow
from views.view_cases import ViewCases
from views.case_details import CaseDetails
from views.create_suspect import CreateSuspect
from views.requests_inbox import RequestsInbox
from views.review_case_requests import ReviewCaseRequest
from views.assign_case import AssignCase
from views.resolve_case import ResolveCase
from views.edit_case import CaseEdit, CaseMode

from src.database.chiefFunc import *
from datetime import datetime

class ChiefMode(Mode):

    def __init__(self, stack: QStackedWidget, name:str, s_id:int):
        super().__init__(stack)
        self.name = name 
        self.id = s_id
    
    def start(self):
        self.dashboard_view : ChiefDashboardWindow = self.add_view(ChiefDashboardWindow()) # type:ignore
        self.dashboard_view.set_staff_id(self.id)
        self.dashboard_view.set_staff_name(self.name)
        self._update_dash()

        self.appoint_view : AppointWindow = self.add_view(AppointWindow()) # type:ignore
        self.view_cases_view : ViewCases = self.add_view(ViewCases()) # type:ignore
        self.case_details_view : CaseDetails = self.add_view(CaseDetails()) # type:ignore
        self.create_suspect_view : CreateSuspect = self.add_view(CreateSuspect()) # type:ignore
        self.requests_inbox_view : RequestsInbox = self.add_view(RequestsInbox()) # type:ignore
        self.review_case_request_view : ReviewCaseRequest = self.add_view(ReviewCaseRequest()) # type:ignore
        self.assign_case_view : AssignCase = self.add_view(AssignCase()) # type:ignore
        self.resolve_case_view : ResolveCase = self.add_view(ResolveCase()) # type:ignore
        self.edit_case_view : CaseEdit = self.add_view(CaseEdit()) # type:ignore

        # Where the case details "Back" button goes. Set each time a case is opened.
        self.case_return = self._to_dash

        self._connect_slots()

        self._to_dash()


    def _update_dash(self):
        self.applications = get_pending_reg_requests()
        self.dashboard_view.set_pending_applications(len(self.applications))

    def _connect_slots(self):
        # Dashboard buttons
        self.dashboard_view.appoint_staff_requested.connect(self._to_appoint)
        self.dashboard_view.view_cases_requested.connect(self._to_view_cases)
        self.dashboard_view.open_case_requested.connect(self._to_open_case)
        self.dashboard_view.create_suspect_requested.connect(self._to_create_suspect)
        self.dashboard_view.review_requests_requested.connect(self._to_requests_inbox)
        self.dashboard_view.assign_case_requested.connect(self._to_assign_case)
        self.dashboard_view.close_case_requested.connect(self._to_resolve_case)

        # Appoint staff screen
        self.appoint_view.back_requested.connect(self._to_dash)
        self.appoint_view.application_accepted.connect(lambda n, r: self._accept_staff(n, r))
        self.appoint_view.application_rejected.connect(lambda n, r: self._reject_staff(n, r))

        # View cases and case details
        self.view_cases_view.back_requested.connect(self._to_dash)
        self.view_cases_view.see_case_details_requested.connect(self._to_view_case_details)
        self.case_details_view.back_requested.connect(lambda: self.case_return())

        # Open or edit a case
        self.edit_case_view.cancel_requested.connect(lambda: self.case_return())
        self.edit_case_view.submit_requested.connect(self._save_case)
        self.view_cases_view.edit_case_requested.connect(self._to_edit_case)

        # Create suspect
        self.create_suspect_view.cancel_requested.connect(self._to_dash)
        self.create_suspect_view.submit_requested.connect(self._save_suspect)

        # Requests inbox and case request review
        self.requests_inbox_view.back_requested.connect(self._to_dash)
        self.requests_inbox_view.review_requested.connect(self._to_review_case_request)
        self.review_case_request_view.back_requested.connect(self._to_requests_inbox)
        self.review_case_request_view.decline_requested.connect(self._to_requests_inbox)
        self.review_case_request_view.accept_case_requested.connect(self._accept_case_request)

        # Assign case
        self.assign_case_view.back_requested.connect(self._to_dash)
        self.assign_case_view.assign_requested.connect(self._assign_case)

        # Resolve (close) case
        self.resolve_case_view.cancel_requested.connect(self._to_dash)
        self.resolve_case_view.resolve_requested.connect(self._resolve_case)

        self.dashboard_view.logout_requested.connect(
            lambda : self.finished.emit(None)
        )

    def _accept_staff(self, name, role):
        staff_id = get_id_by_name(name)
        accept_requestChief(staff_id)

    def _reject_staff(self, name, role):
        staff_id = get_id_by_name(name)
        reject_requestChief(staff_id)

    def _to_dash(self):
        self._update_dash()
        self.show(self.dashboard_view)

    def _to_appoint(self):
        # TODO: Set appoint rows here
        # TODO: Add dates
        reqs_with_date = [(n, r, c if c else "Unknown")
                            for (n, r, c) in self.applications]
        self.appoint_view.set_applications(
            reqs_with_date
        )
        self.show(self.appoint_view)

    def _to_view_cases(self):
        self.view_cases_view.set_cases([])  # TODO: pass the real case rows from the database
        self.show(self.view_cases_view)

    def _to_view_case_details(self, case):
        # Opened from the case list, so Back returns to the list.
        self.case_return = self._to_view_cases
        self.case_details_view.clear_case()  # TODO: fill with the selected case
        self.case_details_view.set_editable(False)
        self.show(self.case_details_view)

    def _to_open_case(self):
        # Opening a new case uses the edit screen in Open mode.
        # Opened from the dashboard, so Back returns to the dashboard.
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
        # TODO: Save the case (open or edit) to the database
        self._to_dash()

    def _to_create_suspect(self):
        self.create_suspect_view.clear_form()
        self.show(self.create_suspect_view)

    def _save_suspect(self, data):
        # TODO: Save the suspect to the database
        self._to_dash()

    def _to_requests_inbox(self):
        # TODO: Fill the inbox from the database
        self.show(self.requests_inbox_view)

    def _to_review_case_request(self, row):
        self.review_case_request_view.clear_request()  # TODO: fill with the selected request
        self.show(self.review_case_request_view)

    def _accept_case_request(self, case_id, version):
        # TODO: Save the accepted case request to the database
        self._to_requests_inbox()

    def _to_assign_case(self):
        self.show(self.assign_case_view)

    def _assign_case(self, detective):
        # TODO: Save the assignment to the database
        self._to_dash()

    def _to_resolve_case(self):
        self.show(self.resolve_case_view)

    def _resolve_case(self, incident_id, summary):
        # TODO: Close the case in the database
        self._to_dash()