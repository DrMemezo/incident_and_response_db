import os
import json
import sqlite3
import datetime
from src.utils import DATABASE_DIR
from src.database.tempStorage_helper import (
    TEMP_DIR,
    APPROVED_DIR,
    save_temp_version,
    list_temp_versions,
)


# helper: finds a case's current major version (0 if still Awaiting, otherwise 1, 2, 3...)
def get_current_major(case_id):
    conn = sqlite3.connect(DATABASE_DIR)
    cursor = conn.cursor()

    cursor.execute("SELECT status FROM Cases WHERE case_id = ?", (case_id,))
    row = cursor.fetchone()
    if row is None:
        conn.close()
        return None

    status = row[0]
    if status == "Awaiting":
        conn.close()
        return 0

    # count how many major-version approvals/edits exist in Alters
    cursor.execute("SELECT COUNT(*) FROM Alters WHERE case_id = ?", (case_id,))
    alters_count = cursor.fetchone()[0]

    # also check CaseFiles in case files have a higher MajorVersion
    max_file_major = 0
    cursor.execute("SELECT name FROM sqlite_master WHERE type='table' AND name='CaseFiles'")
    if cursor.fetchone() is not None:
        cursor.execute("SELECT MAX(MajorVersion) FROM CaseFiles WHERE case_id = ?", (case_id,))
        max_row = cursor.fetchone()
        if max_row is not None and max_row[0] is not None:
            max_file_major = int(max_row[0])

    conn.close()
    return max(1, alters_count, max_file_major)


# fieldworker requests to open a brand-new case (creates Awaiting case in data/temp/)
def submitTempCase(staff_id, codename, time_of_incident, filepaths=None, summary=""):
    conn = sqlite3.connect(DATABASE_DIR)
    cursor = conn.cursor()

    cursor.execute("SELECT case_id FROM Cases WHERE code = ?", (codename,))
    if cursor.fetchone() is not None:
        print(f"Error! Case codename '{codename}' already exists.")
        conn.close()
        return None

    cursor.execute(
        "INSERT INTO Cases (code, status, time_of_incident) VALUES (?, 'Awaiting', ?)",
        (codename, str(time_of_incident)),
    )

    case_id = cursor.lastrowid

    # save the uploaded files and draft.json into data/temp/
    draft = save_temp_version(case_id, 0, staff_id, codename, time_of_incident, filepaths, summary)
    if draft is None:
        # if a file path was invalid, cancel the insert so we don't leave a broken case row
        conn.rollback()
        conn.close()
        return None

    conn.commit()
    conn.close()
    return draft


# fieldworker submits an edit to an existing case (saved as a minor version in data/temp/)
def submitMinorVer(case_id, staff_id, codename=None, time_of_incident=None, filepaths=None, summary=""):
    conn = sqlite3.connect(DATABASE_DIR)
    cursor = conn.cursor()

    cursor.execute("SELECT code, time_of_incident FROM Cases WHERE case_id = ?", (case_id,))
    row = cursor.fetchone()
    conn.close()

    if row is None:
        print(f"Error! Case {case_id} does not exist.")
        return None

    # if the fieldworker didn't change codename or time, keep the current case values
    if codename is None:
        codename = row[0]
    if time_of_incident is None:
        time_of_incident = row[1]

    # skip files that are already stored in data/case_files/ so we only stage newly added files
    new_files = []
    if filepaths is not None:
        approved_case_folder = os.path.abspath(os.path.join(APPROVED_DIR, f"case_{case_id}"))
        for path in filepaths:
            path_str = str(path)
            if os.path.abspath(path_str).startswith(approved_case_folder + os.sep):
                continue
            new_files.append(path_str)

    major_ver = get_current_major(case_id)
    draft = save_temp_version(case_id, major_ver, staff_id, codename, time_of_incident, new_files, summary)
    return draft


# links an existing suspect to a case in the Linked table
def LinkSuspectCase(case_id, suspect_id):
    conn = sqlite3.connect(DATABASE_DIR)
    cursor = conn.cursor()

    cursor.execute(
        "SELECT 1 FROM Linked WHERE case_id = ? AND suspect_id = ?",
        (case_id, suspect_id),
    )
    if cursor.fetchone() is None:
        cursor.execute(
            "INSERT INTO Linked (case_id, suspect_id) VALUES (?, ?)",
            (case_id, suspect_id),
        )
    conn.commit()
    conn.close()


# returns all pending case/edit temp drafts submitted by a specific fieldworker
def get_fw_requests(staff_id):
    all_drafts = list_temp_versions()
    my_drafts = []

    for draft in all_drafts:
        if draft["staff_id"] == staff_id:
            my_drafts.append(draft)

    return my_drafts


# helper: finds the next integer ID for suspect requests stored in data/temp/suspect_requests/
def _get_next_suspect_request_id():
    req_root = os.path.join(TEMP_DIR, "suspect_requests")
    if not os.path.exists(req_root):
        return 1

    highest = 0
    for folder in os.listdir(req_root):
        if folder.startswith("req_"):
            part = folder.split("_")[1]
            if part.isdigit():
                num = int(part)
                if num > highest:
                    highest = num
    return highest + 1


# fieldworker submits a request to create a new suspect (saved in data/temp/suspect_requests/)
def createSuspectRequest(
    staff_id,
    codename,
    guilty=False,
    unapprehendable=False,
    description="",
    photo_bytes=None,
    linked_case_ids=None,
):
    if linked_case_ids is None:
        linked_case_ids = []

    req_id = _get_next_suspect_request_id()
    req_folder = os.path.join(TEMP_DIR, "suspect_requests", f"req_{req_id}")
    os.makedirs(req_folder, exist_ok=True)

    has_photo = False
    if photo_bytes:
        photo_path = os.path.join(req_folder, "photo.png")
        with open(photo_path, "wb") as f:
            f.write(photo_bytes)
        has_photo = True

    clean_case_ids = []
    for cid in linked_case_ids:
        clean_case_ids.append(int(cid))

    req_data = {
        "request_id": req_id,
        "staff_id": staff_id,
        "codename": codename,
        "guilty": bool(guilty),
        "unapprehendable": bool(unapprehendable),
        "description": description,
        "has_photo": has_photo,
        "linked_case_ids": clean_case_ids,
        "created_at": datetime.datetime.now().strftime("%d/%m/%Y %H:%M"),
    }

    req_path = os.path.join(req_folder, "request.json")
    with open(req_path, "w") as f:
        json.dump(req_data, f, indent=2)

    return req_data


# returns all pending suspect creation requests submitted by a specific fieldworker
def get_fw_suspect_requests(staff_id):
    req_root = os.path.join(TEMP_DIR, "suspect_requests")
    results = []
    if not os.path.exists(req_root):
        return results

    for folder in sorted(os.listdir(req_root)):
        req_path = os.path.join(req_root, folder, "request.json")
        if os.path.exists(req_path):
            with open(req_path, "r") as f:
                data = json.load(f)
            if data.get("staff_id") == staff_id:
                results.append(data)

    return results
