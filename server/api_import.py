"""Bulk Excel/CSV import: template -> preview with row-wise errors -> confirmed commit."""
import io, csv, secrets, time, datetime as dt
from flask import request, jsonify, send_file
import openpyxl
from core import *
from metrics import grade_for

def lookup(c, table, col, value):
    return one(c, f"SELECT * FROM {table} WHERE {col}=?", (value,))

def num(v, label, lo=0, hi=10**9):
    try:
        x = float(v)
    except ValueError:
        raise ValueError(f"{label} must be a number")
    if not lo <= x <= hi:
        raise ValueError(f"{label} must be between {lo:g} and {hi:g}")
    return x

def date(v, label):
    try:
        return dt.date.fromisoformat(v[:10]).isoformat()
    except ValueError:
        raise ValueError(f"{label} must be a date as YYYY-MM-DD")

def student(c, r):
    s = lookup(c, "students", "register_no", r["register_no"].upper())
    if not s:
        raise ValueError(f"Unknown register number {r['register_no']}")
    return s

def subject(c, r):
    j = lookup(c, "subjects", "code", r["subject_code"].upper())
    if not j:
        raise ValueError(f"Invalid subject code {r['subject_code']}")
    return j

# each handler validates one row and returns (unique_key, writer)
def h_students(c, r, ctx):
    d = lookup(c, "departments", "code", r["department_code"].upper())
    if not d:
        raise ValueError(f"Invalid department code {r['department_code']}")
    p = one(c, "SELECT * FROM programmes WHERE code=? AND department_id=?", (r["programme_code"].upper(), d["id"]))
    if not p:
        raise ValueError(f"Programme {r['programme_code']} is not part of {d['code']}")
    year = int(num(r["year"], "year", 1, 8))
    sec = one(c, "SELECT * FROM sections WHERE programme_id=? AND year_no=? AND name=?", (p["id"], year, r["section"].upper()))
    if not sec:
        raise ValueError(f"Section {r['section']} is not configured for year {year}")
    reg = r["register_no"].upper()
    if lookup(c, "students", "register_no", reg):
        raise ValueError(f"Duplicate: register number {reg} already exists")
    batch = one(c, "SELECT batch_id FROM students WHERE year_no=? AND batch_id IS NOT NULL LIMIT 1", (year,))
    return reg, lambda: insert(c, "students", register_no=reg, name=r["name"], email=r.get("email", ""), phone=r.get("phone", ""), department_id=d["id"], programme_id=p["id"],
                               year_no=year, semester=int(num(r["semester"], "semester", 1, 16)), section_id=sec["id"], batch_id=batch["batch_id"] if batch else None)

def h_subjects(c, r, ctx):
    d = lookup(c, "departments", "code", r["department_code"].upper())
    if not d:
        raise ValueError(f"Invalid department code {r['department_code']}")
    p = one(c, "SELECT * FROM programmes WHERE code=? AND department_id=?", (r["programme_code"].upper(), d["id"]))
    if not p:
        raise ValueError("Programme does not belong to the department")
    code = r["subject_code"].upper()
    if lookup(c, "subjects", "code", code):
        raise ValueError(f"Duplicate: subject {code} already exists")
    reg = lookup(c, "academic_regulations", "code", r["regulation"])
    if not reg:
        raise ValueError("Unknown regulation")
    vals = dict(code=code, name=r["subject_name"], department_id=d["id"], programme_id=p["id"], semester=int(num(r["semester"], "semester", 1, 16)), regulation_id=reg["id"],
                credits=int(num(r["credits"], "credits", 0, 30)), exam_duration=int(num(r["exam_duration_min"], "exam_duration_min", 30, 300)))
    return code, lambda: insert(c, "subjects", **vals)

def h_attendance(c, r, ctx):
    s, j = student(c, r), subject(c, r)
    period = date(r["period"] + "-01", "period (YYYY-MM)")[:7]
    cond = int(num(r["conducted"], "conducted", 0, 200)); att = int(num(r["attended"], "attended", 0, cond))
    return (s["id"], j["id"], period), lambda: c.execute("INSERT INTO attendance(student_id,subject_id,period,conducted,attended) VALUES(?,?,?,?,?) ON CONFLICT(student_id,subject_id,period) DO UPDATE SET conducted=excluded.conducted, attended=excluded.attended", (s["id"], j["id"], period, cond, att))

def h_marks(c, r, ctx):
    s, j = student(c, r), subject(c, r)
    ia = one(c, "SELECT * FROM internal_assessments WHERE subject_id=? AND name=?", (j["id"], r["component"]))
    if not ia:
        raise ValueError(f"Unknown assessment component {r['component']}")
    m = num(r["marks"], "marks", 0, ia["max_marks"])
    return (s["id"], ia["id"]), lambda: c.execute("INSERT INTO internal_marks(assessment_id,student_id,marks,updated_by,updated_at) VALUES(?,?,?,?,?) ON CONFLICT(assessment_id,student_id) DO UPDATE SET marks=excluded.marks, updated_by=excluded.updated_by, updated_at=excluded.updated_at", (ia["id"], s["id"], m, ctx["user"], db.now()))

def h_arrears(c, r, ctx):
    s, j = student(c, r), subject(c, r)
    if j["semester"] >= s["semester"]:
        raise ValueError("An arrear must be from an earlier semester")
    if lookup_arrear(c, s, j):
        raise ValueError("Duplicate: arrear record already exists")
    attempts = int(num(r["attempts"], "attempts", 1, 20)); when = date(r["last_exam_date"], "last_exam_date")
    def write():
        insert(c, "arrear_records", student_id=s["id"], subject_id=j["id"], semester=j["semester"], regulation=r.get("regulation") or "R2023", attempts=attempts, last_exam_date=when, last_result="U")
        c.execute("UPDATE results SET superseded=1 WHERE student_id=? AND subject_id=?", (s["id"], j["id"]))
        insert(c, "results", student_id=s["id"], subject_id=j["id"], exam_date=when, attempt=attempts, grade="U", passed=0)
    return (s["id"], j["id"]), write

def lookup_arrear(c, s, j):
    return one(c, "SELECT * FROM arrear_records WHERE student_id=? AND subject_id=?", (s["id"], j["id"]))

def h_obligations(c, r, ctx):
    s = student(c, r)
    key = (s["id"], r["head"], r["academic_year"])
    if one(c, "SELECT 1 x FROM student_fee_obligations WHERE student_id=? AND head=? AND academic_year=?", key):
        raise ValueError("Duplicate: this obligation already exists")
    amt, due = num(r["amount"], "amount", 1), date(r["due_date"], "due_date")
    return key, lambda: insert(c, "student_fee_obligations", student_id=s["id"], head=r["head"], academic_year=r["academic_year"], amount=amt, due_date=due)

def h_transactions(c, r, ctx):
    s = student(c, r)
    o = one(c, "SELECT * FROM student_fee_obligations WHERE student_id=? AND head=? AND academic_year=?", (s["id"], r["head"], r["academic_year"]))
    if not o:
        raise ValueError("No matching fee obligation")
    if lookup(c, "fee_transactions", "reference", r["reference"]):
        raise ValueError("Duplicate transaction reference")
    paid = one(c, "SELECT COALESCE(SUM(amount),0) p FROM fee_transactions WHERE obligation_id=? AND status='Verified'", (o["id"],))["p"]
    used = ctx.setdefault("pending", {})
    amt = num(r["amount"], "amount", 1, max(0, o["amount"] - paid - used.get(o["id"], 0)))
    used[o["id"]] = used.get(o["id"], 0) + amt
    when = date(r["paid_on"], "paid_on")
    return r["reference"], lambda: insert(c, "fee_transactions", student_id=s["id"], obligation_id=o["id"], reference=r["reference"], amount=amt, paid_on=when, mode=r.get("mode") or "Online")

def h_candidates(kind):
    def handler(c, r, ctx):
        s, j = student(c, r), subject(c, r)
        t = kind or r["candidate_type"].title()
        if t not in ("Regular", "Arrear"):
            raise ValueError("candidate_type must be Regular or Arrear")
        a = lookup_arrear(c, s, j)
        if t == "Arrear" and not (a and a["status"] == "Active"):
            raise ValueError(f"{s['register_no']} has no active arrear in {j['code']}")
        if t == "Regular" and not (s["semester"] == j["semester"] and s["department_id"] == j["department_id"]):
            raise ValueError(f"{j['code']} is not a current-semester subject for this student")
        es = one(c, "SELECT id FROM exam_subjects WHERE session_id=? AND subject_id=?", (ctx["session_id"], j["id"]))
        if es and one(c, "SELECT 1 x FROM exam_candidates WHERE exam_subject_id=? AND student_id=?", (es["id"], s["id"])):
            raise ValueError("Duplicate: already registered")
        def write():
            c.execute("INSERT OR IGNORE INTO exam_subjects(session_id,subject_id,duration_min) VALUES(?,?,?)", (ctx["session_id"], j["id"], j["exam_duration"]))
            e = one(c, "SELECT id FROM exam_subjects WHERE session_id=? AND subject_id=?", (ctx["session_id"], j["id"]))["id"]
            insert(c, "exam_candidates", exam_subject_id=e, student_id=s["id"], candidate_type=t)
        return (s["id"], j["id"]), write
    return handler

def h_results(c, r, ctx):
    s, j = student(c, r), subject(c, r)
    cand = one(c, "SELECT ec.exam_subject_id e FROM exam_candidates ec JOIN exam_subjects es ON es.id=ec.exam_subject_id WHERE es.session_id=? AND es.subject_id=? AND ec.student_id=?", (ctx["session_id"], j["id"], s["id"]))
    if not cand:
        raise ValueError("Student is not a registered candidate for this subject in the session")
    m = num(r["marks"], "marks", 0, 100)
    def write():
        c.execute("DELETE FROM results WHERE student_id=? AND subject_id=? AND session_id=? AND status='Draft'", (s["id"], j["id"], ctx["session_id"]))
        prior = one(c, "SELECT COALESCE(MAX(attempt),0) a FROM results WHERE student_id=? AND subject_id=? AND status='Published'", (s["id"], j["id"]))["a"]
        when = one(c, "SELECT t.exam_date d FROM exam_timetable t JOIN exam_sessions x ON x.published_version_id=t.version_id WHERE t.exam_subject_id=?", (cand["e"],))
        insert(c, "results", student_id=s["id"], subject_id=j["id"], session_id=ctx["session_id"], exam_date=when["d"] if when else dt.date.today().isoformat(), attempt=prior + 1, marks=m, grade=grade_for(m), passed=int(m >= 50), status="Draft")
    return (s["id"], j["id"]), write

# type: (label, permission, required columns, optional columns, handler, needs session, sample row)
TYPES = {
    "students": ("Student master data", "students.edit", "register_no name department_code programme_code year semester section", "email phone", h_students, False, "DEMO26AIML901 Sample_Student AIML BTECH-AIML 1 1 A"),
    "subjects": ("Subject master data", "imports.manage", "subject_code subject_name department_code programme_code semester regulation credits exam_duration_min", "", h_subjects, False, "AIML901 Sample_Elective AIML BTECH-AIML 5 R2023 3 180"),
    "attendance": ("Attendance", "imports.manage", "register_no subject_code period conducted attended", "", h_attendance, False, "DEMO24AIML001 AIML501 2026-11 12 10"),
    "internal_marks": ("Internal marks", "imports.manage", "register_no subject_code component marks", "", h_marks, False, "DEMO24AIML001 AIML501 CIA_1 17"),
    "arrears": ("Arrear records", "imports.manage", "register_no subject_code attempts last_exam_date", "regulation", h_arrears, False, "DEMO24AIML002 AIML101 1 2025-11-15"),
    "fee_obligations": ("Fee obligations", "fees.manage", "register_no head academic_year amount due_date", "", h_obligations, False, "DEMO24AIML001 Hostel_Fee 2026-27 40000 2027-01-31"),
    "fee_transactions": ("Fee transactions", "fees.manage", "register_no head academic_year amount paid_on reference", "mode", h_transactions, False, "DEMO24AIML003 Library_and_Lab_Fee 2026-27 500 2026-12-01 DEMO-IMP-0001"),
    "registrations": ("Examination registrations", "exams.manage", "register_no subject_code candidate_type", "", h_candidates(None), True, "DEMO24AIML001 AIML501 Regular"),
    "regular_candidates": ("Regular candidates", "exams.manage", "register_no subject_code", "", h_candidates("Regular"), True, "DEMO24AIML001 AIML501"),
    "arrear_candidates": ("Arrear candidates", "exams.manage", "register_no subject_code", "", h_candidates("Arrear"), True, "DEMO24AIML001 AIML302"),
    "results": ("Examination results", "results.manage", "register_no subject_code marks", "", h_results, True, "DEMO24AIML001 AIML501 78"),
}
FEE_TYPES = ("fee_obligations", "fee_transactions")

def allowed(key):
    perm = TYPES[key][1]
    if key in FEE_TYPES:
        return can("fees.manage") or current_user()["role"] == "superadmin"
    if current_user()["role"] == "finance":
        return False
    return can(perm) or current_user()["role"] == "superadmin"

def spec(key):
    if key not in TYPES:
        raise ApiError("Unknown import type.", 404)
    if not allowed(key):
        raise ApiError("Your role cannot import this data.", 403)
    return TYPES[key]

@app.get("/api/import/types")
@need("imports.manage", "exams.manage", "results.manage", "students.edit", "fees.manage")
def import_types():
    return jsonify([dict(key=k, label=v[0], needs_session=v[5], required=v[2].split()) for k, v in TYPES.items() if allowed(k)])

@app.get("/api/import/template/<key>")
@need()
def template(key):
    t = spec(key)
    cols = t[2].split() + t[3].split()
    wb = openpyxl.Workbook(); ws = wb.active
    ws.append(cols)
    ws.append([x.replace("_", " ") if i < len(t[2].split()) and cols[i] in ("name", "subject_name", "component", "head") else x for i, x in enumerate(t[6].split())])
    for i in range(len(cols)):
        ws.column_dimensions[openpyxl.utils.get_column_letter(i + 1)].width = 20
    buf = io.BytesIO(); wb.save(buf); buf.seek(0)
    return send_file(buf, as_attachment=True, download_name=f"{key}_template.xlsx")

def read_file(f):
    name = (f.filename or "").lower()
    if name.endswith(".csv"):
        data = list(csv.reader(io.StringIO(f.read().decode("utf-8-sig"))))
    elif name.endswith(".xlsx"):
        try:
            wb = openpyxl.load_workbook(f, read_only=True, data_only=True)
        except Exception:
            raise ApiError("The file is not a readable .xlsx workbook.")
        data = [["" if v is None else v.date().isoformat() if isinstance(v, dt.datetime) else str(int(v)) if isinstance(v, float) and v.is_integer() else str(v) for v in row] for row in wb.active.iter_rows(values_only=True)]
    else:
        raise ApiError("Upload a .csv or .xlsx file.")
    data = [r for r in data if any(str(x).strip() for x in r)]
    if len(data) < 2:
        raise ApiError("The file has no data rows.")
    if len(data) > 5001:
        raise ApiError("Import at most 5,000 rows at a time.")
    header = [str(h).strip().lower().replace(" ", "_") for h in data[0]]
    return header, [{h: str(v).strip() for h, v in zip(header, r)} for r in data[1:]]

def process(c, key, rows, ctx, commit):
    t = TYPES[key]
    seen, report, good = set(), [], 0
    ctx.pop("pending", None)
    for n, r in enumerate(rows, 2):
        try:
            missing = [k for k in t[2].split() if not r.get(k)]
            if missing:
                raise ValueError("Missing value: " + ", ".join(missing))
            unique, write = t[4](c, r, ctx)
            if unique in seen:
                raise ValueError("Duplicate row within this file")
            seen.add(unique)
            if commit:
                write()
            good += 1
            report.append(dict(row=n, status="Valid", error="", data=r))
        except (ValueError, db.sqlite3.IntegrityError) as e:
            report.append(dict(row=n, status="Error", error=str(e), data=r))
    return report, good

PENDING = {}

@app.post("/api/import/<key>/preview")
@need()
def preview(key):
    t = spec(key)
    if "file" not in request.files:
        raise ApiError("Choose a file to upload.")
    header, rows = read_file(request.files["file"])
    missing = [k for k in t[2].split() if k not in header]
    if missing:
        raise ApiError("Missing required column(s): " + ", ".join(missing))
    ctx = dict(user=current_user()["username"])
    if t[5]:
        x = one(conn(), "SELECT * FROM exam_sessions WHERE id=?", (request.form.get("session_id"),))
        if not x:
            raise ApiError("Select an examination session first.")
        if key != "results" and x["status"] in ("published", "completed", "approved"):
            raise ApiError("Candidates cannot be changed after approval. Revise the timetable first.")
        ctx["session_id"] = x["id"]
    report, good = process(conn(), key, rows, ctx, False)
    for k in [k for k, v in PENDING.items() if time.time() - v["at"] > 1800]:
        PENDING.pop(k, None)
    token = secrets.token_urlsafe(16)
    PENDING[token] = dict(key=key, rows=rows, ctx=ctx, uid=current_user()["id"], at=time.time())
    return jsonify(token=token, columns=header, valid=good, invalid=len(rows) - good, rows=report[:1000])

@app.post("/api/import/commit")
@need()
def commit():
    p = PENDING.pop(body().get("token"), None)
    if not p or p["uid"] != current_user()["id"]:
        raise ApiError("This preview expired. Upload the file again.")
    spec(p["key"])
    c = conn()
    report, good = process(c, p["key"], p["rows"], p["ctx"], True)
    log(f"Bulk import: {TYPES[p['key']][0]}", "Import", p["ctx"].get("session_id", ""), new=f"{good} imported, {len(report) - good} rejected")
    c.commit()
    return jsonify(imported=good, failed=len(report) - good, errors=[r for r in report if r["status"] == "Error"][:200])
