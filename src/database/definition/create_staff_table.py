from src.utils import DATABASE_DIR
import sqlite3

# ApprovedBy holds the id of the chief who accepted the registration.
# CreatedAt holds when the registration was sent.
def create_staff_table():

  conn = sqlite3.connect(DATABASE_DIR)
  cursor = conn.cursor()

  cursor.execute("""
        CREATE TABLE IF NOT EXISTS Staff (
            id INTEGER PRIMARY KEY AUTOINCREMENT,
            Name TEXT NOT NULL,
            Title TEXT NOT NULL,
            PasswordHash TEXT NOT NULL,
            RegistrationStatus TEXT NOT NULL,
            CreatedAt TEXT,
            ApprovedBy INTEGER
        )
    """)
  # Older databases lack ApprovedBy, so add it if it is missing.
  cursor.execute("PRAGMA table_info(Staff)")
  if "ApprovedBy" not in [row[1] for row in cursor.fetchall()]:
      cursor.execute("ALTER TABLE Staff ADD COLUMN ApprovedBy INTEGER")
  conn.commit()
  conn.close()