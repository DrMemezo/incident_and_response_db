import os
import datetime
from PyQt6.QtWidgets import QInputDialog, QMessageBox

from src.mode_base import Mode
from src.utils import APP_NAME, TIME_FORMAT, toi_to_str

from views.dashboard_FW import FieldworkerDashboardWindow
from views.view_cases import ViewCases
from views.case_details import CaseDetails
from views.edit_case import CaseEdit, CaseMode
from views.create_suspect import CreateSuspect
from views.link_suspects import (
    FWLinkSuspects,
    Suspect,
    AT_LARGE,
    NOT_APPLICABLE,
    UNKNOWN,
    IN_CUSTODY,
)
from views.case_requests import FWCaseRequests, CaseRequest

from src.database.FWfunc import (
    get_current_major,
    submitTempCase,
    submitMinorVer,
    LinkSuspectCase,
    get_fw_requests,
    createSuspectRequest,
    get_fw_suspect_requests,
)
from src.database.InvestigatorFunc import (
    get_all_cases,
    get_case_details,
    get_all_suspects,
)


# helper: converts a saved time string into a datetime object for Qt widgets
def _parse_dt(value):
    if isinstance(value, datetime.datetime):
        return value
    text = str(value).strip()
    for fmt in (TIME_FORMAT, "%Y-%m-%d %H:%M:%S", "%Y-%m-%d %H:%M", "%Y-%m-%dT%H:%M"):
        try:
            return datetime.datetime.strptime(text, fmt)
        except ValueError:
            continue
    return datetime.datetime.now()


# helper: resets all fields on the CreateSuspect screen before showing it
def _reset_suspect_form(view):
    view.set_codename("")
    view.set_guilty(False)
    view.set_unapprehendable(False)
    view.set_description("")
    view.set_photo(None)
    view.set_linked_cases([])


class FieldworkerMode(Mode):

    def __init__(self, stack, name, s_id):
        super().__init__(stack) # sore name, id, current case, and which function to call when back/cancel clicked
        self.name = name
        self.id = s_id
        self.current_case_id = None
        self.case_return = self._to_dash
        self.edit_return = self._to_dash
        self.suspect_return = self._to_dash

    def start(self):
        # create the dashboard view and add the id and name to it
        self.dashboard_view = self.add_view(FieldworkerDashboardWindow())
        self.dashboard_view.set_staff_id(self.id)
        self.dashboard_view.set_staff_name(self.name)

        # create all the other views
        self.view_cases_view = self.add_view(ViewCases())
        self.case_details_view = self.add_view(CaseDetails())
        self.edit_case_view = self.add_view(CaseEdit())
        self.create_suspect_view = self.add_view(CreateSuspect())
        self.link_suspects_view = self.add_view(FWLinkSuspects())
        self.case_requests_view = self.add_view(FWCaseRequests())

        self._connect_slots() #calls the button function below to conenct the buttons
        self._to_dash() # show the dashboard view

    def _update_dash(self):
        pending_count = len(get_fw_requests(self.id)) + len(get_fw_suspect_requests(self.id))
        self.dashboard_view.set_open_requests(pending_count)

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
        self.view_cases_view.edit_case_requested.connect(self._to_edit_case_from_list)

        self.case_details_view.back_requested.connect(lambda: self.case_return())
        self.case_details_view.edit_case_requested.connect(self._to_edit_case_from_details)
        self.case_details_view.link_suspect_requested.connect(self._to_link_suspects)

        # Open / edit case form
        self.edit_case_view.cancel_requested.connect(lambda: self.edit_return())
        self.edit_case_view.submit_requested.connect(self._submit_case_form)

        # Create suspect form
        self.create_suspect_view.cancel_requested.connect(lambda: self.suspect_return())
        self.create_suspect_view.link_case_requested.connect(self._pick_case_for_suspect)
        self.create_suspect_view.submit_requested.connect(self._save_suspect)

        # Link suspects to current case
        self.link_suspects_view.cancel_requested.connect(self._reopen_current_case_details)
        self.link_suspects_view.new_suspect_requested.connect(self._to_create_suspect_for_case)
        self.link_suspects_view.submit_requested.connect(self._save_linked_suspects)

        # Own requests table
        self.case_requests_view.back_requested.connect(self._to_dash)

    def _to_dash(self):
        self._update_dash()
        self.show(self.dashboard_view)

    def _to_view_cases(self):
        self.view_cases_view.set_cases(get_all_cases())
        self.show(self.view_cases_view)

    def _load_case_details(self, case_id):
        details = get_case_details(case_id)
        if details is None:
            QMessageBox.warning(self.view_cases_view, APP_NAME, "Case could not be loaded.")
            return False

        self.current_case_id = case_id

        # add all the info into the view from the loaded dictionary
        self.case_details_view.set_case_info(
            details["case_id"],
            details["codename"],
            details["time_of_incident"],
            details["version"],
            details["status"],
        )
        self.case_details_view.set_detectives(details["detectives"])
        self.case_details_view.set_filing_details(details["filed_by"], details["last_updated"])
        self.case_details_view.set_suspects(details["suspects"])
        self.case_details_view.set_updates(details["updates"])
        self.case_details_view.set_case_files(details["files"])
        # Closed cases cannot be edited or have new suspects linked
        self.case_details_view.set_editable(details["status"] != "Closed")
        return True

    def _to_view_case_details(self, case_summary):
        self.case_return = self._to_view_cases
        if self._load_case_details(int(case_summary.case_id)):
            self.show(self.case_details_view)

    def _reopen_current_case_details(self):
        if self.current_case_id is not None and self._load_case_details(self.current_case_id):
            self.show(self.case_details_view)
        else:
            self._to_dash()

    def _to_request_open_case(self):
        self.edit_return = self._to_dash

        # initialise open case form with default vvalues
        self.edit_case_view.set_mode(CaseMode.OPEN)
        self.edit_case_view.set_case_info("New", "", datetime.datetime.now())
        self.edit_case_view.set_case_files([])
        self.edit_case_view.set_change_summary("")
        self.edit_case_view.set_version_info("Saving creates version 0.1 and sends it for review.")
        self.edit_case_view.set_submit_text("Submit Case Request")
        self.show(self.edit_case_view)

    def _open_edit_case(self, case_id, return_fn):
        details = get_case_details(case_id)
        if details is None:
            return
        self.current_case_id = case_id
        self.edit_return = return_fn

        major = get_current_major(case_id)
        self.edit_case_view.set_mode(CaseMode.EDIT)
        self.edit_case_view.set_case_info(
            case_id, details["codename"], _parse_dt(details["time_of_incident"])
        )
        self.edit_case_view.set_case_files(details["files"])
        self.edit_case_view.set_change_summary("")
        self.edit_case_view.set_version_info(
            f"Saving creates a minor edit under version {major}.x in temp/ until a detective accepts it."
        )
        self.edit_case_view.set_submit_text("Submit for Review")
        self.show(self.edit_case_view)

    def _to_edit_case_from_list(self, case_summary):
        self._open_edit_case(int(case_summary.case_id), self._to_view_cases)

    def _to_edit_case_from_details(self):
        if self.current_case_id is not None:
            self._open_edit_case(self.current_case_id, self._reopen_current_case_details)

    def _submit_case_form(self, case_data):
        if not case_data.codename:
            QMessageBox.warning(self.edit_case_view, APP_NAME, "Please enter a case codename.")
            return

        toi_text = toi_to_str(case_data.time_of_incident) # formattin g


        #calling backend functions to either submit new case or submit a new minor edit
        if self.edit_case_view.mode() == CaseMode.OPEN:
            draft = submitTempCase(
                self.id,
                case_data.codename,
                toi_text,
                case_data.case_files,
                case_data.change_summary,
            )
            if draft is None:
                QMessageBox.warning(
                    self.edit_case_view,
                    APP_NAME,
                    "Could not submit case request (codename may already exist or a file is missing).",
                )
                return
            QMessageBox.information(
                self.edit_case_view,
                APP_NAME,
                f"Case request '{case_data.codename}' submitted as version {draft['version']}.",
            )
            self._to_dash()
        else:
            draft = submitMinorVer(
                int(case_data.case_id),
                self.id,
                case_data.codename,
                toi_text,
                case_data.case_files,
                case_data.change_summary,
            )
            if draft is None:
                QMessageBox.warning(self.edit_case_view, APP_NAME, "Could not submit minor version.")
                return
            QMessageBox.information(
                self.edit_case_view,
                APP_NAME,
                f"Saved version {draft['version']} to temp/ for detective review.",
            )
            self.edit_return()

    def _to_create_suspect(self):
        self.suspect_return = self._to_dash
        _reset_suspect_form(self.create_suspect_view)
        self.show(self.create_suspect_view)

    def _to_create_suspect_for_case(self):
        self.suspect_return = self._to_link_suspects
        _reset_suspect_form(self.create_suspect_view)
        if self.current_case_id is not None:
            details = get_case_details(self.current_case_id)
            if details is not None:
                self.create_suspect_view.add_linked_case(self.current_case_id, details["codename"])
        self.show(self.create_suspect_view)

    def _pick_case_for_suspect(self):
        cases = get_all_cases()
        choices = []
        id_map = {}
        for cid, codename, status, _, _ in cases:
            if status != "Closed":
                label = f"{cid:04d} : {codename} ({status})"
                choices.append(label)
                id_map[label] = (cid, codename)

        if not choices:
            QMessageBox.information(self.create_suspect_view, APP_NAME, "No active or awaiting cases found.")
            return

        selected, ok = QInputDialog.getItem(
            self.create_suspect_view, APP_NAME, "Select a case to link:", choices, 0, False
        )

        # user confirms selection
        if ok and selected in id_map:
            cid, codename = id_map[selected]
            self.create_suspect_view.add_linked_case(cid, codename)

    def _save_suspect(self, data):
        createSuspectRequest(
            staff_id=self.id,
            codename=data.codename,
            guilty=data.guilty,
            unapprehendable=data.unapprehendable,
            description=data.description,
            photo_bytes=data.photo,
            linked_case_ids=data.linked_case_ids,
        )
        QMessageBox.information(
            self.create_suspect_view,
            APP_NAME,
            f"Suspect request '{data.codename}' sent for review.",
        )
        self.suspect_return()

    def _to_link_suspects(self):
        suspects_data = get_all_suspects()
        rows = []
        for s in suspects_data:
            if s["apprehended"] is None:
                if s["guilty"]:
                    app_text = NOT_APPLICABLE
                else:
                    app_text = UNKNOWN
            elif str(s["apprehended"]).lower() in ("true", "1", "in custody"):
                app_text = IN_CUSTODY
            else:
                app_text = AT_LARGE

            rows.append(
                Suspect(
                    suspect_id=f"S-{s['suspect_id']:03d}",
                    name=s["codename"],
                    guilty=s["guilty"],
                    apprehended=app_text,
                )
            )

        self.link_suspects_view.populate_table(rows)
        self.show(self.link_suspects_view)

    def _save_linked_suspects(self, selected_suspects):
        if self.current_case_id is None:
            return
        for s in selected_suspects:
            raw_id = int(str(s.suspect_id).replace("S-", ""))
            LinkSuspectCase(self.current_case_id, raw_id)

        QMessageBox.information(
            self.link_suspects_view,
            APP_NAME,
            f"Linked {len(selected_suspects)} suspect(s) to Case {self.current_case_id:04d}.",
        )
        self._reopen_current_case_details()

    def _to_case_requests(self):
        rows = []
        for draft in get_fw_requests(self.id):
            if draft["major"] == 0:
                req_type = "New case"
            else:
                req_type = "Case edit"
            rows.append(
                CaseRequest(
                    request_type=req_type,
                    subject=f"{draft['codename']} (v{draft['version']})",
                    submitted=str(draft["time_of_incident"]),
                    status="Pending",
                )
            )

        for s_req in get_fw_suspect_requests(self.id):
            rows.append(
                CaseRequest(
                    request_type="New suspect",
                    subject=s_req["codename"],
                    submitted=s_req.get("created_at", ""),
                    status="Pending",
                )
            )

        self.case_requests_view.populate_table(rows)
        self.show(self.case_requests_view)
