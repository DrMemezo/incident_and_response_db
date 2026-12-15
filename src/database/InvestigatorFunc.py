import os
import json
import shutil
import sqlite3
from src.utils import DATABASE_DIR, ROOT_DIR
from src.database.tempStorage_helper import (
    TEMP_DIR,
    APPROVED_DIR,
    list_temp_versions,
    approve_temp_version,
    reject_temp_version,
)
from src.database.FWfunc import get_current_major


# makes sure CaseFiles exists even if create_database.py hasn't created it yet
def ensure_case_files_table():
    conn = sqlite3.connect(DATABASE_DIR)
    cursor = conn.cursor()
    cursor.execute("""
        CREATE TABLE IF NOT EXISTS CaseFiles (
            case_id INTEGER NOT NULL,
            MajorVersion INTEGER,
            MinorVersion INTEGER,
            FilePath TEXT,
            FOREIGN KEY (case_id) REFERENCES Cases(case_id)
        );
    """)
    conn.commit()
    conn.close()


# returns a staff member's name (or "Staff <id>" if not found)
def get_staff_name(staff_id):
    conn = sqlite3.connect(DATABASE_DIR)
    cursor = conn.cursor()
    cursor.execute("SELECT Name FROM Staff WHERE id = ?", (staff_id,))
    row = cursor.fetchone()
    conn.close()
    if row is None:
        return f"Staff {staff_id}"
    return row[0]


# returns "Name (Title)" for display in case details and review screens
def get_staff_display(staff_id):
    conn = sqlite3.connect(DATABASE_DIR)
    cursor = conn.cursor()
    cursor.execute("SELECT Name, Title FROM Staff WHERE id = ?", (staff_id,))
    row = cursor.fetchone()
    conn.close()
    if row is None:
        return f"Staff {staff_id}"
    return f"{row[0]} ({row[1]})"


# helper: checks if a staff member is a Detective
def _is_detective(staff_id):
    conn = sqlite3.connect(DATABASE_DIR)
    cursor = conn.cursor()
    cursor.execute("SELECT Title FROM Staff WHERE id = ?", (staff_id,))
    row = cursor.fetchone()
    conn.close()
    if row is None:
        return False
    if row[0] == "Detective":
        return True
    return False


# returns list of (case_id, codename) for ongoing cases handled by this detective
def get_detective_active_cases(staff_id):
    conn = sqlite3.connect(DATABASE_DIR)
    cursor = conn.cursor()
    cursor.execute("""
        SELECT DISTINCT c.case_id, c.code
        FROM Cases c
        JOIN Alters a ON c.case_id = a.case_id
        WHERE a.staff_id = ? AND c.status = 'Ongoing'
        ORDER BY c.case_id
    """, (staff_id,))
    rows = cursor.fetchall()
    conn.close()
    return rows


# helper: copies newly attached files into data/case_files/case_<id>/ and inserts into CaseFiles
def _save_approved_files(cursor, case_id, major_ver, filepaths):
    if not filepaths:
        return

    approved_folder = os.path.join(APPROVED_DIR, f"case_{case_id}")
    os.makedirs(approved_folder, exist_ok=True)
    approved_abs = os.path.abspath(approved_folder)

    for raw_path in filepaths:
        path_str = str(raw_path)
        if not os.path.exists(path_str):
            print(f"Warning! File not found, skipping: {path_str}")
            continue

        filename = os.path.basename(path_str)
        # only copy if it is not already sitting inside data/case_files/case_<id>/
        if not os.path.abspath(path_str).startswith(approved_abs + os.sep):
            dst = os.path.join(approved_folder, filename)
            shutil.copy2(path_str, dst)
            rel_path = os.path.join("case_files", f"case_{case_id}", filename)
            cursor.execute(
                "INSERT INTO CaseFiles (case_id, MajorVersion, MinorVersion, FilePath) VALUES (?, ?, 0, ?)",
                (case_id, major_ver, rel_path),
            )


# detective or chief opens a brand-new Ongoing case immediately (version 1.0)
def CreateCase(staff_id, codename, time_of_incident, filepaths=None):
    # enforce max 2 active cases for detectives
    if _is_detective(staff_id) and len(get_detective_active_cases(staff_id)) >= 2:
        print("Error! A detective cannot take on more than 2 active cases at once.")
        return None

    ensure_case_files_table()

    conn = sqlite3.connect(DATABASE_DIR)
    cursor = conn.cursor()

    cursor.execute("SELECT case_id FROM Cases WHERE code = ?", (codename,))
    if cursor.fetchone() is not None:
        print(f"Error! Case codename '{codename}' already exists.")
        conn.close()
        return None

    cursor.execute(
        "INSERT INTO Cases (code, status, time_of_incident) VALUES (?, 'Ongoing', ?)",
        (codename, str(time_of_incident)),
    )

    case_id = cursor.lastrowid
    _save_approved_files(cursor, case_id, 1, filepaths)

    cursor.execute("INSERT INTO Alters (staff_id, case_id) VALUES (?, ?)", (staff_id, case_id))
    conn.commit()
    conn.close()
    return case_id


# detective or chief edits an existing case directly (creates the next major version)
def updateCaseMajor(case_id, staff_id, codename, time_of_incident, filepaths=None):
    ensure_case_files_table()
    current_major = get_current_major(case_id)
    if current_major is None:
        print(f"Error! Case {case_id} not found.")
        return None

    if current_major == 0:
        new_major = 1
    else:
        new_major = current_major + 1

    conn = sqlite3.connect(DATABASE_DIR)
    cursor = conn.cursor()

    cursor.execute("SELECT case_id FROM Cases WHERE code = ? AND case_id != ?", (codename, case_id))
    if cursor.fetchone() is not None:
        print(f"Error! Case codename '{codename}' already exists.")
        conn.close()
        return None

    cursor.execute(
        "UPDATE Cases SET code = ?, time_of_incident = ?, status = 'Ongoing' WHERE case_id = ?",
        (codename, str(time_of_incident), case_id),
    )

    _save_approved_files(cursor, case_id, new_major, filepaths)
    cursor.execute("INSERT INTO Alters (staff_id, case_id) VALUES (?, ?)", (staff_id, case_id))
    conn.commit()
    conn.close()
    return new_major


# detective or chief accepts a pending minor version from data/temp/ -> promotes to next major version
def acceptMinorVer(case_id, staff_id, version_str):
    ensure_case_files_table()

    conn = sqlite3.connect(DATABASE_DIR)
    cursor = conn.cursor()
    cursor.execute("SELECT status FROM Cases WHERE case_id = ?", (case_id,))
    row = cursor.fetchone()
    conn.close()

    if row is None:
        print(f"Error! Case {case_id} not found.")
        return None

    current_status = row[0]

    # accepting a new case (Awaiting -> Ongoing) counts toward a detective's 2-case limit
    if current_status == "Awaiting" and _is_detective(staff_id):
        if len(get_detective_active_cases(staff_id)) >= 2:
            print("Error! Detective already has 2 active cases.")
            return None

    draft = approve_temp_version(case_id, version_str)
    if draft is None:
        return None

    current_major = get_current_major(case_id)
    if current_status == "Awaiting":
        new_major = 1
    else:
        new_major = current_major + 1

    conn = sqlite3.connect(DATABASE_DIR)
    cursor = conn.cursor()

    cursor.execute(
        "UPDATE Cases SET code = ?, time_of_incident = ?, status = 'Ongoing' WHERE case_id = ?",
        (draft["codename"], draft["time_of_incident"], case_id),
    )

    for rel_path in draft["approved_files"]:
        cursor.execute(
            "INSERT INTO CaseFiles (case_id, MajorVersion, MinorVersion, FilePath) VALUES (?, ?, 0, ?)",
            (case_id, new_major, rel_path),
        )

    cursor.execute("INSERT INTO Alters (staff_id, case_id) VALUES (?, ?)", (staff_id, case_id))
    conn.commit()
    conn.close()
    return new_major


# detective or chief declines a pending minor version (deletes from data/temp/ and cleans up Awaiting case if 0.x)
def rejectMinorVer(case_id, version_str):
    ok = reject_temp_version(case_id, version_str)
    if not ok:
        return False

    # if a brand-new 0.x case request was rejected and no other 0.x drafts remain, remove the Awaiting row
    if str(version_str).startswith("0."):
        remaining = list_temp_versions(case_id)
        still_has_v0 = False
        for d in remaining:
            if d["major"] == 0:
                still_has_v0 = True
                break
        if not still_has_v0:
            conn = sqlite3.connect(DATABASE_DIR)
            cursor = conn.cursor()
            cursor.execute("DELETE FROM Cases WHERE case_id = ? AND status = 'Awaiting'", (case_id,))
            conn.commit()
            conn.close()

    return True


# returns list of (case_id, codename, status, version_str, time_of_incident) for ViewCases
def get_all_cases():
    conn = sqlite3.connect(DATABASE_DIR)
    cursor = conn.cursor()
    cursor.execute("SELECT case_id, code, status, time_of_incident FROM Cases ORDER BY case_id")
    rows = cursor.fetchall()
    conn.close()

    result = []
    for case_id, codename, status, time_of_incident in rows:
        if status == "Awaiting":
            drafts = list_temp_versions(case_id)
            if drafts:
                version_str = drafts[-1]["version"]
            else:
                version_str = "0.1"
        else:
            major = get_current_major(case_id)
            version_str = f"{major}.0"
        result.append((case_id, codename, status, version_str, time_of_incident))

    return result


# returns full paths to all approved files for a case
def get_case_files(case_id):
    ensure_case_files_table()
    conn = sqlite3.connect(DATABASE_DIR)
    cursor = conn.cursor()
    cursor.execute("SELECT FilePath FROM CaseFiles WHERE case_id = ? ORDER BY MajorVersion, rowid", (case_id,))
    rows = cursor.fetchall()
    conn.close()

    paths = []
    for (rel_path,) in rows:
        full_path = os.path.join(ROOT_DIR, "data", rel_path)
        paths.append(full_path)
    return paths


# returns a dictionary with everything CaseDetails needs for one case
def get_case_details(case_id):
    conn = sqlite3.connect(DATABASE_DIR)
    cursor = conn.cursor()
    cursor.execute("SELECT case_id, code, status, time_of_incident FROM Cases WHERE case_id = ?", (case_id,))
    case_row = cursor.fetchone()
    if case_row is None:
        conn.close()
        return None

    _, codename, status, time_of_incident = case_row
    major = get_current_major(case_id)

    # find detectives/chiefs and update history from Alters
    cursor.execute("""
        SELECT s.Name, s.Title, a.timestamp
        FROM Alters a
        JOIN Staff s ON a.staff_id = s.id
        WHERE a.case_id = ?
        ORDER BY a.rowid
    """, (case_id,))
    alters_rows = cursor.fetchall()
    conn.close()

    detectives = []
    updates = []
    ver_num = 1
    for name, title, ts in alters_rows:
        if title in ("Detective", "Chief") and name not in detectives:
            detectives.append(name)
        updates.append((f"{ver_num}.0", f"{name} ({title})", "Major version approved", "Accepted"))
        ver_num += 1

    # include any pending minor versions from data/temp/ at the top of the updates table
    pending_drafts = list_temp_versions(case_id)
    pending_updates = []
    for draft in pending_drafts:
        author = get_staff_display(draft["staff_id"])
        if draft["summary"]:
            msg = draft["summary"]
        else:
            msg = "Submitted edit for review"
        pending_updates.append((draft["version"], author, msg, "Pending"))

    updates.reverse()
    pending_updates.reverse()
    all_updates = pending_updates + updates

    if status == "Awaiting" and pending_drafts:
        version_str = pending_drafts[-1]["version"]
        filed_by = get_staff_display(pending_drafts[0]["staff_id"])
        last_updated = str(time_of_incident)
    else:
        version_str = f"{major}.0"
        if alters_rows:
            filed_by = f"{alters_rows[0][0]} ({alters_rows[0][1]})"
            last_updated = str(alters_rows[-1][2])
        else:
            filed_by = "Unknown"
            last_updated = str(time_of_incident)

    return {
        "case_id": case_id,
        "codename": codename,
        "status": status,
        "time_of_incident": time_of_incident,
        "major": major,
        "version": version_str,
        "detectives": detectives,
        "filed_by": filed_by,
        "last_updated": last_updated,
        "files": get_case_files(case_id),
        "suspects": get_case_suspects(case_id),
        "updates": all_updates,
    }


# returns all pending new case requests (for RequestsInbox)
def get_pending_new_cases():
    drafts = list_temp_versions()
    new_cases = []
    for draft in drafts:
        if draft["major"] == 0:
            draft["author_name"] = get_staff_name(draft["staff_id"])
            new_cases.append(draft)
    return new_cases


# returns all pending case change requests where major >= 1 (for RequestsInbox)
def get_pending_case_changes():
    drafts = list_temp_versions()
    changes = []
    for draft in drafts:
        if draft["major"] > 0:
            draft["author_name"] = get_staff_name(draft["staff_id"])
            changes.append(draft)
    return changes


# helper: checks whether Ali has updated the Suspect table to use 'codename' yet
def _suspect_uses_codename(cursor):
    cursor.execute("PRAGMA table_info(Suspect)")
    cols = []
    for row in cursor.fetchall():
        cols.append(row[1].lower())
    return "codename" in cols


# creates an approved suspect immediately and links it to any chosen cases
def createSuspect(
    codename,
    guilty=False,
    unapprehendable=False,
    description="",
    photo_bytes=None,
    linked_case_ids=None,
):
    if linked_case_ids is None:
        linked_case_ids = []

    # only guilty human suspects can be 'At large'
    if not guilty or unapprehendable:
        apprehended = None
    else:
        apprehended = "At large"

    conn = sqlite3.connect(DATABASE_DIR)
    cursor = conn.cursor()

    if _suspect_uses_codename(cursor):
        cursor.execute(
            "INSERT INTO Suspect (codename, description, Photo, Guilty, Apprehended) VALUES (?, ?, ?, ?, ?)",
            (codename, description, photo_bytes, int(bool(guilty)), apprehended),
        )
    else:
        # fallback matching current DDL (first_name, last_name, alias, date_of_birth, Apprehended, Guilty, Photo)
        cursor.execute(
            """INSERT INTO Suspect (first_name, last_name, alias, date_of_birth, Apprehended, Guilty, Photo)
               VALUES (?, ?, ?, NULL, ?, ?, ?)""",
            (codename, "", description, apprehended, int(bool(guilty)), photo_bytes),
        )

    suspect_id = cursor.lastrowid
    for case_id in linked_case_ids:
        cursor.execute(
            "INSERT OR IGNORE INTO Linked (case_id, suspect_id) VALUES (?, ?)",
            (int(case_id), suspect_id),
        )

    conn.commit()
    conn.close()
    return suspect_id


# returns all suspects in the database as simple dictionaries
def get_all_suspects():
    conn = sqlite3.connect(DATABASE_DIR)
    cursor = conn.cursor()

    if _suspect_uses_codename(cursor):
        cursor.execute("SELECT suspect_id, codename, description, Guilty, Apprehended, Photo FROM Suspect ORDER BY suspect_id")
    else:
        cursor.execute("SELECT suspect_id, first_name, alias, Guilty, Apprehended, Photo FROM Suspect ORDER BY suspect_id")

    rows = cursor.fetchall()
    conn.close()

    suspects = []
    for s_id, codename, desc, guilty, apprehended, photo in rows:
        if desc is None:
            desc = ""
        suspects.append({
            "suspect_id": s_id,
            "codename": codename,
            "description": desc,
            "guilty": bool(guilty),
            "apprehended": apprehended,
            "photo": photo,
        })
    return suspects


# formats (codename, guilty_text, apprehended_text) rows for CaseDetails
def get_case_suspects(case_id):
    conn = sqlite3.connect(DATABASE_DIR)
    cursor = conn.cursor()

    if _suspect_uses_codename(cursor):
        name_col = "s.codename"
    else:
        name_col = "s.first_name"

    cursor.execute(f"""
        SELECT {name_col}, s.Guilty, s.Apprehended
        FROM Suspect s
        JOIN Linked l ON s.suspect_id = l.suspect_id
        WHERE l.case_id = ?
        ORDER BY s.suspect_id
    """, (case_id,))
    rows = cursor.fetchall()
    conn.close()

    result = []
    for codename, guilty, apprehended in rows:
        if guilty:
            guilty_text = "Guilty"
        else:
            guilty_text = "Not guilty"

        if apprehended is None:
            if guilty:
                app_text = "N/A"
            else:
                app_text = "\u2014"
        elif str(apprehended).lower() in ("true", "1", "in custody"):
            app_text = "In custody"
        else:
            app_text = "At large"
        result.append((codename, guilty_text, app_text))

    return result


# links an existing suspect to a case in the Linked table
def LinkSuspectCase(case_id, suspect_id):
    conn = sqlite3.connect(DATABASE_DIR)
    cursor = conn.cursor()
    cursor.execute(
        "INSERT OR IGNORE INTO Linked (case_id, suspect_id) VALUES (?, ?)",
        (case_id, suspect_id),
    )
    conn.commit()
    conn.close()


# updates whether a suspect is guilty or not guilty
def updateGuiltiness(suspect_id, guilty_status):
    conn = sqlite3.connect(DATABASE_DIR)
    cursor = conn.cursor()

    if guilty_status == "Guilty":
        cursor.execute("UPDATE Suspect SET Guilty = 1 WHERE suspect_id = ?", (suspect_id,))
    elif guilty_status == "Not Guilty":
        cursor.execute("UPDATE Suspect SET Guilty = 0 WHERE suspect_id = ?", (suspect_id,))
    else:
        cursor.execute("UPDATE Suspect SET Guilty = NULL WHERE suspect_id = ?", (suspect_id,))

    conn.commit()
    conn.close()


# returns all pending suspect requests stored by fieldworkers in data/temp/suspect_requests/
def list_suspect_requests():
    req_root = os.path.join(TEMP_DIR, "suspect_requests")
    results = []
    if not os.path.exists(req_root):
        return results

    conn = sqlite3.connect(DATABASE_DIR)
    cursor = conn.cursor()

    for folder in sorted(os.listdir(req_root)):
        folder_path = os.path.join(req_root, folder)
        req_path = os.path.join(folder_path, "request.json")
        if not os.path.exists(req_path):
            continue

        with open(req_path, "r") as f:
            data = json.load(f)

        photo_bytes = None
        photo_path = os.path.join(folder_path, "photo.png")
        if os.path.exists(photo_path):
            with open(photo_path, "rb") as pf:
                photo_bytes = pf.read()

        if data.get("linked_case_ids"):
            case_id = data["linked_case_ids"][0]
        else:
            case_id = 0
        case_name = "Unlinked"
        if case_id:
            cursor.execute("SELECT code FROM Cases WHERE case_id = ?", (case_id,))
            c_row = cursor.fetchone()
            if c_row is not None:
                case_name = c_row[0]

        data["photo"] = photo_bytes
        data["case_id"] = case_id
        data["case_name"] = case_name
        data["author_name"] = get_staff_name(data["staff_id"])
        data["requested_by"] = get_staff_display(data["staff_id"])
        results.append(data)

    conn.close()
    return results


# detective or chief approves a fieldworker's suspect request; inserts into Suspect and deletes temp folder
def accept_suspect_request(request_id):
    req_folder = os.path.join(TEMP_DIR, "suspect_requests", f"req_{request_id}")
    req_path = os.path.join(req_folder, "request.json")
    if not os.path.exists(req_path):
        print(f"Error! Suspect request {request_id} not found.")
        return None

    with open(req_path, "r") as f:
        data = json.load(f)

    photo_bytes = None
    photo_path = os.path.join(req_folder, "photo.png")
    if os.path.exists(photo_path):
        with open(photo_path, "rb") as pf:
            photo_bytes = pf.read()

    suspect_id = createSuspect(
        codename=data["codename"],
        guilty=data["guilty"],
        unapprehendable=data["unapprehendable"],
        description=data["description"],
        photo_bytes=photo_bytes,
        linked_case_ids=data.get("linked_case_ids", []),
    )

    shutil.rmtree(req_folder)
    return suspect_id



# detective or chief rejects a fieldworker's suspect request; deletes temp folder
def reject_suspect_request(request_id):
    req_folder = os.path.join(TEMP_DIR, "suspect_requests", f"req_{request_id}")
    if not os.path.exists(req_folder):
        print(f"Error! Suspect request {request_id} not found.")
        return False

    shutil.rmtree(req_folder)
    return True
