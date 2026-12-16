# Submitting cases for review.
#
# A new case is a row in Cases with status 'Pending'. Every submission (new
# case or edit) is also saved as a draft by tempStorage_helper, under
# data/temp. The chief's inbox lists the drafts, and Accept/Decline move them
# to data/case_files or delete them.

import datetime as dt
import json
import os
import sqlite3
from src.utils import DATABASE_DIR, TIME_FORMAT
import src.database.tempStorage_helper as TS
from src.database.tempStorage_helper import (
    save_temp_version, list_temp_versions, approve_temp_version, reject_temp_version,
)

PENDING_CASE = "Pending"   # Cases.status for a case that is waiting for approval
ONGOING_CASE = "Ongoing"
REJECTED_CASE = "Rejected"


def create_pending_case(codename, time_of_incident) -> int:
    """Add a new case with status Pending and return its id.
    Raises sqlite3.IntegrityError if the codename is already used."""
    conn = sqlite3.connect(DATABASE_DIR)
    cursor = conn.cursor()
    cursor.execute(
        "INSERT INTO Cases (code, status, time_of_incident) VALUES (?, ?, ?)",
        (codename, PENDING_CASE, str(time_of_incident)),
    )
    case_id = cursor.lastrowid
    conn.commit()
    conn.close()
    return case_id


def _stamp_submitted(draft):
    """Add the submit time to the draft's draft.json, so the inbox can show it."""
    if draft is None:
        return None
    path = os.path.join(TS.TEMP_DIR, f"case_{draft['case_id']}", f"v{draft['version']}", "draft.json")
    draft["submitted"] = dt.datetime.now().strftime(TIME_FORMAT)
    with open(path, "w") as f:
        json.dump(draft, f, indent=2)
    return draft


def submit_new_case(codename, time_of_incident, staff_id, summary, filepaths):
    """Save a brand-new case for approval."""
    case_id = create_pending_case(codename, time_of_incident)
    draft = save_temp_version(case_id, 1, staff_id, codename, time_of_incident, filepaths, summary)
    return _stamp_submitted(draft)


def submit_case_change(case_id, major_ver, codename, time_of_incident, staff_id, summary, filepaths):
    """Save an edit to an existing case for approval."""
    draft = save_temp_version(case_id, major_ver, staff_id, codename, time_of_incident, filepaths, summary)
    return _stamp_submitted(draft)


def pending_drafts():
    """Return (new_cases, changes). new_cases are drafts whose case is still Pending."""
    conn = sqlite3.connect(DATABASE_DIR)
    cursor = conn.cursor()
    cursor.execute("SELECT case_id FROM Cases WHERE status = ?", (PENDING_CASE,))
    pending_ids = {row[0] for row in cursor.fetchall()}
    conn.close()

    new_cases, changes = [], []
    for draft in list_temp_versions():
        if draft["case_id"] in pending_ids:
            new_cases.append(draft)
        else:
            changes.append(draft)
    return new_cases, changes


def _set_status(case_id, new_status):
    conn = sqlite3.connect(DATABASE_DIR)
    cursor = conn.cursor()
    cursor.execute(
        "UPDATE Cases SET status = ? WHERE case_id = ? AND status = ?",
        (new_status, case_id, PENDING_CASE),
    )
    conn.commit()
    conn.close()


def approve_case(case_id, version_str):
    """Accept a draft: move its files to data/case_files and mark a new case Ongoing."""
    draft = approve_temp_version(case_id, version_str)
    if draft is not None:
        _set_status(case_id, ONGOING_CASE)
    return draft


def decline_case(case_id, version_str):
    """Decline a draft: delete it and mark a new case Rejected."""
    rejected = reject_temp_version(case_id, version_str)
    if rejected:
        _set_status(case_id, REJECTED_CASE)
    return rejected
