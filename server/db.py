"""SQLite access layer and normalised schema."""
import json, os, sqlite3, datetime as dt

DB_PATH = os.environ.get("UEMS_DB", os.path.join(os.path.dirname(os.path.dirname(os.path.abspath(__file__))), "data", "uems.db"))

SCHEMA = """
CREATE TABLE schools(id INTEGER PRIMARY KEY, code TEXT UNIQUE NOT NULL, name TEXT NOT NULL, active INTEGER DEFAULT 1);
CREATE TABLE departments(id INTEGER PRIMARY KEY, school_id INTEGER NOT NULL REFERENCES schools(id), code TEXT UNIQUE NOT NULL, name TEXT NOT NULL, active INTEGER DEFAULT 1);
CREATE TABLE programmes(id INTEGER PRIMARY KEY, department_id INTEGER NOT NULL REFERENCES departments(id), code TEXT UNIQUE NOT NULL, name TEXT NOT NULL, duration_years INTEGER DEFAULT 4);
CREATE TABLE academic_regulations(id INTEGER PRIMARY KEY, code TEXT UNIQUE NOT NULL, name TEXT NOT NULL, effective_from INTEGER);
CREATE TABLE academic_batches(id INTEGER PRIMARY KEY, name TEXT UNIQUE NOT NULL, start_year INTEGER NOT NULL, regulation_id INTEGER REFERENCES academic_regulations(id));
CREATE TABLE academic_years(id INTEGER PRIMARY KEY, year_no INTEGER UNIQUE NOT NULL, label TEXT NOT NULL);
CREATE TABLE sections(id INTEGER PRIMARY KEY, programme_id INTEGER NOT NULL REFERENCES programmes(id), year_no INTEGER NOT NULL, name TEXT NOT NULL, UNIQUE(programme_id,year_no,name));
CREATE TABLE students(id INTEGER PRIMARY KEY, register_no TEXT UNIQUE NOT NULL, name TEXT NOT NULL, gender TEXT, dob TEXT, email TEXT, phone TEXT, address TEXT, guardian_name TEXT,
  department_id INTEGER NOT NULL REFERENCES departments(id), programme_id INTEGER NOT NULL REFERENCES programmes(id), batch_id INTEGER REFERENCES academic_batches(id),
  year_no INTEGER NOT NULL, semester INTEGER NOT NULL, section_id INTEGER NOT NULL REFERENCES sections(id), status TEXT DEFAULT 'Active', needs_accessible INTEGER DEFAULT 0);
CREATE INDEX ix_students_scope ON students(department_id, year_no, section_id);
CREATE TABLE roles(id INTEGER PRIMARY KEY, key TEXT UNIQUE NOT NULL, name TEXT NOT NULL);
CREATE TABLE permissions(id INTEGER PRIMARY KEY, role_id INTEGER NOT NULL REFERENCES roles(id) ON DELETE CASCADE, perm TEXT NOT NULL, UNIQUE(role_id,perm));
CREATE TABLE users(id INTEGER PRIMARY KEY, username TEXT UNIQUE NOT NULL, full_name TEXT NOT NULL, password_hash TEXT NOT NULL, role_id INTEGER NOT NULL REFERENCES roles(id),
  department_id INTEGER REFERENCES departments(id), student_id INTEGER REFERENCES students(id), active INTEGER DEFAULT 1);
CREATE TABLE faculty_assignments(id INTEGER PRIMARY KEY, user_id INTEGER NOT NULL REFERENCES users(id) ON DELETE CASCADE, subject_id INTEGER NOT NULL REFERENCES subjects(id), section_id INTEGER NOT NULL REFERENCES sections(id), UNIQUE(user_id,subject_id,section_id));
CREATE TABLE subjects(id INTEGER PRIMARY KEY, code TEXT UNIQUE NOT NULL, name TEXT NOT NULL, department_id INTEGER NOT NULL REFERENCES departments(id), programme_id INTEGER NOT NULL REFERENCES programmes(id),
  semester INTEGER NOT NULL, regulation_id INTEGER REFERENCES academic_regulations(id), credits INTEGER DEFAULT 3, exam_duration INTEGER DEFAULT 180);
CREATE TABLE student_subjects(id INTEGER PRIMARY KEY, student_id INTEGER NOT NULL REFERENCES students(id), subject_id INTEGER NOT NULL REFERENCES subjects(id), semester INTEGER NOT NULL, academic_year TEXT, UNIQUE(student_id,subject_id));
CREATE TABLE attendance(id INTEGER PRIMARY KEY, student_id INTEGER NOT NULL REFERENCES students(id), subject_id INTEGER NOT NULL REFERENCES subjects(id), period TEXT NOT NULL, conducted INTEGER NOT NULL CHECK(conducted>=0), attended INTEGER NOT NULL CHECK(attended>=0 AND attended<=conducted), UNIQUE(student_id,subject_id,period));
CREATE TABLE attendance_exemptions(id INTEGER PRIMARY KEY, student_id INTEGER NOT NULL REFERENCES students(id), subject_id INTEGER NOT NULL REFERENCES subjects(id), classes INTEGER NOT NULL, reason TEXT, approved_by TEXT);
CREATE TABLE internal_assessments(id INTEGER PRIMARY KEY, subject_id INTEGER NOT NULL REFERENCES subjects(id), name TEXT NOT NULL, max_marks REAL NOT NULL, UNIQUE(subject_id,name));
CREATE TABLE internal_marks(id INTEGER PRIMARY KEY, assessment_id INTEGER NOT NULL REFERENCES internal_assessments(id), student_id INTEGER NOT NULL REFERENCES students(id), marks REAL, updated_by TEXT, updated_at TEXT, UNIQUE(assessment_id,student_id));
CREATE INDEX ix_marks_student ON internal_marks(student_id);
CREATE TABLE fee_structures(id INTEGER PRIMARY KEY, programme_id INTEGER NOT NULL REFERENCES programmes(id), year_no INTEGER NOT NULL, head TEXT NOT NULL, amount REAL NOT NULL, due_date TEXT NOT NULL, UNIQUE(programme_id,year_no,head));
CREATE TABLE student_fee_obligations(id INTEGER PRIMARY KEY, student_id INTEGER NOT NULL REFERENCES students(id), head TEXT NOT NULL, academic_year TEXT NOT NULL, amount REAL NOT NULL CHECK(amount>=0), due_date TEXT NOT NULL, UNIQUE(student_id,head,academic_year));
CREATE TABLE fee_transactions(id INTEGER PRIMARY KEY, student_id INTEGER NOT NULL REFERENCES students(id), obligation_id INTEGER NOT NULL REFERENCES student_fee_obligations(id), reference TEXT UNIQUE NOT NULL, amount REAL NOT NULL, paid_on TEXT NOT NULL, mode TEXT, status TEXT NOT NULL DEFAULT 'Verified');
CREATE INDEX ix_txn_student ON fee_transactions(student_id);
CREATE TABLE arrear_records(id INTEGER PRIMARY KEY, student_id INTEGER NOT NULL REFERENCES students(id), subject_id INTEGER NOT NULL REFERENCES subjects(id), semester INTEGER NOT NULL, regulation TEXT, attempts INTEGER NOT NULL DEFAULT 1, last_exam_date TEXT, last_result TEXT, status TEXT NOT NULL DEFAULT 'Active', UNIQUE(student_id,subject_id));
CREATE TABLE exam_sessions(id INTEGER PRIMARY KEY, name TEXT NOT NULL, academic_year TEXT, exam_type TEXT, semesters TEXT, regulation_id INTEGER REFERENCES academic_regulations(id), start_date TEXT NOT NULL, end_date TEXT NOT NULL,
  weekdays TEXT, slots TEXT, duration_min INTEGER, max_per_day INTEGER DEFAULT 1, min_gap_days INTEGER DEFAULT 0, holidays TEXT DEFAULT '[]', restricted TEXT DEFAULT '[]', status TEXT DEFAULT 'draft', published_version_id INTEGER, created_at TEXT);
CREATE TABLE exam_subjects(id INTEGER PRIMARY KEY, session_id INTEGER NOT NULL REFERENCES exam_sessions(id) ON DELETE CASCADE, subject_id INTEGER NOT NULL REFERENCES subjects(id), duration_min INTEGER NOT NULL, UNIQUE(session_id,subject_id));
CREATE TABLE exam_candidates(id INTEGER PRIMARY KEY, exam_subject_id INTEGER NOT NULL REFERENCES exam_subjects(id) ON DELETE CASCADE, student_id INTEGER NOT NULL REFERENCES students(id), candidate_type TEXT NOT NULL CHECK(candidate_type IN('Regular','Arrear')), UNIQUE(exam_subject_id,student_id));
CREATE INDEX ix_cand_student ON exam_candidates(student_id);
CREATE TABLE exam_constraints(id INTEGER PRIMARY KEY, session_id INTEGER NOT NULL REFERENCES exam_sessions(id) ON DELETE CASCADE, exam_subject_id INTEGER NOT NULL REFERENCES exam_subjects(id) ON DELETE CASCADE, kind TEXT NOT NULL CHECK(kind IN('fixed','exclude')), exam_date TEXT NOT NULL, slot TEXT NOT NULL);
CREATE TABLE exam_timetable_versions(id INTEGER PRIMARY KEY, session_id INTEGER NOT NULL REFERENCES exam_sessions(id) ON DELETE CASCADE, version_no INTEGER NOT NULL, strategy TEXT, status TEXT DEFAULT 'draft', stats TEXT, history TEXT DEFAULT '[]', created_by TEXT, created_at TEXT, UNIQUE(session_id,version_no));
CREATE TABLE exam_timetable(id INTEGER PRIMARY KEY, version_id INTEGER NOT NULL REFERENCES exam_timetable_versions(id) ON DELETE CASCADE, exam_subject_id INTEGER NOT NULL REFERENCES exam_subjects(id) ON DELETE CASCADE, exam_date TEXT NOT NULL, slot TEXT NOT NULL, start_time TEXT, end_time TEXT, UNIQUE(version_id,exam_subject_id));
CREATE TABLE halls(id INTEGER PRIMARY KEY, code TEXT UNIQUE NOT NULL, name TEXT NOT NULL, building TEXT, floor TEXT, location TEXT, rows INTEGER NOT NULL, benches_per_row INTEGER NOT NULL, seats_per_bench INTEGER NOT NULL, available INTEGER DEFAULT 1, restrictions TEXT, notes TEXT);
CREATE TABLE hall_layouts(id INTEGER PRIMARY KEY, hall_id INTEGER UNIQUE NOT NULL REFERENCES halls(id) ON DELETE CASCADE, layout TEXT NOT NULL, updated_at TEXT);
CREATE TABLE hall_seats(id INTEGER PRIMARY KEY, hall_id INTEGER NOT NULL REFERENCES halls(id) ON DELETE CASCADE, row_no INTEGER NOT NULL, bench_no INTEGER NOT NULL, seat_no INTEGER NOT NULL, label TEXT NOT NULL, state TEXT NOT NULL DEFAULT 'available' CHECK(state IN('available','blocked','reserved','accessible','retired')), UNIQUE(hall_id,row_no,bench_no,seat_no));
CREATE TABLE hall_allocations(id INTEGER PRIMARY KEY, version_id INTEGER NOT NULL REFERENCES exam_timetable_versions(id) ON DELETE CASCADE, exam_date TEXT NOT NULL, slot TEXT NOT NULL, hall_id INTEGER NOT NULL REFERENCES halls(id), student_count INTEGER NOT NULL, status TEXT DEFAULT 'valid', approved_by TEXT, approved_at TEXT, UNIQUE(version_id,exam_date,slot,hall_id));
CREATE TABLE seating_allocations(id INTEGER PRIMARY KEY, version_id INTEGER NOT NULL REFERENCES exam_timetable_versions(id) ON DELETE CASCADE, exam_date TEXT NOT NULL, slot TEXT NOT NULL, hall_id INTEGER NOT NULL REFERENCES halls(id), seat_id INTEGER NOT NULL REFERENCES hall_seats(id), student_id INTEGER NOT NULL REFERENCES students(id), exam_subject_id INTEGER NOT NULL REFERENCES exam_subjects(id) ON DELETE CASCADE, UNIQUE(version_id,exam_date,slot,seat_id), UNIQUE(version_id,exam_date,slot,student_id));
CREATE TABLE invigilators(id INTEGER PRIMARY KEY, user_id INTEGER REFERENCES users(id) ON DELETE SET NULL, staff_no TEXT UNIQUE NOT NULL, name TEXT NOT NULL, department_id INTEGER REFERENCES departments(id), available INTEGER DEFAULT 1);
CREATE TABLE invigilator_assignments(id INTEGER PRIMARY KEY, invigilator_id INTEGER NOT NULL REFERENCES invigilators(id), hall_allocation_id INTEGER NOT NULL REFERENCES hall_allocations(id) ON DELETE CASCADE, UNIQUE(invigilator_id,hall_allocation_id));
CREATE TABLE exam_attendance(id INTEGER PRIMARY KEY, exam_subject_id INTEGER NOT NULL REFERENCES exam_subjects(id) ON DELETE CASCADE, student_id INTEGER NOT NULL REFERENCES students(id), status TEXT NOT NULL, remarks TEXT, marked_by TEXT, marked_at TEXT);
CREATE TABLE hall_tickets(id INTEGER PRIMARY KEY, session_id INTEGER NOT NULL REFERENCES exam_sessions(id) ON DELETE CASCADE, student_id INTEGER NOT NULL REFERENCES students(id), code TEXT UNIQUE NOT NULL, status TEXT DEFAULT 'Issued', issued_at TEXT, UNIQUE(session_id,student_id));
CREATE TABLE results(id INTEGER PRIMARY KEY, student_id INTEGER NOT NULL REFERENCES students(id), subject_id INTEGER NOT NULL REFERENCES subjects(id), session_id INTEGER REFERENCES exam_sessions(id), exam_date TEXT, attempt INTEGER DEFAULT 1, marks REAL, grade TEXT, passed INTEGER, status TEXT DEFAULT 'Published', superseded INTEGER DEFAULT 0);
CREATE INDEX ix_results_student ON results(student_id);
CREATE TABLE revaluation_requests(id INTEGER PRIMARY KEY, result_id INTEGER NOT NULL REFERENCES results(id), reason TEXT, status TEXT DEFAULT 'Requested', old_marks REAL, new_marks REAL, requested_at TEXT, decided_at TEXT);
CREATE TABLE notifications(id INTEGER PRIMARY KEY, user_id INTEGER NOT NULL REFERENCES users(id) ON DELETE CASCADE, title TEXT NOT NULL, body TEXT, link TEXT, is_read INTEGER DEFAULT 0, created_at TEXT);
CREATE TABLE documents(id INTEGER PRIMARY KEY, student_id INTEGER NOT NULL REFERENCES students(id), name TEXT NOT NULL, kind TEXT, filename TEXT, content BLOB, uploaded_by TEXT, uploaded_at TEXT);
CREATE TABLE audit_logs(id INTEGER PRIMARY KEY, username TEXT, action TEXT NOT NULL, module TEXT, record_ref TEXT, old_value TEXT, new_value TEXT, at TEXT);
CREATE TABLE settings(key TEXT PRIMARY KEY, value TEXT);
"""

def connect():
    os.makedirs(os.path.dirname(DB_PATH), exist_ok=True)
    c = sqlite3.connect(DB_PATH, timeout=30)
    c.row_factory = sqlite3.Row
    c.execute("PRAGMA foreign_keys=ON")
    return c

def q(c, sql, args=()):
    return [dict(r) for r in c.execute(sql, args)]

def one(c, sql, args=()):
    r = c.execute(sql, args).fetchone()
    return dict(r) if r else None

def insert(c, table, **kw):
    cur = c.execute(f"INSERT INTO {table}({','.join(kw)}) VALUES({','.join('?' * len(kw))})", list(kw.values()))
    return cur.lastrowid

def now():
    return dt.datetime.now().isoformat(sep=" ", timespec="seconds")

def get_setting(c, key, default=None):
    r = one(c, "SELECT value FROM settings WHERE key=?", (key,))
    return json.loads(r["value"]) if r else default

def set_setting(c, key, value):
    c.execute("INSERT INTO settings(key,value) VALUES(?,?) ON CONFLICT(key) DO UPDATE SET value=excluded.value", (key, json.dumps(value)))

def audit(c, user, action, module, ref="", old=None, new=None):
    f = lambda v: None if v is None else (v if isinstance(v, str) else json.dumps(v, default=str))[:2000]
    insert(c, "audit_logs", username=user, action=action, module=module, record_ref=str(ref), old_value=f(old), new_value=f(new), at=now())
