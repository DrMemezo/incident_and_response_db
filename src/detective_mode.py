import datetime
from PyQt6.QtWidgets import QInputDialog, QMessageBox

from src.mode_base import Mode
from src.utils import APP_NAME, DOT, TIME_FORMAT, toi_to_str

from views.dashboard_detective import DetectiveDashboardWindow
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
from views.requests_inbox import RequestsInbox
from views.review_case_requests import ReviewCaseRequest
from views.review_versions import ReviewVersions, VersionEntry
from views.review_suspect_request import ReviewSuspectRequest, SuspectRequest

from src.database.FWfunc import get_current_major, LinkSuspectCase
from src.database.InvestigatorFunc import (
    get_staff_display,
    get_detective_active_cases,
    CreateCase,
    updateCaseMajor,
    acceptMinorVer,
    rejectMinorVer,
    get_all_cases,
    get_case_details,
    get_pending_new_cases,
    get_pending_case_changes,
    createSuspect,
    get_all_suspects,
    list_suspect_requests,
    accept_suspect_request,
    reject_suspect_request,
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


class DetectiveMode(Mode):

    def __init__(self, stack, name, s_id):
        super().__init__(stack)  # store name, id, current case, and which function to call when back/cancel is clicked
        self.name = name
        self.id = s_id
        self.current_case_id = None
        self.case_return = self._to_dash
        self.edit_return = self._to_dash
        self.suspect_return = self._to_dash

        # temporary state for the review screens
        self._new_case_by_codename = {}
        self._active_new_case_draft = None
        self._review_case_id = None
        self._review_case_details = None
        self._review_drafts = []

    def start(self):
        # create the dashboard view and add the id and name to it
        self.dashboard_view = self.add_view(DetectiveDashboardWindow())
        self.dashboard_view.set_staff_id(self.id)
        self.dashboard_view.set_staff_name(self.name)

        # create all the other views
        self.view_cases_view = self.add_view(ViewCases())
        self.case_details_view = self.add_view(CaseDetails())
        self.edit_case_view = self.add_view(CaseEdit())
        self.create_suspect_view = self.add_view(CreateSuspect())
        self.link_suspects_view = self.add_view(FWLinkSuspects())
        self.requests_inbox_view = self.add_view(RequestsInbox())
        self.review_case_request_view = self.add_view(ReviewCaseRequest())
        self.review_versions_view = self.add_view(ReviewVersions())
        self.review_suspect_view = self.add_view(ReviewSuspectRequest())

        self._connect_slots()  # calls the button function below to connect the buttons
        self._to_dash()  # show the dashboard view

    def _update_dash(self):
        # get up to 2 active cases for this detective and display them on the dashboard
        active = get_detective_active_cases(self.id)
        codenames = []
        for case_id, code in active[:2]:
            codenames.append(code)
        self.dashboard_view.set_current_case(codenames)

    def _connect_slots(self):
        # Dashboard buttons
        self.dashboard_view.view_cases_requested.connect(self._to_view_cases)
        self.dashboard_view.open_case_requested.connect(self._to_open_case)
        self.dashboard_view.create_suspect_requested.connect(self._to_create_suspect)
        self.dashboard_view.review_requests_requested.connect(self._to_requests_inbox)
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

        # Link suspects
        self.link_suspects_view.cancel_requested.connect(self._reopen_current_case_details)
        self.link_suspects_view.new_suspect_requested.connect(self._to_create_suspect_for_case)
        self.link_suspects_view.submit_requested.connect(self._save_linked_suspects)

        # Requests inbox
        self.requests_inbox_view.back_requested.connect(self._to_dash)
        self.requests_inbox_view.review_requested.connect(self._open_request_review)

        # Review new case request 
        self.review_case_request_view.back_requested.connect(self._to_requests_inbox)
        self.review_case_request_view.decline_requested.connect(self._decline_case_request)
        self.review_case_request_view.accept_case_requested.connect(self._accept_case_request)

        # Review case minor versions 
        self.review_versions_view.back_requested.connect(self._to_requests_inbox)
        self.review_versions_view.version_selected.connect(self._show_minor_version)
        self.review_versions_view.accept_requested.connect(self._accept_minor_version)
        self.review_versions_view.reject_requested.connect(self._reject_minor_version)

        # Review suspect requests
        self.review_suspect_view.back_requested.connect(self._to_requests_inbox)
        self.review_suspect_view.accept_requested.connect(self._accept_suspect_request)
        self.review_suspect_view.reject_requested.connect(self._reject_suspect_request)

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
        # closed cases cannot be edited or have new suspects linked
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

    def _to_open_case(self):
        # block opening a new case if the detective already has 2 active cases
        if len(get_detective_active_cases(self.id)) >= 2:
            QMessageBox.warning(
                self.dashboard_view,
                APP_NAME,
                "You already have 2 active cases. Close one before opening a new case.",
            )
            return

        self.edit_return = self._to_dash
        # initialise open case form with default values
        self.edit_case_view.set_mode(CaseMode.OPEN)
        self.edit_case_view.set_case_info("New", "", datetime.datetime.now())
        self.edit_case_view.set_case_files([])
        self.edit_case_view.set_change_summary("")
        self.edit_case_view.set_version_info("Saving creates an Ongoing case directly at version 1.0.")
        self.edit_case_view.set_submit_text("Open Case")
        self.show(self.edit_case_view)

    def _open_edit_case(self, case_id, return_fn):
        details = get_case_details(case_id)
        if details is None:
            return
        self.current_case_id = case_id
        self.edit_return = return_fn

        major = get_current_major(case_id)
        if major == 0:
            next_major = 1
        else:
            next_major = major + 1
        # pre-fill the edit form with the current case info and files
        self.edit_case_view.set_mode(CaseMode.EDIT)
        self.edit_case_view.set_case_info(
            case_id, details["codename"], _parse_dt(details["time_of_incident"])
        )
        self.edit_case_view.set_case_files(details["files"])
        self.edit_case_view.set_change_summary("")
        self.edit_case_view.set_version_info(
            f"Saving creates major version {next_major}.0 directly. Current version: {details['version']}."
        )
        self.edit_case_view.set_submit_text("Save Major Version")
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

        toi_text = toi_to_str(case_data.time_of_incident)  # formatting

        # calling backend functions to either open a new case or save a new major version
        if self.edit_case_view.mode() == CaseMode.OPEN:
            new_id = CreateCase(self.id, case_data.codename, toi_text, case_data.case_files)
            if new_id is None:
                QMessageBox.warning(
                    self.edit_case_view,
                    APP_NAME,
                    "Could not open case (codename may already exist or 2-case limit reached).",
                )
                return
            QMessageBox.information(
                self.edit_case_view,
                APP_NAME,
                f"Case '{case_data.codename}' opened at version 1.0 (Case {new_id:04d}).",
            )
            self._to_dash()
        else:
            new_major = updateCaseMajor(
                int(case_data.case_id),
                self.id,
                case_data.codename,
                toi_text,
                case_data.case_files,
            )
            if new_major is None:
                QMessageBox.warning(self.edit_case_view, APP_NAME, "Could not update case.")
                return
            QMessageBox.information(
                self.edit_case_view,
                APP_NAME,
                f"Case updated to version {new_major}.0.",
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
        # detectives create approved suspects directly (no approval needed)
        createSuspect(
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
            f"Suspect '{data.codename}' created.",
        )
        self.suspect_return()

    def _to_link_suspects(self):
        suspects_data = get_all_suspects()
        rows = []
        for s in suspects_data:
            # translate DB apprehended values into the labels the table expects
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
            # strip "S-" prefix to get the integer suspect id and link each checked suspect
            raw_id = int(str(s.suspect_id).replace("S-", ""))
            LinkSuspectCase(self.current_case_id, raw_id)

        QMessageBox.information(
            self.link_suspects_view,
            APP_NAME,
            f"Linked {len(selected_suspects)} suspect(s) to Case {self.current_case_id:04d}.",
        )
        self._reopen_current_case_details()


    def _to_requests_inbox(self):
        # Pending case changes (grouped by case_id)
        self.requests_inbox_view.clear_requests("tblCaseChanges")
        changes = get_pending_case_changes()
        # group multiple minor edits under the same case row
        grouped = {}
        for draft in changes:
            cid = draft["case_id"]
            if cid not in grouped:
                grouped[cid] = []
            grouped[cid].append(draft)

        for cid, drafts in grouped.items():
            details = get_case_details(cid)
            if details is not None:
                codename = details["codename"]
                current_ver = details["version"]
            else:
                codename = drafts[-1]["codename"]
                current_ver = f"{drafts[0]['major']}.0"

            versions = []
            for d in drafts:
                versions.append(d["version"])
            ver_list = ", ".join(versions)
            pending_text = f"{len(drafts)}  ({ver_list})"
            latest_author = drafts[-1]["author_name"]
            self.requests_inbox_view.add_request(
                "tblCaseChanges",
                [f"{cid:04d}", codename, current_ver, pending_text, latest_author],
            )

        #Pending new case requests 
        self.requests_inbox_view.clear_requests("tblNewCases")
        self._new_case_by_codename = {}
        for draft in get_pending_new_cases():
            self._new_case_by_codename[draft["codename"]] = draft
            self.requests_inbox_view.add_request(
                "tblNewCases",
                [
                    draft["codename"],
                    draft["author_name"],
                    draft["time_of_incident"],
                    f"v{draft['version']}",
                ],
            )

        #  Pending suspect requests
        self.requests_inbox_view.clear_requests("tblSuspectRequests")
        for req in list_suspect_requests():
            if req["case_id"]:
                linked_label = f"{req['case_id']:04d}  {req['case_name']}"
            else:
                linked_label = "Unlinked"
            self.requests_inbox_view.add_request(
                "tblSuspectRequests",
                [req["codename"], linked_label, req["author_name"], req.get("created_at", "")],
            )

        self.show(self.requests_inbox_view)

    def _open_request_review(self, request_row):
        # check which tab the selected row came from and open the matching review screen
        if request_row.table == "tblNewCases":
            codename = request_row.fields.get("Codename", "")
            draft = self._new_case_by_codename.get(codename)
            if draft is None:
                return
            self._open_new_case_review(draft)

        elif request_row.table == "tblCaseChanges":
            case_id_str = request_row.fields.get("Case ID", "0")
            self._open_versions_review(int(case_id_str))

        elif request_row.table == "tblSuspectRequests":
            self._open_suspect_requests_review()

    def _open_new_case_review(self, draft):
        # remember which draft is being reviewed and fill the screen with its details
        self._active_new_case_draft = draft
        self.review_case_request_view.clear()
        self.review_case_request_view.set_codename(draft["codename"])
        self.review_case_request_view.set_incident_time(draft["time_of_incident"])
        self.review_case_request_view.set_filed_by(draft["author_name"], "Fieldworker")
        self.review_case_request_view.set_case_files(draft["files"])
        self.review_case_request_view.set_case_identity(draft["case_id"], 0)

        # show a workload notice based on the 2-case limit
        active_count = len(get_detective_active_cases(self.id))
        if active_count >= 2:
            self.review_case_request_view.set_workload_message(
                "You already have 2 active cases. You cannot accept another case right now."
            )
        else:
            self.review_case_request_view.set_workload_message(
                f"Accepting assigns you to this case (active cases: {active_count}/2)."
            )

        self.show(self.review_case_request_view)

    def _accept_case_request(self, case_id, _version):
        if self._active_new_case_draft is None:
            return
        if len(get_detective_active_cases(self.id)) >= 2:
            QMessageBox.warning(
                self.review_case_request_view,
                APP_NAME,
                "You already have 2 active cases.",
            )
            return

        # double check 2-case limit before approving and moving files from temp/ to case_files/
        new_major = acceptMinorVer(case_id, self.id, self._active_new_case_draft["version"])
        if new_major is None:
            QMessageBox.warning(self.review_case_request_view, APP_NAME, "Could not accept case.")
            return

        QMessageBox.information(
            self.review_case_request_view,
            APP_NAME,
            f"Case '{self._active_new_case_draft['codename']}' accepted at version {new_major}.0.",
        )
        self._to_requests_inbox()

    def _decline_case_request(self):
        if self._active_new_case_draft is None:
            self._to_requests_inbox()
            return

        # delete the temp folder and remove the Awaiting case row
        rejectMinorVer(self._active_new_case_draft["case_id"], self._active_new_case_draft["version"])
        QMessageBox.information(
            self.review_case_request_view,
            APP_NAME,
            f"Declined case request '{self._active_new_case_draft['codename']}'.",
        )
        self._to_requests_inbox()

    def _open_versions_review(self, case_id):
        # load the live case plus all pending minor edits for it into the review screen
        details = get_case_details(case_id)
        drafts = []
        for d in get_pending_case_changes():
            if d["case_id"] == case_id:
                drafts.append(d)
        if details is None or not drafts:
            self._to_requests_inbox()
            return

        self._review_case_id = case_id
        self._review_case_details = details
        self._review_drafts = drafts

        self.review_versions_view.set_title("Review Changes")
        self.review_versions_view.set_subtitle(
            f"Case {case_id:04d}  {DOT}  {details['codename']}  {DOT}  current version {details['version']}"
        )

        entries = []
        for d in drafts:
            if d["summary"]:
                msg = d["summary"]
            else:
                msg = "Proposed edit"
            entries.append(VersionEntry(d["version"], d["author_name"], msg))

        self.review_versions_view.set_minor_versions(entries)
        self.review_versions_view.select_version(0)
        self.review_versions_view.set_detail_visible(True)
        self._show_minor_version(0)
        self.show(self.review_versions_view)

    def _show_minor_version(self, row_idx):
        if row_idx < 0 or row_idx >= len(self._review_drafts):
            return
        draft = self._review_drafts[row_idx]
        details = self._review_case_details
        if details is None:
            return

        # fill the right-side detail card and Current vs Proposed diff table for the selected minor version
        author_display = get_staff_display(draft["staff_id"])
        if draft["summary"]:
            summary = draft["summary"]
        else:
            summary = "(No summary provided)"
        self.review_versions_view.set_version_details(
            draft["version"], "Pending", f"Submitted by {author_display}", summary
        )

        cur_ver = details["version"]
        next_major = details["major"] + 1
        cur_file_count = len(details["files"])
        new_files = draft["files"]
        if new_files:
            proposed_files_text = f"{cur_file_count + len(new_files)} files  (+ {', '.join(new_files)})"
        else:
            proposed_files_text = f"{cur_file_count} files"

        self.review_versions_view.set_diff_headers(
            "Field", f"Current ({cur_ver})", f"Proposed ({draft['version']})"
        )
        self.review_versions_view.set_changes([
            ("Codename", details["codename"], draft["codename"]),
            ("Time of incident", str(details["time_of_incident"]), str(draft["time_of_incident"])),
            ("Case files", f"{cur_file_count} files", proposed_files_text),
        ])
        self.review_versions_view.set_outcome_hint(
            f"Accepting creates version {next_major}.0. Rejecting leaves the case at version {cur_ver}."
        )

    def _accept_minor_version(self):
        row_idx = self.review_versions_view.selected_row()
        if row_idx < 0 or row_idx >= len(self._review_drafts):
            return
        draft = self._review_drafts[row_idx]
        # promote the selected minor version to the next major version and refresh the screen
        new_major = acceptMinorVer(self._review_case_id, self.id, draft["version"])
        QMessageBox.information(
            self.review_versions_view,
            APP_NAME,
            f"Accepted version {draft['version']} -> Case is now version {new_major}.0.",
        )
        self._open_versions_review(self._review_case_id)

    def _reject_minor_version(self):
        row_idx = self.review_versions_view.selected_row()
        if row_idx < 0 or row_idx >= len(self._review_drafts):
            return
        draft = self._review_drafts[row_idx]
        # delete the selected minor version from temp/ and refresh the screen
        rejectMinorVer(self._review_case_id, draft["version"])
        QMessageBox.information(
            self.review_versions_view,
            APP_NAME,
            f"Rejected version {draft['version']}.",
        )
        self._open_versions_review(self._review_case_id)

    def _open_suspect_requests_review(self):
        # load all pending fieldworker suspect requests from data/temp/suspect_requests/
        pending = list_suspect_requests()
        if not pending:
            self._to_requests_inbox()
            return

        req_objects = []
        for req in pending:
            req_objects.append(
                SuspectRequest(
                    suspect_id=str(req["request_id"]),
                    codename=req["codename"],
                    case_id=req["case_id"],
                    case_name=req["case_name"],
                    requested_by=req["requested_by"],
                    description=req["description"],
                    photo=req["photo"],
                )
            )

        self.review_suspect_view.populate_requests(req_objects)
        self.show(self.review_suspect_view)

    def _accept_suspect_request(self, req):
        # approve the suspect into SQLite, remove its temp folder, and refresh the list
        accept_suspect_request(int(req.suspect_id))
        QMessageBox.information(
            self.review_suspect_view,
            APP_NAME,
            f"Suspect '{req.codename}' accepted.",
        )
        self._open_suspect_requests_review()

    def _reject_suspect_request(self, req):
        # delete the rejected suspect request folder and refresh the list
        reject_suspect_request(int(req.suspect_id))
        QMessageBox.information(
            self.review_suspect_view,
            APP_NAME,
            f"Suspect request '{req.codename}' rejected.",
        )
        self._open_suspect_requests_review()
