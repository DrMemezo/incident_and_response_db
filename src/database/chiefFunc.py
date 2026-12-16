from src.utils import DATABASE_DIR, get_pass_hash, PENDING, ACCEPTED, REJECTED
import sqlite3

def get_pending_reg_requests():
    """ Returns (id, Name, Title, CreatedAt) tuples. CreatedAt is None for old rows."""
    with sqlite3.connect(DATABASE_DIR) as conn:
        cursor = conn.cursor()

        # Also read when each application was sent.
        cursor.execute(""" 
            SELECT id, Name, Title, CreatedAt FROM Staff WHERE RegistrationStatus = ?
        """, (PENDING,))

        if (x := cursor.fetchall()):
            return x 
        else:
            return []


def accept_requestChief(to_add, chief_id=None):
    # Accept a pending registration and record which chief accepted it.
    conn = sqlite3.connect(DATABASE_DIR)
    cursor = conn.cursor()

    cursor.execute(
        "UPDATE Staff SET registrationstatus = 'Accepted', ApprovedBy = ? "
        "WHERE registrationstatus = 'Pending' AND id = ?",
        (chief_id, to_add),
    )
    conn.commit()
    conn.close()

def get_id_by_name(name:str):
    conn = sqlite3.connect(DATABASE_DIR)
    cursor = conn.cursor()

    cursor.execute("SELECT id FROM Staff  WHERE registrationstatus = 'Pending' AND Name = ?", (name,))
    x = cursor.fetchone()
    conn.close()

    return x[0] if x else None

def reject_requestChief(to_reject):
    conn = sqlite3.connect(DATABASE_DIR)
    cursor = conn.cursor()

    cursor.execute("UPDATE Staff SET registrationstatus = 'Rejected' WHERE registrationstatus = 'Pending' AND id = ?", (to_reject,))
    conn.commit()
    conn.close()

def delete_staffChief(to_delete):
    conn = sqlite3.connect(DATABASE_DIR)
    cursor = conn.cursor()


    cursor.execute("DELETE FROM Staff WHERE ID = ?", (to_delete,))
    conn.commit()
    conn.close()

def closeCaseChief(to_close):
    # Close a case by its case_id (the column is case_id, not id).
    conn = sqlite3.connect(DATABASE_DIR)
    cursor = conn.cursor()

    cursor.execute("UPDATE Cases SET status = 'Closed' WHERE case_id = ?", (to_close,))
    conn.commit()
    conn.close()

def get_staff_name(staff_id):
    """Return "Name (Title)" for a staff id, or "Unknown" if there is no such staff."""
    conn = sqlite3.connect(DATABASE_DIR)
    cursor = conn.cursor()
    cursor.execute("SELECT Name, Title FROM Staff WHERE id = ?", (staff_id,))
    row = cursor.fetchone()
    conn.close()
    if row is None:
        return "Unknown"
    return f"{row[0]} ({row[1]})"


# ---- Assign and resolve (Chief) ----

def get_unassigned_cases():
    # Ongoing cases that no detective has been assigned to yet.
    conn = sqlite3.connect(DATABASE_DIR)
    cursor = conn.cursor()
    cursor.execute("""
        SELECT c.case_id, c.code, c.status, c.time_of_incident
        FROM Cases c
        WHERE c.status = 'Ongoing'
          AND NOT EXISTS (
              SELECT 1 FROM Alters a
              JOIN Staff s ON s.id = a.staff_id
              WHERE a.case_id = c.case_id AND s.Title = 'Detective'
          )
        ORDER BY c.case_id
    """)
    rows = cursor.fetchall()
    conn.close()
    return rows


def get_free_detectives(max_active=2):
    # Accepted detectives who have fewer than max_active ongoing cases.
    conn = sqlite3.connect(DATABASE_DIR)
    cursor = conn.cursor()
    cursor.execute("""
        SELECT s.id, s.Name
        FROM Staff s
        WHERE s.Title = 'Detective' AND s.RegistrationStatus = 'Accepted'
          AND (
              SELECT COUNT(DISTINCT c.case_id)
              FROM Cases c
              JOIN Alters a ON a.case_id = c.case_id
              WHERE a.staff_id = s.id AND c.status = 'Ongoing'
          ) < ?
        ORDER BY s.Name
    """, (max_active,))
    rows = cursor.fetchall()
    conn.close()
    return rows


def assign_detective(case_id, staff_id):
    # Assigning means recording the detective in Alters, which the detective dashboard reads.
    conn = sqlite3.connect(DATABASE_DIR)
    cursor = conn.cursor()
    cursor.execute("INSERT INTO Alters (staff_id, case_id) VALUES (?, ?)", (staff_id, case_id))
    conn.commit()
    conn.close()


def get_ongoing_cases():
    # Ongoing cases the chief can resolve: (case_id, codename).
    conn = sqlite3.connect(DATABASE_DIR)
    cursor = conn.cursor()
    cursor.execute("SELECT case_id, code FROM Cases WHERE status = 'Ongoing' ORDER BY case_id")
    rows = cursor.fetchall()
    conn.close()
    return rows


def get_case_suspects_raw(case_id):
    # Raw (name, Guilty, Apprehended) rows for the suspects linked to a case.
    conn = sqlite3.connect(DATABASE_DIR)
    cursor = conn.cursor()
    cursor.execute("PRAGMA table_info(Suspect)")
    columns = [row[1] for row in cursor.fetchall()]
    name_col = "s.codename" if "codename" in columns else "s.first_name"
    cursor.execute(f"""
        SELECT {name_col}, s.Guilty, s.Apprehended
        FROM Suspect s
        JOIN Linked l ON s.suspect_id = l.suspect_id
        WHERE l.case_id = ?
        ORDER BY s.suspect_id
    """, (case_id,))
    rows = cursor.fetchall()
    conn.close()
    return rows


def case_can_close(case_id):
    # A case cannot close while a linked guilty human suspect is still at large.
    # Non-humans have no apprehension status, so they never block closing.
    conn = sqlite3.connect(DATABASE_DIR)
    cursor = conn.cursor()
    cursor.execute("""
        SELECT COUNT(*)
        FROM Suspect s
        JOIN Linked l ON s.suspect_id = l.suspect_id
        WHERE l.case_id = ? AND s.Guilty = 1 AND s.Apprehended = 'At large'
    """, (case_id,))
    blocking = cursor.fetchone()[0]
    conn.close()
    return blocking == 0


def close_case(case_id, summary):
    # Close the case and store the resolution summary.
    conn = sqlite3.connect(DATABASE_DIR)
    cursor = conn.cursor()
    cursor.execute("PRAGMA table_info(Cases)")
    columns = [row[1] for row in cursor.fetchall()]
    if "summary" not in columns:
        cursor.execute("ALTER TABLE Cases ADD COLUMN summary TEXT")
    cursor.execute(
        "UPDATE Cases SET status = 'Closed', summary = ? WHERE case_id = ?",
        (summary, case_id),
    )
    conn.commit()
    conn.close()

