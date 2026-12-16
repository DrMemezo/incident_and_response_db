# Database functions for the Warden: filing arrests, linking them to cases,
# and reading them back. Arrests and suspects are connected through
# ArrestSuspect, so an arrest knows which suspect it is for.
from src.utils import DATABASE_DIR
import sqlite3

IN_CUSTODY = "In custody"
AT_LARGE = "At large"


def _ensure_schema(cursor):
    # Create the warden tables if they are missing, and add new columns to
    # older databases. Safe to run every time.
    cursor.execute("""
        CREATE TABLE IF NOT EXISTS Arrested (
            arrested_id INTEGER PRIMARY KEY AUTOINCREMENT,
            Name TEXT NOT NULL,
            Ethnicity VARCHAR,
            Height Float,
            Weight Float,
            Front_Profile BLOB,
            Side_Profile BLOB,
            arrest_date TIMESTAMP DEFAULT CURRENT_TIMESTAMP
        )
    """)
    cursor.execute("""
        CREATE TABLE IF NOT EXISTS ArrestFromCase (
            arrested_id INTEGER NOT NULL,
            case_id INTEGER NOT NULL,
            PRIMARY KEY (arrested_id, case_id)
        )
    """)
    # Which suspect(s) an arrest is for.
    cursor.execute("""
        CREATE TABLE IF NOT EXISTS ArrestSuspect (
            arrested_id INTEGER NOT NULL,
            suspect_id INTEGER NOT NULL,
            PRIMARY KEY (arrested_id, suspect_id)
        )
    """)
    # Newer columns: who filed the arrest, and what for.
    cursor.execute("PRAGMA table_info(Arrested)")
    columns = [row[1] for row in cursor.fetchall()]
    if "filed_by" not in columns:
        cursor.execute("ALTER TABLE Arrested ADD COLUMN filed_by INTEGER")
    if "arrested_for" not in columns:
        cursor.execute("ALTER TABLE Arrested ADD COLUMN arrested_for TEXT")


def _suspect_name_column(cursor):
    # Suspects are named by codename in the newer schema, first_name in the old one.
    cursor.execute("PRAGMA table_info(Suspect)")
    columns = [row[1] for row in cursor.fetchall()]
    return "codename" if "codename" in columns else "first_name"


def _link(cursor, arrest_id, case_id, suspect_id):
    # Record one case and suspect for an arrest, and mark the suspect in custody.
    cursor.execute("INSERT OR IGNORE INTO ArrestFromCase (arrested_id, case_id) VALUES (?, ?)",
                   (arrest_id, case_id))
    cursor.execute("INSERT OR IGNORE INTO ArrestSuspect (arrested_id, suspect_id) VALUES (?, ?)",
                   (arrest_id, suspect_id))
    cursor.execute("UPDATE Suspect SET Apprehended = ? WHERE suspect_id = ?",
                   (IN_CUSTODY, suspect_id))


def save_arrest(filed_by, name, ethnicity, arrest_time, height_cm, weight_kg,
                arrested_for, front_photo, side_photo, case_suspect_pairs):
    # Save a new arrest and link it to its (case_id, suspect_id) pairs.
    # Returns the new arrest's id.
    conn = sqlite3.connect(DATABASE_DIR)
    cursor = conn.cursor()
    _ensure_schema(cursor)

    cursor.execute("""
        INSERT INTO Arrested (Name, Ethnicity, Height, Weight, Front_Profile,
                              Side_Profile, arrest_date, filed_by, arrested_for)
        VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?)
    """, (name, ethnicity, height_cm, weight_kg, front_photo, side_photo,
          arrest_time.isoformat(), filed_by, arrested_for))
    arrest_id = cursor.lastrowid

    for case_id, suspect_id in case_suspect_pairs:
        _link(cursor, arrest_id, case_id, suspect_id)

    conn.commit()
    conn.close()
    return arrest_id


def link_arrest_to_case(arrest_id, case_id, suspect_id):
    # Add another case to an existing arrest.
    conn = sqlite3.connect(DATABASE_DIR)
    cursor = conn.cursor()
    _ensure_schema(cursor)
    _link(cursor, arrest_id, case_id, suspect_id)
    conn.commit()
    conn.close()


def get_at_large_suspects_by_case(case_id):
    # Guilty human suspects linked to the case who are still at large.
    # Returns (suspect_id, name) pairs.
    conn = sqlite3.connect(DATABASE_DIR)
    cursor = conn.cursor()
    name_col = _suspect_name_column(cursor)
    cursor.execute(f"""
        SELECT s.suspect_id, {name_col}
        FROM Suspect s
        JOIN Linked l ON s.suspect_id = l.suspect_id
        WHERE l.case_id = ? AND s.Guilty = 1 AND s.Apprehended = ?
        ORDER BY s.suspect_id
    """, (case_id, AT_LARGE))
    rows = cursor.fetchall()
    conn.close()
    return rows


def get_linkable_cases():
    # Ongoing cases that still have an at-large suspect.
    # Returns (case_id, codename, [(suspect_id, name), ...]) for each case.
    conn = sqlite3.connect(DATABASE_DIR)
    cursor = conn.cursor()
    cursor.execute("SELECT case_id, code FROM Cases WHERE status = 'Ongoing' ORDER BY case_id")
    cases = cursor.fetchall()
    conn.close()

    result = []
    for case_id, codename in cases:
        suspects = get_at_large_suspects_by_case(case_id)
        if suspects:
            result.append((case_id, codename, suspects))
    return result


def get_all_arrests():
    # One row per arrest: (arrest_id, name, ethnicity, arrest_date, linked_case_count).
    conn = sqlite3.connect(DATABASE_DIR)
    cursor = conn.cursor()
    _ensure_schema(cursor)
    cursor.execute("""
        SELECT a.arrested_id, a.Name, a.Ethnicity, a.arrest_date,
               (SELECT COUNT(*) FROM ArrestFromCase f WHERE f.arrested_id = a.arrested_id)
        FROM Arrested a
        ORDER BY a.arrested_id
    """)
    rows = cursor.fetchall()
    conn.close()
    return rows


def get_arrest_details(arrest_id):
    # Everything the details screen needs, or None if the arrest doesn't exist.
    conn = sqlite3.connect(DATABASE_DIR)
    cursor = conn.cursor()
    _ensure_schema(cursor)

    cursor.execute("""
        SELECT Name, Ethnicity, Height, Weight, arrest_date, filed_by,
               Front_Profile, Side_Profile
        FROM Arrested WHERE arrested_id = ?
    """, (arrest_id,))
    row = cursor.fetchone()
    if row is None:
        conn.close()
        return None
    name, ethnicity, height, weight, arrest_date, filed_by, front, side = row

    # Who filed it.
    cursor.execute("SELECT Name FROM Staff WHERE id = ?", (filed_by,))
    staff = cursor.fetchone()
    filed_by_name = staff[0] if staff else "Unknown"

    # The suspects this arrest is for, shown against every linked case.
    name_col = _suspect_name_column(cursor)
    cursor.execute(f"""
        SELECT s.{name_col} FROM ArrestSuspect a
        JOIN Suspect s ON s.suspect_id = a.suspect_id
        WHERE a.arrested_id = ?
        ORDER BY s.suspect_id
    """, (arrest_id,))
    suspect_names = ", ".join(r[0] for r in cursor.fetchall())

    cursor.execute("""
        SELECT c.case_id, c.code, c.status
        FROM ArrestFromCase f
        JOIN Cases c ON c.case_id = f.case_id
        WHERE f.arrested_id = ?
        ORDER BY c.case_id
    """, (arrest_id,))
    cases = [(case_id, code, suspect_names, status)
             for case_id, code, status in cursor.fetchall()]
    conn.close()

    return {
        "name": name,
        "ethnicity": ethnicity or "",
        "height": int(height or 0),
        "weight": int(weight or 0),
        "arrest_time": arrest_date,
        "filed_by": filed_by_name,
        "front": front,
        "side": side,
        "cases": cases,
        "case_ids": [c[0] for c in cases],
    }


def get_warden_arrest_count(staff_id):
    # How many arrests this warden has filed.
    conn = sqlite3.connect(DATABASE_DIR)
    cursor = conn.cursor()
    _ensure_schema(cursor)
    cursor.execute("SELECT COUNT(*) FROM Arrested WHERE filed_by = ?", (staff_id,))
    count = cursor.fetchone()[0]
    conn.close()
    return count
