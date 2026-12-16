# Controller for the Warden role: dashboard, filing arrests, and viewing or
# linking arrests. It connects the screens (views) to the database functions.
from datetime import datetime

from PyQt6.QtWidgets import QStackedWidget, QMessageBox

from src.mode_base import Mode
from src.utils import APP_NAME

from views.dashboard_warden import WardenDashboardWindow
from views.create_arrested import CreateArrested
from views.manage_arrested import ManageArrested, ArrestSummary
from views.arrest_details import ArrestDetails, LinkedCase
from views.link_case import LinkCase, LinkableCase, CaseSuspect

from src.database.WardenFunc import (
    save_arrest,
    link_arrest_to_case,
    get_linkable_cases,
    get_all_arrests,
    get_arrest_details,
    get_warden_arrest_count,
)


def _parse_time(text):
    # Arrest times are stored as ISO text. If one can't be read, show the current time.
    try:
        return datetime.fromisoformat(str(text))
    except ValueError:
        return datetime.now()


class WardenMode(Mode):

    def __init__(self, stack: QStackedWidget, name: str, s_id: int):
        super().__init__(stack)
        self.name = name
        self.id = s_id
        # The arrest form remembers which suspect each linked case is for.
        self._pending_suspects = {}   # case_id -> suspect_id
        self._link_codes = {}         # case_id -> codename, for the link screen
        self._link_context = None     # "create" or "details": where the link came from
        self._current_arrest_id = None

    def start(self):
        # Build every screen once, then show the dashboard.
        self.dashboard_view: WardenDashboardWindow = self.add_view(WardenDashboardWindow()) # type:ignore
        self.dashboard_view.set_staff_id(self.id)
        self.dashboard_view.set_staff_name(self.name)

        self.create_arrested_view: CreateArrested = self.add_view(CreateArrested()) # type:ignore
        self.manage_arrested_view: ManageArrested = self.add_view(ManageArrested()) # type:ignore
        self.arrest_details_view: ArrestDetails = self.add_view(ArrestDetails()) # type:ignore
        self.link_case_view: LinkCase = self.add_view(LinkCase()) # type:ignore

        self._connect_slots()
        self._to_dash()

    def _connect_slots(self):
        # Each screen's signals are wired to a handler here.

        # Dashboard buttons
        self.dashboard_view.create_arrest_requested.connect(self._to_create_arrested)
        self.dashboard_view.manage_arrested_requested.connect(self._to_manage_arrested)
        self.dashboard_view.logout_requested.connect(lambda: self.finished.emit(None))

        # Create arrest
        self.create_arrested_view.cancel_requested.connect(self._to_dash)
        self.create_arrested_view.submit_requested.connect(self._save_arrest)
        self.create_arrested_view.link_case_requested.connect(self._to_link_case_for_create)

        # Manage arrests and arrest details
        self.manage_arrested_view.back_requested.connect(self._to_dash)
        self.manage_arrested_view.view_details_requested.connect(self._to_arrest_details)
        self.arrest_details_view.back_requested.connect(self._to_manage_arrested)
        self.arrest_details_view.link_case_requested.connect(self._to_link_case_for_details)

        # Link case screen, shared by both flows
        self.link_case_view.link_requested.connect(self._on_case_linked)
        self.link_case_view.cancel_requested.connect(self._on_link_cancelled)

    def _to_dash(self):
        # Refresh the count each time, so a new arrest shows up straight away.
        self.dashboard_view.set_arrests_filed(get_warden_arrest_count(self.id))
        self.show(self.dashboard_view)

    # ---------------------------------------------------------------- create

    def _to_create_arrested(self):
        # Start every new arrest with an empty form.
        self._reset_create_form()
        self.show(self.create_arrested_view)

    def _reset_create_form(self):
        # Clear the text fields, photos and linked cases.
        view = self.create_arrested_view
        view.edtName.clear()
        view.edtEthnicity.clear()
        view.txtArrestedFor.clear()
        view.set_front_photo(None)
        view.set_side_photo(None)
        view.set_linked_cases([])
        self._pending_suspects = {}

    def _save_arrest(self, data):
        # Each linked case needs a suspect, so the right person is marked in custody.
        pairs = [(case_id, self._pending_suspects[case_id])
                 for case_id in data.linked_case_ids
                 if case_id in self._pending_suspects]
        if not pairs:
            QMessageBox.warning(self.create_arrested_view, APP_NAME,
                                "Link the arrest to at least one case first.")
            return

        # Save the arrest, which also marks its suspects as in custody.
        save_arrest(
            self.id, data.name, data.ethnicity, data.arrest_time,
            data.height_cm, data.weight_kg, data.arrested_for,
            data.front_photo, data.side_photo, pairs,
        )
        QMessageBox.information(self.create_arrested_view, APP_NAME,
                                "Arrest saved. The suspect is now in custody.")
        self._reset_create_form()
        self._to_dash()

    # ---------------------------------------------------------- link a case

    def _to_link_case_for_create(self):
        # Opened from the create form. Cases already on the form are hidden.
        self._link_context = "create"
        self._show_link_cases(exclude=self.create_arrested_view.linked_case_ids())

    def _to_link_case_for_details(self):
        # Opened from an arrest's details. Cases already linked to it are hidden.
        self._link_context = "details"
        exclude = get_arrest_details(self._current_arrest_id)["case_ids"]
        self._show_link_cases(exclude=exclude)

    def _show_link_cases(self, exclude=()):
        # Offer every ongoing case with an at-large suspect, minus the excluded ones.
        cases = []
        self._link_codes = {}
        for case_id, codename, suspects in get_linkable_cases():
            if case_id in exclude:
                continue
            self._link_codes[case_id] = codename
            cases.append(LinkableCase(
                case_id=case_id,
                codename=codename,
                suspects=[CaseSuspect(suspect_id=sid, name=name, guilty=True)
                          for sid, name in suspects],
            ))
        self.link_case_view.populate_cases(cases)
        self.show(self.link_case_view)

    def _on_case_linked(self, case_id, suspect_id):
        if self._link_context == "create":
            # Hold the choice on the form until the arrest is saved.
            self._pending_suspects[case_id] = suspect_id
            self.create_arrested_view.add_linked_case(case_id, self._link_codes.get(case_id, ""))
            self.show(self.create_arrested_view)
        else:
            # From details, link straight away and show the updated arrest.
            link_arrest_to_case(self._current_arrest_id, case_id, suspect_id)
            QMessageBox.information(self.link_case_view, APP_NAME, "Case linked.")
            self._show_arrest(self._current_arrest_id)

    def _on_link_cancelled(self):
        # Go back to whichever screen opened the link screen.
        if self._link_context == "create":
            self.show(self.create_arrested_view)
        else:
            self.show(self.arrest_details_view)

    # ------------------------------------------------------- manage arrests

    def _to_manage_arrested(self):
        # Build one summary row per arrest from the database.
        summaries = [
            ArrestSummary(
                arrest_id=arrest_id,
                name=name or "",
                ethnicity=ethnicity or "",
                arrest_time=_parse_time(arrest_date),
                linked_cases=count,
            )
            for arrest_id, name, ethnicity, arrest_date, count in get_all_arrests()
        ]
        self.manage_arrested_view.populate_arrests(summaries)
        self.show(self.manage_arrested_view)

    def _to_arrest_details(self, summary):
        # The view sends the selected row, so only its id is needed here.
        self._show_arrest(summary.arrest_id)

    def _show_arrest(self, arrest_id):
        # Load one arrest and fill every field on the details screen.
        details = get_arrest_details(arrest_id)
        if details is None:
            QMessageBox.warning(self.manage_arrested_view, APP_NAME, "This arrest no longer exists.")
            return

        self._current_arrest_id = arrest_id
        view = self.arrest_details_view
        view.set_arrest_id(arrest_id)
        view.set_filed_by(details["filed_by"])
        view.set_name(details["name"])
        view.set_ethnicity(details["ethnicity"])
        view.set_height(details["height"])
        view.set_weight(details["weight"])
        view.set_arrest_time(_parse_time(details["arrest_time"]))
        view.set_front_photo(details["front"])
        view.set_side_photo(details["side"])
        # One table row per linked case.
        view.populate_linked_cases([
            LinkedCase(case_id=case_id, codename=code, suspect=suspects, status=status)
            for case_id, code, suspects, status in details["cases"]
        ])
        self.show(view)
