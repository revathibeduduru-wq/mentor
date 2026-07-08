from flask import Flask, request, jsonify, send_file
import sqlite3, datetime, json
from werkzeug.security import check_password_hash, generate_password_hash

app = Flask(__name__)

def get_db():
    conn = sqlite3.connect("mentor.db")
    conn.row_factory = sqlite3.Row
    return conn

def init_db():
    conn = get_db()
    cur = conn.cursor()

    cur.execute("""CREATE TABLE IF NOT EXISTS users (
        id       INTEGER PRIMARY KEY AUTOINCREMENT,
        name     TEXT,
        email    TEXT UNIQUE,
        password TEXT,
        role     TEXT,
        college  TEXT DEFAULT ''
    )""")

    cur.execute("""CREATE TABLE IF NOT EXISTS faculty_registrations (
        id             INTEGER PRIMARY KEY AUTOINCREMENT,
        mentor_id      TEXT UNIQUE,
        name           TEXT,
        email          TEXT UNIQUE,
        password       TEXT,
        plain_password TEXT,
        college        TEXT,
        registered_at  TEXT,
        batches_json   TEXT DEFAULT '[]',
        students_json  TEXT DEFAULT '{}'
    )""")

    # Reviews table
    cur.execute("""CREATE TABLE IF NOT EXISTS reviews (
        id             INTEGER PRIMARY KEY AUTOINCREMENT,
        mentor_id      TEXT,
        mentor_name    TEXT,
        college        TEXT,
        rating         INTEGER,
        review_text    TEXT,
        reviewer_name  TEXT,
        reviewer_email TEXT,
        submitted_at   TEXT
    )""")

    # Safe column additions for old DBs
    for col, default in [
        ("plain_password", "''"),
        ("batches_json",   "'[]'"),
        ("students_json",  "'{}'")
    ]:
        try:
            cur.execute(f"ALTER TABLE faculty_registrations ADD COLUMN {col} TEXT DEFAULT {default}")
        except Exception:
            pass

    cur.execute("SELECT id FROM users WHERE role='admin'")
    if not cur.fetchone():
        cur.execute("INSERT INTO users (name,email,password,role) VALUES (?,?,?,?)",
                    ("Admin", "admin@college.com", generate_password_hash("admin123"), "admin"))
        print("Default admin created  ->  admin@college.com / admin123")

    conn.commit()
    conn.close()

# ── Static pages ─────────────────────────────────────────────
@app.route("/")
def home(): return send_file("index.html")

@app.route("/admin-panel")
def admin_panel(): return send_file("admin.html")

# ── Register OR Update faculty ────────────────────────────────
@app.route("/register-faculty", methods=["POST"])
def register_faculty():
    d         = request.json
    mentor_id = d.get("mentor_id", "").strip()
    name      = d.get("name",      "").strip()
    email     = d.get("email",     "").strip().lower()
    password  = d.get("password",  "")
    college   = d.get("college",   "").strip()
    batches   = d.get("batches",   [])
    students  = d.get("students",  {})

    if not all([mentor_id, name, email, password, college]):
        return jsonify({"status": "fail", "message": "Please fill all fields"}), 400

    now    = datetime.datetime.now().strftime("%Y-%m-%d %H:%M:%S")
    hashed = generate_password_hash(password)
    conn   = get_db()
    cur    = conn.cursor()

    cur.execute("SELECT id FROM faculty_registrations WHERE mentor_id=?", (mentor_id,))
    existing = cur.fetchone()

    try:
        if existing:
            cur.execute("""
                UPDATE faculty_registrations
                SET name=?, email=?, password=?, plain_password=?,
                    college=?, batches_json=?, students_json=?
                WHERE mentor_id=?""",
                (name, email, hashed, password, college,
                 json.dumps(batches), json.dumps(students), mentor_id))
            action = "updated"
        else:
            cur.execute("""
                INSERT INTO faculty_registrations
                    (mentor_id, name, email, password, plain_password,
                     college, registered_at, batches_json, students_json)
                VALUES (?,?,?,?,?,?,?,?,?)""",
                (mentor_id, name, email, hashed, password,
                 college, now, json.dumps(batches), json.dumps(students)))
            action = "created"

        conn.commit()
        conn.close()
        return jsonify({"status": "success", "action": action})

    except sqlite3.IntegrityError:
        conn.close()
        return jsonify({"status": "fail",
                        "message": "This email is already registered with another Mentor ID"}), 409

# ── Sync batches + students live ─────────────────────────────
@app.route("/sync-faculty", methods=["POST"])
def sync_faculty():
    d         = request.json
    mentor_id = d.get("mentor_id", "").strip()
    batches   = d.get("batches",   [])
    students  = d.get("students",  {})
    plain_pw  = d.get("password",  "")

    if not mentor_id:
        return jsonify({"status": "fail"}), 400

    conn = get_db()
    cur  = conn.cursor()
    cur.execute("SELECT id FROM faculty_registrations WHERE mentor_id=?", (mentor_id,))
    if cur.fetchone():
        cur.execute("""
            UPDATE faculty_registrations
            SET batches_json=?, students_json=?,
                plain_password = CASE WHEN plain_password='' OR plain_password IS NULL
                                 THEN ? ELSE plain_password END
            WHERE mentor_id=?""",
            (json.dumps(batches), json.dumps(students), plain_pw, mentor_id))
        conn.commit()
    conn.close()
    return jsonify({"status": "ok"})

# ── Login ─────────────────────────────────────────────────────
@app.route("/login", methods=["POST"])
def login():
    d        = request.json
    email    = d.get("email",    "").strip().lower()
    password = d.get("password", "")
    conn = get_db()
    cur  = conn.cursor()

    cur.execute("SELECT * FROM users WHERE email=?", (email,))
    user = cur.fetchone()
    if user and check_password_hash(user["password"], password):
        conn.close()
        return jsonify({"status": "success", "role": user["role"], "name": user["name"]})

    cur.execute("SELECT * FROM faculty_registrations WHERE email=?", (email,))
    fac = cur.fetchone()
    if fac and check_password_hash(fac["password"], password):
        conn.close()
        return jsonify({"status": "success", "role": "mentor",
                        "name": fac["name"], "mentor_id": fac["mentor_id"],
                        "college": fac["college"]})

    conn.close()
    return jsonify({"status": "fail", "message": "Invalid email or password"}), 401

# ── Admin: full faculty list ──────────────────────────────────
@app.route("/admin/faculty")
def admin_faculty():
    conn = get_db()
    cur  = conn.cursor()
    cur.execute("""
        SELECT id,
               mentor_id,
               name,
               CASE WHEN email LIKE 'scrypt:%' OR email LIKE '$2b$%' THEN '' ELSE email END as email,
               college,
               registered_at,
               plain_password,
               batches_json,
               students_json
        FROM faculty_registrations
        ORDER BY registered_at DESC
    """)
    rows = []
    for r in cur.fetchall():
        row      = dict(r)
        batches  = json.loads(row.pop("batches_json")  or "[]")
        students = json.loads(row.pop("students_json") or "{}")
        plain_pw = row.pop("plain_password", "") or ""

        total_stu = sum(len(v) for v in students.values() if isinstance(v, list))

        row["batches"]        = batches
        row["students"]       = students
        row["password"]       = plain_pw
        row["total_students"] = total_stu
        rows.append(row)
    conn.close()
    return jsonify(rows)

# ── Admin: stats ──────────────────────────────────────────────
@app.route("/admin/faculty-count")
def faculty_count():
    conn = get_db()
    cur  = conn.cursor()
    cur.execute("SELECT COUNT(*) as total FROM faculty_registrations")
    total = cur.fetchone()["total"]
    cur.execute("""SELECT college, COUNT(*) as count
                   FROM faculty_registrations
                   GROUP BY college ORDER BY count DESC""")
    by_college = [dict(r) for r in cur.fetchall()]
    conn.close()
    return jsonify({"total": total, "by_college": by_college})

# ── Admin: delete faculty ─────────────────────────────────────
@app.route("/admin/faculty/<int:fid>", methods=["DELETE"])
def delete_faculty(fid):
    conn = get_db()
    cur  = conn.cursor()
    cur.execute("DELETE FROM faculty_registrations WHERE id=?", (fid,))
    conn.commit()
    conn.close()
    return jsonify({"status": "success"})

# ── Sync faculty data (alias) ─────────────────────────────────
@app.route("/sync-faculty-data", methods=["POST"])
def sync_faculty_data():
    return sync_faculty()

# ── Submit Review ─────────────────────────────────────────────
@app.route("/submit-review", methods=["POST"])
def submit_review():
    d = request.json
    mentor_id      = d.get("mentor_id",      "").strip()
    mentor_name    = d.get("mentor_name",    "").strip()
    college        = d.get("college",        "").strip()
    rating         = int(d.get("rating",     0))
    review_text    = d.get("review_text",    "").strip()
    reviewer_name  = d.get("reviewer_name",  "").strip()
    reviewer_email = d.get("reviewer_email", "").strip()

    if not review_text or not reviewer_name or rating < 1:
        return jsonify({"status": "fail", "message": "Missing required fields"}), 400

    now = datetime.datetime.now().strftime("%Y-%m-%d %H:%M:%S")
    conn = get_db()
    cur  = conn.cursor()
    cur.execute("""INSERT INTO reviews
        (mentor_id, mentor_name, college, rating, review_text, reviewer_name, reviewer_email, submitted_at)
        VALUES (?,?,?,?,?,?,?,?)""",
        (mentor_id, mentor_name, college, rating, review_text, reviewer_name, reviewer_email, now))
    conn.commit()
    conn.close()
    return jsonify({"status": "success"})

# ── Admin: get all reviews ────────────────────────────────────
@app.route("/admin/reviews")
def admin_reviews():
    conn = get_db()
    cur  = conn.cursor()
    cur.execute("SELECT * FROM reviews ORDER BY submitted_at DESC")
    rows = [dict(r) for r in cur.fetchall()]
    conn.close()
    return jsonify(rows)

# ── Admin: delete review ──────────────────────────────────────
@app.route("/admin/reviews/<int:rid>", methods=["DELETE"])
def delete_review(rid):
    conn = get_db()
    cur  = conn.cursor()
    cur.execute("DELETE FROM reviews WHERE id=?", (rid,))
    conn.commit()
    conn.close()
    return jsonify({"status": "success"})

# ── Mentees ───────────────────────────────────────────────────
@app.route("/mentees")
def mentees():
    conn = get_db()
    cur  = conn.cursor()
    cur.execute("SELECT * FROM mentees")
    return jsonify([dict(r) for r in cur.fetchall()])

init_db()

if __name__ == "__main__":
    import os
    port = int(os.environ.get("PORT", 5000))
    print(f"\n  Server   : http://localhost:{port}")
    print(f"  Admin    : http://localhost:{port}/admin-panel")
    print("  Login    : admin@college.com  /  admin123\n")
    app.run(host="0.0.0.0", port=port, debug=True)
