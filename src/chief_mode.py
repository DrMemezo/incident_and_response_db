import datetime

from PyQt6.QtWidgets import QInputDialog, QMessageBox

from src.mode_base import Mode
from src.utils import APP_NAME, DOT, toi_to_str

from views.dashboard_chief import ChiefDashboardWindow
from views.appoint import AppointWindow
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
from views.assign_case import AssignCase, UnassignedCase, Detective as AssignDetective
from views.resolve_case import (
    ResolveCase,
    Incident,
    SuspectInfo,
    AT_LARGE as RESOLVE_AT_LARGE,
    IN_CUSTODY as RESOLVE_IN_CUSTODY,
    NOT_APPLICABLE as RESOLVE_NOT_APPLICABLE,
    UNKNOWN as RESOLVE_UNKNOWN,
)

from src.database.chiefFunc import (
    get_pending_reg_requests,
    get_id_by_name,
    accept_requestChief,
    reject_requestChief,
    get_unassigned_cases,
    get_free_detectives,
    assign_detective,
    get_ongoing_cases,
    get_case_suspects_raw,
    case_can_close,
    close_case,
)
from src.database.FWfunc import get_current_major, LinkSuspectCase
from src.database.InvestigatorFunc import (
    get_staff_display,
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
# Shared form helpers live in the detective mode file.
from src.detective_mode import _parse_dt, _reset_suspect_form


class ChiefMode(Mode):

    # Store the staff name, id, and return targets.
    def __init__(self, stack, name, s_id):
        super().__init__(stack)
        self.name = name
        self.id = s_id

        # Where each Back or Cancel button goes.
        self.current_case_id = None
        self.case_return = self._to_dash
        self.edit_return = self._to_dash
        self.suspect_return = self._to_dash

        # State for the review screens.
        # Remember drafts so Review can find them.
        self._new_case_by_codename = {}
        self._active_new_case_draft = None
        self._review_case_id = None
        self._review_case_details = None
        self._review_drafts = []

    # Create every view once, then show the dashboard.
    def start(self):
        # Dashboard first.
        # Dashboard is the first screen.
        self.dashboard_view = self.add_view(ChiefDashboardWindow())
        self.dashboard_view.set_staff_id(self.id)
        self.dashboard_view.set_staff_name(self.name)

        # Every other screen this mode uses.
        # Every other screen, created once.
        self.appoint_view = self.add_view(AppointWindow())
        self.view_cases_view = self.add_view(ViewCases())
        self.case_details_view = self.add_view(CaseDetails())
        self.edit_case_view = self.add_view(CaseEdit())
        self.create_suspect_view = self.add_view(CreateSuspect())
        self.link_suspects_view = self.add_view(FWLinkSuspects())
        self.requests_inbox_view = self.add_view(RequestsInbox())
        self.review_case_request_view = self.add_view(ReviewCaseRequest())
        self.review_versions_view = self.add_view(ReviewVersions())
        self.review_suspect_view = self.add_view(ReviewSuspectRequest())
        self.assign_case_view = self.add_view(AssignCase())
        self.resolve_case_view = self.add_view(ResolveCase())

        self._connect_slots()
        self._to_dash()

    # Refresh the pending-applications count.
    def _update_dash(self):
        # Show how many staff are waiting for approval.
        # Rows are (name, title, time).
        self.applications = get_pending_reg_requests()
        # Show the count on the dashboard.
        self.dashboard_view.set_pending_applications(len(self.applications))

    # Connect every button to its handler.
    def _connect_slots(self):
        # Dashboard buttons.
        self.dashboard_view.appoint_staff_requested.connect(self._to_appoint)
        self.dashboard_view.view_cases_requested.connect(self._to_view_cases)
        self.dashboard_view.open_case_requested.connect(self._to_open_case)
        self.dashboard_view.create_suspect_requested.connect(self._to_create_suspect)
        self.dashboard_view.review_requests_requested.connect(self._to_requests_inbox)
        self.dashboard_view.assign_case_requested.connect(self._to_assign_case)
        self.dashboard_view.close_case_requested.connect(self._to_resolve_case)
        self.dashboard_view.logout_requested.connect(lambda: self.finished.emit(None))

        # Appoint staff.
        self.appoint_view.back_requested.connect(self._to_dash)
        self.appoint_view.application_accepted.connect(lambda i, n, r: self._accept_staff(i, n, r))
        self.appoint_view.application_rejected.connect(lambda i, n, r: self._reject_staff(i, n, r))

        # View cases and case details.
        self.view_cases_view.back_requested.connect(self._to_dash)
        self.view_cases_view.see_case_details_requested.connect(self._to_view_case_details)
        self.view_cases_view.edit_case_requested.connect(self._to_edit_case_from_list)
        self.case_details_view.back_requested.connect(lambda: self.case_return())
        self.case_details_view.edit_case_requested.connect(self._to_edit_case_from_details)
        self.case_details_view.link_suspect_requested.connect(self._to_link_suspects)

        # Open or edit a case form.
        self.edit_case_view.cancel_requested.connect(lambda: self.edit_return())
        self.edit_case_view.submit_requested.connect(self._submit_case_form)

        # Create suspect form.
        self.create_suspect_view.cancel_requested.connect(lambda: self.suspect_return())
        self.create_suspect_view.link_case_requested.connect(self._pick_case_for_suspect)
        self.create_suspect_view.submit_requested.connect(self._save_suspect)

        # Link existing suspects to a case.
        self.link_suspects_view.cancel_requested.connect(self._reopen_current_case_details)
        self.link_suspects_view.new_suspect_requested.connect(self._to_create_suspect_for_case)
        self.link_suspects_view.submit_requested.connect(self._save_linked_suspects)

        # Requests inbox.
        self.requests_inbox_view.back_requested.connect(self._to_dash)
        self.requests_inbox_view.review_requested.connect(self._open_request_review)

        # New case review.
        self.review_case_request_view.back_requested.connect(self._to_requests_inbox)
        self.review_case_request_view.decline_requested.connect(self._decline_case_request)
        self.review_case_request_view.accept_case_requested.connect(self._accept_case_request)

        # Case change (minor version) review.
        self.review_versions_view.back_requested.connect(self._to_requests_inbox)
        self.review_versions_view.version_selected.connect(self._show_minor_version)
        self.review_versions_view.accept_requested.connect(self._accept_minor_version)
        self.review_versions_view.reject_requested.connect(self._reject_minor_version)

        # Suspect request review.
        self.review_suspect_view.back_requested.connect(self._to_requests_inbox)
        self.review_suspect_view.accept_requested.connect(self._accept_suspect_request)
        self.review_suspect_view.reject_requested.connect(self._reject_suspect_request)

        self.assign_case_view.back_requested.connect(self._to_dash)
        self.assign_case_view.assign_requested.connect(self._assign_case)
        self.resolve_case_view.cancel_requested.connect(self._to_dash)
        self.resolve_case_view.resolve_requested.connect(self._resolve_case)
        self.resolve_case_view.incident_selected.connect(self._load_incident)

    # ---------------------------------------------------------------- staff

    # Approve a pending staff member.
    def _accept_staff(self, staff_id, name, role):
        # Approve a pending staff application, by id so same-named applicants stay separate.
        accept_requestChief(staff_id, self.id)  # record this chief as the approver

    # Reject a pending staff member.
    def _reject_staff(self, staff_id, name, role):
        # Reject a pending staff application, by id.
        reject_requestChief(staff_id)

    # Show pending applications with their dates.
    def _to_appoint(self):
        # Show pending applications with their real submit time.
        self.applications = get_pending_reg_requests()
        # Show Unknown for old rows with no time.
        rows = [(i, n, r, c if c else "Unknown") for (i, n, r, c) in self.applications]
        self.appoint_view.set_applications(rows)
        self.show(self.appoint_view)

    # ------------------------------------------------------------ dashboard

    # Refresh the counts, then show the dashboard.
    def _to_dash(self):
        self._update_dash()
        self.show(self.dashboard_view)

    # ---------------------------------------------------------- case views

    # Load all cases into the list.
    def _to_view_cases(self):
        # Load every case from the database.
        self.view_cases_view.set_cases(get_all_cases())
        self.show(self.view_cases_view)

    # Fill the details screen for one case.
    def _load_case_details(self, case_id):
        # Fill the details screen. Returns False if the case is missing.
        # Load every field for this case.
        details = get_case_details(case_id)
        if details is None:
            QMessageBox.warning(self.view_cases_view, APP_NAME, "Case could not be loaded.")
            return False

        # Remember the case for later screens.
        self.current_case_id = case_id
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
        # Closed cases stay read-only.
        self.case_details_view.set_editable(details["status"] != "Closed")
        return True

    # Open the details screen for a case.
    def _to_view_case_details(self, case_summary):
        self.case_return = self._to_view_cases
        if self._load_case_details(int(case_summary.case_id)):
            self.show(self.case_details_view)

    # Return to the case that was open.
    def _reopen_current_case_details(self):
        # Go back to the case that was open before.
        if self.current_case_id is not None and self._load_case_details(self.current_case_id):
            self.show(self.case_details_view)
        else:
            self._to_dash()

    # --------------------------------------------------------- open / edit

    # Show the edit form in Open mode.
    def _to_open_case(self):
        # Chief opens a case straight to version 1.0, with no limit.
        self.edit_return = self._to_dash
        self.edit_case_view.set_mode(CaseMode.OPEN)
        self.edit_case_view.set_case_info("New", "", datetime.datetime.now())
        self.edit_case_view.set_case_files([])
        self.edit_case_view.set_change_summary("")
        self.edit_case_view.set_version_info("Saving creates an Ongoing case directly at version 1.0.")
        self.edit_case_view.set_submit_text("Open Case")
        self.show(self.edit_case_view)

    # Show the edit form in Edit mode, pre-filled.
    def _open_edit_case(self, case_id, return_fn):
        # Pre-fill the edit form with the saved case.
        details = get_case_details(case_id)
        if details is None:
            return
        self.current_case_id = case_id
        self.edit_return = return_fn

        # Work out the next major version number.
        # Work out the next major version.
        major = get_current_major(case_id)
        # A new case starts at version 1.
        next_major = 1 if major == 0 else major + 1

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

    # Edit a case chosen from the list.
    def _to_edit_case_from_list(self, case_summary):
        self._open_edit_case(int(case_summary.case_id), self._to_view_cases)

    # Edit the case on screen.
    def _to_edit_case_from_details(self):
        if self.current_case_id is not None:
            self._open_edit_case(self.current_case_id, self._reopen_current_case_details)

    # Save a new case or a new major version.
    def _submit_case_form(self, case_data):
        # Save a new case or a new major version.
        if not case_data.codename:
            QMessageBox.warning(self.edit_case_view, APP_NAME, "Please enter a case codename.")
            return

        # Format the time the way the database stores it.
        toi_text = toi_to_str(case_data.time_of_incident)  # same format as the database

        # Open mode creates a case, Edit mode adds a version.
        if self.edit_case_view.mode() == CaseMode.OPEN:
            # Create the case in the database.
            new_id = CreateCase(self.id, case_data.codename, toi_text, case_data.case_files)
            if new_id is None:
                QMessageBox.warning(
                    self.edit_case_view, APP_NAME,
                    "Could not open case (codename may already exist).",
                )
                return
            # Tell the user what happened.
            QMessageBox.information(
                self.edit_case_view, APP_NAME,
                f"Case '{case_data.codename}' opened at version 1.0 (Case {new_id:04d}).",
            )
            self._to_dash()
        else:
            # Save the edit as a new major version.
            new_major = updateCaseMajor(
                int(case_data.case_id), self.id,
                case_data.codename, toi_text, case_data.case_files,
            )
            if new_major is None:
                QMessageBox.warning(self.edit_case_view, APP_NAME, "Could not update case.")
                return
            QMessageBox.information(
                self.edit_case_view, APP_NAME,
                f"Case updated to version {new_major}.0.",
            )
            self.edit_return()

    # ------------------------------------------------------------ suspects

    # Show an empty suspect form.
    def _to_create_suspect(self):
        self.suspect_return = self._to_dash
        _reset_suspect_form(self.create_suspect_view)
        self.show(self.create_suspect_view)

    # Show the suspect form, linked to this case.
    def _to_create_suspect_for_case(self):
        # Start a suspect from the link screen, already linked to this case.
        self.suspect_return = self._to_link_suspects
        _reset_suspect_form(self.create_suspect_view)
        if self.current_case_id is not None:
            details = get_case_details(self.current_case_id)
            if details is not None:
                self.create_suspect_view.add_linked_case(self.current_case_id, details["codename"])
        self.show(self.create_suspect_view)

    # Let the chief pick a case to link.
    def _pick_case_for_suspect(self):
        # Let the chief pick a case to link, from a list.
        # Only cases that are not closed can be linked.
        cases = get_all_cases()
        choices = []
        id_map = {}
        # Build the choice list and a lookup map.
        for cid, codename, status, _, _ in cases:
            if status != "Closed":
                label = f"{cid:04d} : {codename} ({status})"
                choices.append(label)
                id_map[label] = (cid, codename)

        if not choices:
            QMessageBox.information(self.create_suspect_view, APP_NAME, "No active or awaiting cases found.")
            return

        # Ask the chief to choose a case.
        selected, ok = QInputDialog.getItem(
            self.create_suspect_view, APP_NAME, "Select a case to link:", choices, 0, False
        )
        if ok and selected in id_map:
            cid, codename = id_map[selected]
            self.create_suspect_view.add_linked_case(cid, codename)

    # Save a suspect straight to the database.
    def _save_suspect(self, data):
        # The chief's suspects are approved right away.
        # Save the suspect with its links.
        createSuspect(
            codename=data.codename,
            guilty=data.guilty,
            unapprehendable=data.unapprehendable,
            description=data.description,
            photo_bytes=data.photo,
            linked_case_ids=data.linked_case_ids,
        )
        QMessageBox.information(self.create_suspect_view, APP_NAME, f"Suspect '{data.codename}' created.")
        self.suspect_return()

    # Show every suspect for linking.
    def _to_link_suspects(self):
        # Fill the link screen with every suspect in the database.
        # Turn each suspect into a table row.
        rows = []
        for s in get_all_suspects():
            # Turn stored values into the labels the table shows.
            # Map the stored value to a label.
            if s["apprehended"] is None:
                app_text = NOT_APPLICABLE if s["guilty"] else UNKNOWN
            elif str(s["apprehended"]).lower() in ("true", "1", "in custody"):
                app_text = IN_CUSTODY
            else:
                app_text = AT_LARGE

            rows.append(Suspect(
                suspect_id=f"S-{s['suspect_id']:03d}",
                name=s["codename"],
                guilty=s["guilty"],
                apprehended=app_text,
            ))

        self.link_suspects_view.populate_table(rows)
        self.show(self.link_suspects_view)

    # Link the ticked suspects to this case.
    def _save_linked_suspects(self, selected_suspects):
        # Link each ticked suspect to the current case.
        if self.current_case_id is None:
            return
        for s in selected_suspects:
            # Remove the S- prefix to get the number.
            raw_id = int(str(s.suspect_id).replace("S-", ""))
            # Save each link.
            LinkSuspectCase(self.current_case_id, raw_id)

        QMessageBox.information(
            self.link_suspects_view, APP_NAME,
            f"Linked {len(selected_suspects)} suspect(s) to Case {self.current_case_id:04d}.",
        )
        self._reopen_current_case_details()

    # ------------------------------------------------------ requests inbox

    # Fill the inbox with all pending requests.
    def _to_requests_inbox(self):
        # Case changes, grouped by case.
        self.requests_inbox_view.clear_requests("tblCaseChanges")
        # Group the edits by case.
        grouped = {}
        for draft in get_pending_case_changes():
            grouped.setdefault(draft["case_id"], []).append(draft)

        # One row per case, listing its versions.
        for cid, drafts in grouped.items():
            details = get_case_details(cid)
            if details is not None:
                codename = details["codename"]
                current_ver = details["version"]
            else:
                codename = drafts[-1]["codename"]
                current_ver = f"{drafts[0]['major']}.0"

            # Show the versions as text.
            versions = ", ".join(d["version"] for d in drafts)
            self.requests_inbox_view.add_request(
                "tblCaseChanges",
                [f"{cid:04d}", codename, current_ver, f"{len(drafts)}  ({versions})", drafts[-1]["author_name"]],
            )

        # New case requests.
        self.requests_inbox_view.clear_requests("tblNewCases")
        self._new_case_by_codename = {}
        for draft in get_pending_new_cases():
            self._new_case_by_codename[draft["codename"]] = draft
            self.requests_inbox_view.add_request(
                "tblNewCases",
                [draft["codename"], draft["author_name"], draft["time_of_incident"], f"v{draft['version']}"],
            )

        # Suspect requests from fieldworkers.
        self.requests_inbox_view.clear_requests("tblSuspectRequests")
        # Show each request, with its case if any.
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

    # Open the review screen for the clicked row.
    def _open_request_review(self, request_row):
        # Open the screen that matches the tab that was clicked.
        # Pick the review screen for the clicked tab.
        if request_row.table == "tblNewCases":
            draft = self._new_case_by_codename.get(request_row.fields.get("Codename", ""))
            if draft is not None:
                self._open_new_case_review(draft)
        elif request_row.table == "tblCaseChanges":
            self._open_versions_review(int(request_row.fields.get("Case ID", "0")))
        elif request_row.table == "tblSuspectRequests":
            self._open_suspect_requests_review()

    # Show a new case request for review.
    def _open_new_case_review(self, draft):
        # Fill the new case screen with the draft.
        self._active_new_case_draft = draft
        # Reset the screen before filling it.
        self.review_case_request_view.clear()
        self.review_case_request_view.set_codename(draft["codename"])
        self.review_case_request_view.set_incident_time(draft["time_of_incident"])
        self.review_case_request_view.set_filed_by(draft["author_name"], "Fieldworker")
        self.review_case_request_view.set_case_files(draft["files"])
        self.review_case_request_view.set_case_identity(draft["case_id"], 0)
        self.review_case_request_view.hide_workload_message()
        self.show(self.review_case_request_view)

    # Approve a new case and move its files.
    def _accept_case_request(self, case_id, _version):
        # Approve the draft and move its files.
        # Nothing selected, so stop.
        if self._active_new_case_draft is None:
            return
        # Move the draft's files and create the version.
        new_major = acceptMinorVer(case_id, self.id, self._active_new_case_draft["version"])
        if new_major is None:
            QMessageBox.warning(self.review_case_request_view, APP_NAME, "Could not accept case.")
            return
        QMessageBox.information(
            self.review_case_request_view, APP_NAME,
            f"Case '{self._active_new_case_draft['codename']}' accepted at version {new_major}.0.",
        )
        self._to_requests_inbox()

    # Delete a new case request.
    def _decline_case_request(self):
        # Delete the draft and its row.
        if self._active_new_case_draft is None:
            self._to_requests_inbox()
            return
        # Delete the draft from temp storage.
        rejectMinorVer(self._active_new_case_draft["case_id"], self._active_new_case_draft["version"])
        QMessageBox.information(
            self.review_case_request_view, APP_NAME,
            f"Declined case request '{self._active_new_case_draft['codename']}'.",
        )
        self._to_requests_inbox()

    # Show a case's pending edits for review.
    def _open_versions_review(self, case_id):
        # Load the live case and its pending edits.
        details = get_case_details(case_id)
        # Keep only this case's pending edits.
        drafts = [d for d in get_pending_case_changes() if d["case_id"] == case_id]
        # Nothing to review, so go back.
        if details is None or not drafts:
            self._to_requests_inbox()
            return

        # Keep the review state for later actions.
        self._review_case_id = case_id
        self._review_case_details = details
        self._review_drafts = drafts

        self.review_versions_view.set_title("Review Changes")
        self.review_versions_view.set_subtitle(
            f"Case {case_id:04d}  {DOT}  {details['codename']}  {DOT}  current version {details['version']}"
        )

        # One entry per pending edit.
        entries = [
            VersionEntry(d["version"], d["author_name"], d["summary"] or "Proposed edit")
            for d in drafts
        ]
        self.review_versions_view.set_minor_versions(entries)
        self.review_versions_view.select_version(0)
        self.review_versions_view.set_detail_visible(True)
        self._show_minor_version(0)
        self.show(self.review_versions_view)

    # Show one pending edit next to the live case.
    def _show_minor_version(self, row_idx):
        # Show one proposed edit next to the current case.
        # Ignore clicks outside the list.
        if row_idx < 0 or row_idx >= len(self._review_drafts):
            return
        draft = self._review_drafts[row_idx]
        details = self._review_case_details
        if details is None:
            return

        # Show who sent the edit.
        author_display = get_staff_display(draft["staff_id"])
        summary = draft["summary"] or "(No summary provided)"
        self.review_versions_view.set_version_details(
            draft["version"], "Pending", f"Submitted by {author_display}", summary
        )

        cur_ver = details["version"]
        next_major = details["major"] + 1
        # Count files for the comparison table.
        cur_file_count = len(details["files"])
        new_files = draft["files"]
        if new_files:
            proposed_files_text = f"{cur_file_count + len(new_files)} files  (+ {', '.join(new_files)})"
        else:
            proposed_files_text = f"{cur_file_count} files"

        self.review_versions_view.set_diff_headers(
            "Field", f"Current ({cur_ver})", f"Proposed ({draft['version']})"
        )
        # Current vs proposed rows.
        self.review_versions_view.set_changes([
            ("Codename", details["codename"], draft["codename"]),
            ("Time of incident", str(details["time_of_incident"]), str(draft["time_of_incident"])),
            ("Case files", f"{cur_file_count} files", proposed_files_text),
        ])
        self.review_versions_view.set_outcome_hint(
            f"Accepting creates version {next_major}.0. Rejecting leaves the case at version {cur_ver}."
        )

    # Promote the chosen edit to a new major version.
    def _accept_minor_version(self):
        # Promote the selected edit to a new major version.
        row_idx = self.review_versions_view.selected_row()
        if row_idx < 0 or row_idx >= len(self._review_drafts):
            return
        draft = self._review_drafts[row_idx]
        # Promote the chosen edit.
        new_major = acceptMinorVer(self._review_case_id, self.id, draft["version"])
        QMessageBox.information(
            self.review_versions_view, APP_NAME,
            f"Accepted version {draft['version']} -> Case is now version {new_major}.0.",
        )
        self._open_versions_review(self._review_case_id)

    # Delete the chosen edit.
    def _reject_minor_version(self):
        # Delete the selected edit.
        row_idx = self.review_versions_view.selected_row()
        if row_idx < 0 or row_idx >= len(self._review_drafts):
            return
        draft = self._review_drafts[row_idx]
        # Delete the chosen edit.
        rejectMinorVer(self._review_case_id, draft["version"])
        QMessageBox.information(
            self.review_versions_view, APP_NAME, f"Rejected version {draft['version']}.",
        )
        self._open_versions_review(self._review_case_id)

    # Show pending suspect requests.
    def _open_suspect_requests_review(self):
        # Show every pending suspect request.
        # Load the pending requests.
        pending = list_suspect_requests()
        if not pending:
            self._to_requests_inbox()
            return

        # Wrap each request for the review view.
        requests = [
            SuspectRequest(
                suspect_id=str(req["request_id"]),
                codename=req["codename"],
                case_id=req["case_id"],
                case_name=req["case_name"],
                requested_by=req["requested_by"],
                description=req["description"],
                photo=req["photo"],
            )
            for req in pending
        ]
        self.review_suspect_view.populate_requests(requests)
        self.show(self.review_suspect_view)

    # Save an approved suspect request.
    def _accept_suspect_request(self, req):
        # Save the suspect to the database.
        # Save the suspect, then refresh.
        accept_suspect_request(int(req.suspect_id))
        QMessageBox.information(self.review_suspect_view, APP_NAME, f"Suspect '{req.codename}' accepted.")
        self._open_suspect_requests_review()

    # Delete a rejected suspect request.
    def _reject_suspect_request(self, req):
        # Delete the suspect request.
        # Remove the request, then refresh.
        reject_suspect_request(int(req.suspect_id))
        QMessageBox.information(self.review_suspect_view, APP_NAME, f"Suspect request '{req.codename}' rejected.")
        self._open_suspect_requests_review()

    # ------------------------------------------------- Assign and resolve

    # Show the assign screen with unassigned cases and free detectives.
    def _to_assign_case(self):
        cases = [
            UnassignedCase(case_id=cid, codename=code, status=status, incident_time=str(time))
            for cid, code, status, time in get_unassigned_cases()
        ]
        self.assign_case_view.populate_cases(cases)

        # Detectives with fewer than two ongoing cases can take a new one.
        detectives = [
            AssignDetective(detective_id=staff_id, name=name)
            for staff_id, name in get_free_detectives()
        ]
        self.assign_case_view.populate_detectives(detectives)
        self.show(self.assign_case_view)

    # Record the chosen detective against the selected case.
    def _assign_case(self, detective):
        case = self.assign_case_view.selected_case()
        if case is None:
            return
        assign_detective(case.case_id, detective.detective_id)
        QMessageBox.information(self.assign_case_view, APP_NAME,
                                f"{detective.name} assigned to {case.codename}.")
        self._to_dash()

    # Show the resolve screen with the ongoing incidents.
    def _to_resolve_case(self):
        incidents = [Incident(case_id=cid, codename=code) for cid, code in get_ongoing_cases()]
        self.resolve_case_view.populate_incidents(incidents)
        self.show(self.resolve_case_view)

    # Load the suspects for the incident the chief picked.
    def _load_incident(self, case_id):
        infos = []
        for name, guilty, apprehended in get_case_suspects_raw(case_id):
            is_guilty = bool(guilty)
            # Map the stored status to the labels the resolve screen shows.
            if apprehended is None:
                status = RESOLVE_NOT_APPLICABLE if is_guilty else RESOLVE_UNKNOWN
            elif str(apprehended).lower() in ("true", "1", "in custody"):
                status = RESOLVE_IN_CUSTODY
            else:
                status = RESOLVE_AT_LARGE
            infos.append(SuspectInfo(name=name, guilty=is_guilty, apprehended=status))

        self.resolve_case_view.populate_suspects(infos)
        # Tell the screen whether this case is allowed to close.
        self.resolve_case_view.set_closable(case_can_close(case_id))

    # Close the case in the database, if no guilty human suspect is at large.
    def _resolve_case(self, incident_id, summary):
        if not case_can_close(incident_id):
            QMessageBox.warning(self.resolve_case_view, APP_NAME,
                                "A guilty human suspect is still at large.")
            return
        close_case(incident_id, summary)
        QMessageBox.information(self.resolve_case_view, APP_NAME, "Case closed.")
        self._to_dash()
