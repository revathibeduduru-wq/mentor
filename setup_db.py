import sqlite3
from werkzeug.security import generate_password_hash

# Connect to database (creates file if not exists)
conn = sqlite3.connect("mentor.db")
cur = conn.cursor()

# Drop tables if already exist (optional, for fresh setup)
cur.execute("DROP TABLE IF EXISTS users")
cur.execute("DROP TABLE IF EXISTS mentees")
cur.execute("DROP TABLE IF EXISTS meetings")
cur.execute("DROP TABLE IF EXISTS performance")

# Create users table
cur.execute("""
CREATE TABLE users (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    name TEXT,
    email TEXT UNIQUE,
    password TEXT,
    role TEXT
)
""")

# Create mentees table
cur.execute("""
CREATE TABLE mentees (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    name TEXT,
    mentor_id INTEGER,
    FOREIGN KEY (mentor_id) REFERENCES users(id)
)
""")

# Create meetings table
cur.execute("""
CREATE TABLE meetings (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    mentee_id INTEGER,
    date TEXT,
    notes TEXT,
    FOREIGN KEY (mentee_id) REFERENCES mentees(id)
)
""")

# Create performance table
cur.execute("""
CREATE TABLE performance (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    mentee_id INTEGER,
    subject TEXT,
    score INTEGER,
    FOREIGN KEY (mentee_id) REFERENCES mentees(id)
)
""")

# Insert sample mentor (with hashed password)
mentor_password = generate_password_hash("password123")

cur.execute("""
INSERT INTO users (name, email, password, role)
VALUES (?, ?, ?, ?)
""", ("Mentor One", "mentor@test.com", mentor_password, "mentor"))

# Insert sample mentee
cur.execute("""
INSERT INTO mentees (name, mentor_id)
VALUES (?, ?)
""", ("Student One", 1))

# Insert sample performance
cur.execute("""
INSERT INTO performance (mentee_id, subject, score)
VALUES (?, ?, ?)
""", (1, "Maths", 85))

# Save changes
conn.commit()
conn.close()

print("✅ mentor.db created successfully!")