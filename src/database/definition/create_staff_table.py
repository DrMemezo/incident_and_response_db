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
  # Older databases were made before these columns existed, and
  # CREATE TABLE IF NOT EXISTS won't add them. Add any that are missing.
  cursor.execute("PRAGMA table_info(Staff)")
  existing = [row[1] for row in cursor.fetchall()]
  for column, column_type in (("CreatedAt", "TEXT"), ("ApprovedBy", "INTEGER")):
      if column not in existing:
          cursor.execute(f"ALTER TABLE Staff ADD COLUMN {column} {column_type}")
  conn.commit()
  conn.close()