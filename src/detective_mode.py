from PyQt6.QtWidgets import QStackedWidget

from src.mode_base import Mode

from views.dashboard_detective import DetectiveDashboardWindow
from views.view_cases import ViewCases
from views.case_details import CaseDetails
from views.create_suspect import CreateSuspect
from views.review_case_requests import ReviewCaseRequest


class DetectiveMode(Mode):

    def __init__(self, stack: QStackedWidget, name: str, s_id: int):
        super().__init__(stack)
        self.name = name
        self.id = s_id

    def start(self):
        self.dashboard_view: DetectiveDashboardWindow = self.add_view(DetectiveDashboardWindow()) # type:ignore
        self.dashboard_view.set_staff_id(self.id)
        self.dashboard_view.set_staff_name(self.name)
        self.dashboard_view.set_current_case([])  #the cases assigned to this detective

        self.view_cases_view: ViewCases = self.add_view(ViewCases()) # type:ignore
        self.case_details_view: CaseDetails = self.add_view(CaseDetails()) # type:ignore
        self.create_suspect_view: CreateSuspect = self.add_view(CreateSuspect()) # type:ignore
        self.review_case_request_view: ReviewCaseRequest = self.add_view(ReviewCaseRequest()) # type:ignore

        self.case_return = self._to_dash

        self._connect_slots()

        self._to_dash()

    def _connect_slots(self):
        # Dashboard buttons
        self.dashboard_view.view_cases_requested.connect(self._to_view_cases)
        self.dashboard_view.open_case_requested.connect(self._to_open_case)
        self.dashboard_view.create_suspect_requested.connect(self._to_create_suspect)
        self.dashboard_view.review_requests_requested.connect(self._to_review_case_request)
        self.dashboard_view.logout_requested.connect(lambda: self.finished.emit(None))

        # View cases and case details
        self.view_cases_view.back_requested.connect(self._to_dash)
        self.view_cases_view.see_case_details_requested.connect(self._to_view_case_details)
        self.case_details_view.back_requested.connect(lambda: self.case_return())

        # Create suspect
        self.create_suspect_view.cancel_requested.connect(self._to_dash)
        self.create_suspect_view.submit_requested.connect(self._save_suspect)

        # Review case request
        self.review_case_request_view.back_requested.connect(self._to_dash)
        self.review_case_request_view.decline_requested.connect(self._to_dash)
        self.review_case_request_view.accept_case_requested.connect(self._accept_case_request)

    def _to_dash(self):
        self.show(self.dashboard_view)

    def _to_view_cases(self):
        # TODO: Fill the case list from the database
        self.show(self.view_cases_view)

    def _to_view_case_details(self, case):
        self.case_return = self._to_view_cases
        self.case_details_view.set_editable(False)
        self.show(self.case_details_view)

    def _to_open_case(self):
        self.case_return = self._to_dash
        self.case_details_view.set_editable(True)
        self.show(self.case_details_view)

    def _to_create_suspect(self):
        self.show(self.create_suspect_view)

    def _save_suspect(self, data):
        # TODO: Save the suspect to the database
        self._to_dash()

    def _to_review_case_request(self):
        # TODO: Fill the review screen with the request's details
        self.show(self.review_case_request_view)

    def _accept_case_request(self, case_id, version):
        # TODO: Save the accepted case to the database
        self._to_dash()

