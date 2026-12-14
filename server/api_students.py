"""Student management, faculty entry, fees, documents and bulk import."""
import io, csv, secrets, datetime as dt
from flask import request, jsonify, send_file
import openpyxl
from core import *
from metrics import metrics, GRADE_POINTS, hide_fee, min_attendance

def student_filters():
    w, a = scope("s")
    where, args = [w], list(a)
    for key, col in (("department_id", "s.department_id"), ("programme_id", "s.programme_id"), ("year_no", "s.year_no"), ("section_id", "s.section_id"), ("student_id", "s.id")):
        if request.args.get(key):
            where.append(f"{col}=?"); args.append(int(request.args[key]))
    if request.args.get("school_id"):
        where.append("s.department_id IN (SELECT id FROM departments WHERE school_id=?)"); args.append(int(request.args["school_id"]))
    return " AND ".join(where), args

BASE = "SELECT s.*, d.code dept, d.name department, p.name programme, x.name section, y.label year FROM students s JOIN departments d ON d.id=s.department_id JOIN programmes p ON p.id=s.programme_id JOIN sections x ON x.id=s.section_id LEFT JOIN academic_years y ON y.year_no=s.year_no"

def own_subjects():
    u = current_user()
    if u["role"] == "faculty":
        return " AND j.id IN (SELECT subject_id FROM faculty_assignments WHERE user_id=%d)" % u["id"]
    return ""

def summarise(ms):
    v = list(ms.values())
    need_pct = min_attendance(conn())
    out = dict(total=len(v), shortage=sum(1 for m in v if m["attendance"] is not None and m["attendance"] < need_pct), arrears=sum(1 for m in v if m["arrears"]),
               eligible=sum(1 for m in v if m["eligibility"] == "Eligible"), attention=sum(1 for m in v if m["eligibility"] != "Eligible" or m["arrears"] >= 2))
    if can("fees.view"):
        out["defaulters"] = sum(1 for m in v if m["overdue"] > 0)
    return out

@app.get("/api/schools-overview")
@need("students.view")
def schools_overview():
    c = conn()
    w, a = scope("s")
    ms = metrics(c, w, a)
    school_of = {r["id"]: r["school_id"] for r in q(c, f"SELECT s.id, d.school_id FROM students s JOIN departments d ON d.id=s.department_id WHERE {w}", a)}
    out = []
    u = current_user()
    for s in q(c, "SELECT * FROM schools WHERE active=1 ORDER BY id"):
        mine = {i: ms[i] for i, sc in school_of.items() if sc == s["id"]}
        if u["role"] in ("hod", "faculty") and not mine:
            continue
        counts = one(c, """SELECT (SELECT COUNT(*) FROM departments WHERE school_id=:s) departments,
            (SELECT COUNT(*) FROM programmes p JOIN departments d ON d.id=p.department_id WHERE d.school_id=:s) programmes,
            (SELECT COUNT(DISTINCT st.batch_id) FROM students st JOIN departments d ON d.id=st.department_id WHERE d.school_id=:s) batches""", {"s": s["id"]})
        out.append({**s, **counts, **summarise(mine)})
    return jsonify(out)

@app.get("/api/report/students")
@need("students.view")
def student_report():
    c = conn()
    metric = request.args.get("metric", "list")
    needs = {"attendance": "attendance.view", "internal": "marks.view", "fee": "fees.view", "defaults": "fees.view", "arrears": "marks.view", "results": "marks.view"}
    if metric in needs and not can(needs[metric]):
        raise ApiError("This report is not available to your role.", 403)
    where, args = student_filters()
    subject = int(request.args.get("subject_id") or 0)
    ms = metrics(c, where, args)
    if not can("fees.view"):
        for m_ in ms.values():
            hide_fee(m_)
    students = q(c, f"{BASE} WHERE {where} ORDER BY s.register_no", args)
    sub = f"SELECT s.id FROM students s WHERE {where}"
    def grouped(sql, extra=()):
        out = {}
        for r in q(c, sql.format(sub=sub, own=own_subjects()), [*args, *extra]):
            out.setdefault(r["i"], []).append(r)
        return out
    cols = [["register_no", "Register No"], ["name", "Student"]]
    rows = []
    def base(s):
        return dict(id=s["id"], register_no=s["register_no"], name=s["name"], dept=s["dept"], year=s["year"], section=s["section"])
    sf = " AND j.id=%d" % subject if subject else ""
    if metric == "list":
        cols += [["dept", "Dept"], ["programme", "Programme"], ["year", "Year"], ["section", "Section"]]
        if can("students.contact"):
            cols += [["phone", "Phone"], ["email", "Email"]]
        if can("attendance.view"):
            cols += [["attendance", "Attendance %"]]
        if can("marks.view"):
            cols += [["arrears", "Arrears"], ["internal_status", "Internal marks"]]
        if can("fees.view"):
            cols += [["fee_status", "Fee status"]]
        cols += [["eligibility", "Eligibility"]]
        keep = {k for k, _ in cols}
        for s in students:
            m = ms[s["id"]]
            full = {**base(s), "programme": s["programme"], "phone": s["phone"], "email": s["email"], **{k: m[k] for k in ("attendance", "arrears", "internal_status", "fee_status", "eligibility")}}
            rows.append({k: v for k, v in full.items() if k in keep or k == "id"})
    elif metric == "attendance":
        det = grouped("""SELECT a.student_id i, j.code, SUM(conducted) c, SUM(attended) a FROM attendance a JOIN subjects j ON j.id=a.subject_id JOIN students st ON st.id=a.student_id AND st.semester=j.semester
            WHERE a.student_id IN ({sub}) {own}""" + sf + " GROUP BY 1,2")
        cols += [["attendance", "Overall %"], ["subject_percent", "Selected subject(s) %"], ["details", "Subject-wise attendance"], ["status", "Status"]]
        for s in students:
            d = det.get(s["id"], [])
            if (subject or current_user()["role"] == "faculty") and not d:
                continue
            pct = round(sum(x["a"] for x in d) * 100 / max(1, sum(x["c"] for x in d)), 1)
            m = ms[s["id"]]
            ref = pct if subject else m["attendance"]
            rows.append({**base(s), "attendance": m["attendance"], "subject_percent": pct, "details": ", ".join(f"{x['code']} {round(x['a'] * 100 / max(1, x['c']))}%" for x in d), "status": "Shortage" if ref is not None and ref < min_attendance(c) else "Satisfactory"})
    elif metric == "arrears":
        det = grouped("SELECT a.student_id i, j.code, j.name, a.attempts, a.last_result, a.status FROM arrear_records a JOIN subjects j ON j.id=a.subject_id WHERE a.status='Active' AND a.student_id IN ({sub}) {own}" + sf)
        cols += [["arrears", "Active arrears"], ["codes", "Subject codes"], ["subjects", "Pending subjects"], ["attempts", "Attempts"], ["status", "Latest status"]]
        for s in students:
            d = det.get(s["id"], [])
            if subject and not d:
                continue
            rows.append({**base(s), "arrears": len(d), "codes": ", ".join(x["code"] for x in d), "subjects": ", ".join(x["name"] for x in d),
                         "attempts": ", ".join(f"{x['code']}: {x['attempts']}" for x in d), "status": "Pending" if d else "No arrears"})
    elif metric == "internal":
        det = grouped("""SELECT m.student_id i, j.code, SUM(m.marks) got, SUM(ia.max_marks) mx, SUM(m.marks IS NULL) missing FROM internal_marks m JOIN internal_assessments ia ON ia.id=m.assessment_id
            JOIN subjects j ON j.id=ia.subject_id JOIN students st ON st.id=m.student_id AND st.semester=j.semester WHERE m.student_id IN ({sub}) {own}""" + sf + " GROUP BY 1,2")
        cols += [["marks", "Obtained"], ["maximum", "Maximum"], ["percent", "%"], ["details", "Subject-wise (obtained/max)"], ["status", "Assessment status"]]
        for s in students:
            d = det.get(s["id"], [])
            if (subject or current_user()["role"] == "faculty") and not d:
                continue
            got, mx = sum(x["got"] or 0 for x in d), sum(x["mx"] for x in d)
            rows.append({**base(s), "marks": got, "maximum": mx, "percent": round(got * 100 / mx, 1) if mx else None, "details": ", ".join(f"{x['code']} {x['got'] or 0:g}/{x['mx']:g}" for x in d),
                         "status": "Not started" if not d else "Pending" if any(x["missing"] for x in d) else "Complete"})
    elif metric in ("fee", "defaults"):
        dues = grouped("""SELECT o.student_id i, o.head, o.due_date, o.amount-COALESCE((SELECT SUM(amount) FROM fee_transactions t WHERE t.obligation_id=o.id AND t.status='Verified'),0) bal
            FROM student_fee_obligations o WHERE o.student_id IN ({sub})""")
        cols += [["payable", "Payable (Rs)"], ["paid", "Paid (Rs)"], ["outstanding", "Outstanding (Rs)"]] + ([["overdue", "Overdue (Rs)"], ["due", "Overdue heads and due dates"]] if metric == "defaults" else []) + [["status", "Payment status"]]
        today = dt.date.today().isoformat()
        for s in students:
            m = ms[s["id"]]
            if metric == "defaults" and m["outstanding"] <= 0:
                continue
            rows.append({**base(s), "payable": m["payable"], "paid": m["paid"], "outstanding": m["outstanding"], "overdue": m["overdue"], "status": m["fee_status"],
                         "due": ", ".join(f"{x['head']} ({x['due_date']}{', overdue' if x['due_date'] < today else ''})" for x in dues.get(s["id"], []) if x["bal"] > 0)})
    elif metric == "eligibility":
        cols += [["status", "Eligibility"], ["reasons", "Exact reasons"]]
        rows = [{**base(s), "status": ms[s["id"]]["eligibility"], "reasons": ms[s["id"]]["reasons"]} for s in students]
    elif metric == "registration":
        det = grouped("""SELECT ec.student_id i, j.code, ec.candidate_type t, x.name session FROM exam_candidates ec JOIN exam_subjects es ON es.id=ec.exam_subject_id JOIN subjects j ON j.id=es.subject_id
            JOIN exam_sessions x ON x.id=es.session_id WHERE x.status<>'completed' AND ec.student_id IN ({sub}) {own}""" + sf)
        cols += [["regular", "Regular papers"], ["arrear", "Arrear papers"], ["details", "Registrations"], ["status", "Status"]]
        for s in students:
            d = det.get(s["id"], [])
            if subject and not d:
                continue
            rows.append({**base(s), "regular": sum(x["t"] == "Regular" for x in d), "arrear": sum(x["t"] == "Arrear" for x in d), "details": ", ".join(sorted({f"{x['code']} ({x['t']})" for x in d})), "status": "Registered" if d else "Not registered"})
    elif metric == "results":
        det = grouped("""SELECT r.student_id i, j.code, j.semester, j.credits, r.grade, r.passed FROM results r JOIN subjects j ON j.id=r.subject_id
            WHERE r.superseded=0 AND r.status='Published' AND r.student_id IN ({sub}) {own}""" + sf + " ORDER BY r.attempt, r.id")
        cols += [["semester", "Latest semester"], ["grades", "Subject grades"], ["credits", "Credits earned"], ["sgpa", "SGPA"], ["arrears", "Active arrears"], ["status", "Result"]]
        for s in students:
            d = det.get(s["id"], [])
            if not d:
                if not subject:
                    rows.append({**base(s), "semester": None, "grades": "", "credits": 0, "sgpa": None, "arrears": ms[s["id"]]["arrears"], "status": "No results yet"})
                continue
            last = max(x["semester"] for x in d)
            latest = list({x["code"]: x for x in d if x["semester"] == last}.values())
            cr = sum(x["credits"] for x in latest)
            rows.append({**base(s), "semester": last, "grades": ", ".join(f"{x['code']} {x['grade']}" for x in latest), "credits": sum(x["credits"] for x in latest if x["passed"]),
                         "sgpa": round(sum(x["credits"] * GRADE_POINTS[x["grade"]] for x in latest) / cr, 2), "arrears": ms[s["id"]]["arrears"], "status": "Passed" if all(x["passed"] for x in latest) else "Has arrears"})
    else:
        raise ApiError("Unknown report.")
    status = request.args.get("status")
    if status:
        rows = [r for r in rows if status in (r.get("status"), r.get("eligibility"), r.get("fee_status"))]
    title = {"list": "Student List", "attendance": "Attendance", "arrears": "Arrears", "internal": "Internal Marks", "fee": "Fee Details", "defaults": "Fee Defaults",
             "eligibility": "Examination Eligibility", "registration": "Examination Registration", "results": "Results"}[metric] + " Report"
    return table_response(title, cols, rows, summary=summarise(ms))

@app.get("/api/students/<int:sid>")
@need("students.view", "self.view")
def profile(sid):
    c = conn()
    visible_student(sid)
    s = one(c, f"{BASE} WHERE s.id=?", (sid,))
    s["batch"] = (one(c, "SELECT name FROM academic_batches WHERE id=?", (s["batch_id"],)) or {}).get("name")
    self_ = current_user()["role"] == "student"
    allow = lambda p: self_ or can(p)
    m = metrics(c, "s.id=?", (sid,))[sid]
    if not (self_ or can("students.contact")):
        for k in ("phone", "email", "address", "guardian_name", "dob", "gender"):
            s.pop(k, None)
    if not allow("fees.view"):
        hide_fee(m)
    out = dict(student=s, summary={k: m[k] for k in ("eligibility", "reasons", "checks")})
    own = own_subjects()
    if allow("attendance.view"):
        out["summary"]["attendance"] = m["attendance"]
        rows = q(c, f"""SELECT j.code, j.name, SUM(a.conducted) conducted, SUM(a.attended) attended,
            COALESCE((SELECT SUM(classes) FROM attendance_exemptions e WHERE e.student_id=a.student_id AND e.subject_id=a.subject_id),0) leave
            FROM attendance a JOIN subjects j ON j.id=a.subject_id WHERE a.student_id=? AND j.semester=? {own} GROUP BY j.id ORDER BY j.code""", (sid, s["semester"]))
        rule = get_setting(c, "rules")["attendance"]
        for r in rows:
            r["percent"] = round(min(100, (r["attended"] + (r["leave"] if rule["count_leave"] else 0)) * 100 / max(1, r["conducted"])), 1)
            r["required"] = rule["minimum"]
            r["shortage"] = round(max(0, rule["minimum"] - r["percent"]), 1)
            r["status"] = "Eligible" if r["percent"] >= rule["minimum"] else "Conditional" if r["percent"] >= rule["conditional_from"] else "Shortage"
        out["attendance"] = rows
    if allow("marks.view"):
        out["summary"].update(arrears=m["arrears"], internal_status=m["internal_status"], internal_percent=m["internal_percent"])
        marks = q(c, f"""SELECT j.id subject_id, j.code, j.name, ia.id assessment_id, ia.name component, ia.max_marks, m.marks,
            (SELECT u.full_name FROM faculty_assignments f JOIN users u ON u.id=f.user_id WHERE f.subject_id=j.id AND f.section_id=? LIMIT 1) faculty
            FROM internal_marks m JOIN internal_assessments ia ON ia.id=m.assessment_id JOIN subjects j ON j.id=ia.subject_id WHERE m.student_id=? AND j.semester=? {own} ORDER BY j.code, ia.id""", (s["section_id"], sid, s["semester"]))
        grouped = {}
        for r in marks:
            g_ = grouped.setdefault(r["code"], dict(code=r["code"], name=r["name"], faculty=r["faculty"] or "Not assigned", components=[], total=0, max=0, status="Complete"))
            g_["components"].append(f"{r['component']}: {'-' if r['marks'] is None else format(r['marks'], 'g')}/{r['max_marks']:g}")
            g_["total"] += r["marks"] or 0; g_["max"] += r["max_marks"]
            if r["marks"] is None:
                g_["status"] = "Pending"
        for x in grouped.values():
            x["components"] = ", ".join(x["components"])
        out["internal"] = list(grouped.values())
        out["arrears"] = q(c, f"""SELECT j.code, j.name, a.semester, a.regulation, a.attempts, a.last_exam_date, a.last_result, a.status FROM arrear_records a JOIN subjects j ON j.id=a.subject_id
            WHERE a.student_id=? {own} ORDER BY a.status, a.semester""", (sid,))
        out["results"] = q(c, f"""SELECT r.id, j.semester, j.code, j.name, j.credits, r.attempt, r.exam_date, r.marks, r.grade, CASE r.passed WHEN 1 THEN 'Pass' ELSE 'Fail' END status, r.superseded,
            (SELECT status FROM revaluation_requests v WHERE v.result_id=r.id ORDER BY id DESC LIMIT 1) revaluation
            FROM results r JOIN subjects j ON j.id=r.subject_id WHERE r.student_id=? AND r.status='Published' {own} ORDER BY j.semester DESC, j.code, r.attempt""", (sid,))
    if allow("fees.view"):
        out["summary"].update(outstanding=m["outstanding"], overdue=m["overdue"], fee_status=m["fee_status"])
        out["obligations"] = q(c, """SELECT o.id, o.head, o.academic_year, o.amount, o.due_date, COALESCE((SELECT SUM(amount) FROM fee_transactions t WHERE t.obligation_id=o.id AND t.status='Verified'),0) paid
            FROM student_fee_obligations o WHERE o.student_id=? ORDER BY o.due_date""", (sid,))
        for o in out["obligations"]:
            o["outstanding"] = o["amount"] - o["paid"]
            o["status"] = "Paid" if o["outstanding"] <= 0 else "Overdue" if o["due_date"] < dt.date.today().isoformat() else "Pending"
        out["transactions"] = q(c, "SELECT t.id, t.reference, o.head, t.amount, t.paid_on, t.mode, t.status FROM fee_transactions t JOIN student_fee_obligations o ON o.id=t.obligation_id WHERE t.student_id=? ORDER BY t.paid_on DESC, t.id DESC", (sid,))
    if allow("exams.view"):
        hide = "AND x.published_version_id IS NOT NULL" if self_ else ""
        out["exams"] = q(c, f"""SELECT x.name session, j.code, j.name, ec.candidate_type type, t.exam_date date, t.slot, h.name hall, hs.label seat,
            (SELECT status FROM exam_attendance a WHERE a.exam_subject_id=es.id AND a.student_id=ec.student_id ORDER BY a.id DESC LIMIT 1) attendance
            FROM exam_candidates ec JOIN exam_subjects es ON es.id=ec.exam_subject_id JOIN subjects j ON j.id=es.subject_id JOIN exam_sessions x ON x.id=es.session_id
            LEFT JOIN exam_timetable t ON t.exam_subject_id=es.id AND t.version_id=x.published_version_id
            LEFT JOIN seating_allocations sa ON sa.version_id=x.published_version_id AND sa.exam_subject_id=es.id AND sa.student_id=ec.student_id
            LEFT JOIN halls h ON h.id=sa.hall_id LEFT JOIN hall_seats hs ON hs.id=sa.seat_id
            WHERE ec.student_id=? {hide} ORDER BY t.exam_date, j.code""", (sid,))
    if self_ or can("students.edit") or can("students.contact"):
        out["documents"] = q(c, "SELECT id, name, kind, filename, uploaded_by, uploaded_at FROM documents WHERE student_id=?", (sid,))
    return jsonify(out)

STUDENT_FIELDS = ["register_no", "name", "gender", "dob", "email", "phone", "address", "guardian_name", "department_id", "programme_id", "batch_id", "year_no", "semester", "section_id", "status"]

def check_placement(c, d):
    if not one(c, "SELECT 1 x FROM sections x JOIN programmes p ON p.id=x.programme_id WHERE x.id=? AND p.id=? AND p.department_id=? AND x.year_no=?", (d["section_id"], d["programme_id"], d["department_id"], d["year_no"])):
        raise ApiError("The section does not belong to the selected department, programme and year.")

@app.post("/api/students")
@app.put("/api/students/<int:sid>")
@need("students.edit", "users.manage")
def save_student(sid=None):
    c = conn()
    old = visible_student(sid) if sid else None
    d = {k: v for k, v in body().items() if k in STUDENT_FIELDS}
    merged = {**(old or {}), **d}
    for k in ("register_no", "name", "department_id", "programme_id", "year_no", "semester", "section_id"):
        if merged.get(k) in (None, ""):
            raise ApiError(f"{k.replace('_', ' ').title()} is required.")
    check_placement(c, merged)
    if sid:
        c.execute(f"UPDATE students SET {','.join(k + '=?' for k in d)} WHERE id=?", [*d.values(), sid])
        log("Student record updated", "Students", merged["register_no"], {k: old[k] for k in d if str(old[k]) != str(d[k])}, {k: d[k] for k in d if str(old[k]) != str(d[k])})
        notify(c, [r["id"] for r in q(c, "SELECT id FROM users WHERE student_id=?", (sid,))], "Your record was updated", "The examination cell updated your student record.", "/my/profile")
    else:
        sid = insert(c, "students", **d)
        log("Student added", "Students", d["register_no"], new=d)
    c.commit()
    return jsonify(id=sid)

# ------------------------------------------------------------------ faculty entry
def assignment(aid):
    u = current_user()
    a = one(conn(), "SELECT * FROM faculty_assignments WHERE id=?", (aid,))
    if not a or (u["role"] != "superadmin" and a["user_id"] != u["id"]):
        raise ApiError("That subject and section is not assigned to you.", 403)
    return a

@app.get("/api/faculty/assignments")
@need("marks.edit", "attendance.edit")
def faculty_assignments():
    u = current_user()
    where, args = ("1=1", []) if u["role"] == "superadmin" else ("f.user_id=?", [u["id"]])
    return jsonify(q(conn(), f"""SELECT f.id, j.code, j.name subject, x.name section, x.year_no, d.code dept FROM faculty_assignments f JOIN subjects j ON j.id=f.subject_id
        JOIN sections x ON x.id=f.section_id JOIN departments d ON d.id=j.department_id WHERE {where} ORDER BY j.code, x.name""", args))

@app.get("/api/faculty/roster/<int:aid>")
@need("marks.edit", "attendance.edit")
def roster(aid):
    c, a = conn(), assignment(aid)
    students = q(c, "SELECT id, register_no, name FROM students WHERE section_id=? ORDER BY register_no", (a["section_id"],))
    comps = q(c, "SELECT id, name, max_marks FROM internal_assessments WHERE subject_id=? ORDER BY id", (a["subject_id"],))
    marks = {(r["student_id"], r["assessment_id"]): r["marks"] for r in q(c, "SELECT m.* FROM internal_marks m JOIN internal_assessments ia ON ia.id=m.assessment_id WHERE ia.subject_id=?", (a["subject_id"],))}
    att = q(c, "SELECT student_id, period, conducted, attended FROM attendance WHERE subject_id=?", (a["subject_id"],))
    for s in students:
        s["marks"] = {str(k["id"]): marks.get((s["id"], k["id"])) for k in comps}
        s["periods"] = {r["period"]: [r["conducted"], r["attended"]] for r in att if r["student_id"] == s["id"]}
    return jsonify(students=students, components=comps)

@app.post("/api/faculty/marks")
@need("marks.edit")
def save_marks():
    c, d = conn(), body()
    a = assignment(d["assignment_id"])
    comp = one(c, "SELECT * FROM internal_assessments WHERE id=? AND subject_id=?", (d["assessment_id"], a["subject_id"]))
    if not comp:
        raise ApiError("Unknown assessment component.")
    ids = {r["id"] for r in q(c, "SELECT id FROM students WHERE section_id=?", (a["section_id"],))}
    changed = 0
    for sid, value in d["marks"].items():
        sid = int(sid)
        if sid not in ids:
            raise ApiError("A student outside your section was submitted.", 403)
        value = None if value in ("", None) else float(value)
        if value is not None and not 0 <= value <= comp["max_marks"]:
            raise ApiError(f"Marks must be between 0 and {comp['max_marks']:g}.")
        old = one(c, "SELECT marks FROM internal_marks WHERE assessment_id=? AND student_id=?", (comp["id"], sid))
        if (old or {}).get("marks") != value:
            c.execute("INSERT INTO internal_marks(assessment_id,student_id,marks,updated_by,updated_at) VALUES(?,?,?,?,?) ON CONFLICT(assessment_id,student_id) DO UPDATE SET marks=excluded.marks, updated_by=excluded.updated_by, updated_at=excluded.updated_at",
                      (comp["id"], sid, value, current_user()["username"], db.now()))
            log("Internal mark modified", "Internal Marks", f"student {sid} / assessment {comp['id']}", (old or {}).get("marks"), value)
            changed += 1
    c.commit()
    return jsonify(changed=changed)

@app.post("/api/faculty/attendance")
@need("attendance.edit")
def save_attendance():
    c, d = conn(), body()
    a = assignment(d["assignment_id"])
    period, conducted = str(d["period"]), int(d["conducted"])
    dt.date.fromisoformat(period + "-01")
    if not 0 <= conducted <= 200:
        raise ApiError("Classes conducted must be between 0 and 200.")
    ids = {r["id"] for r in q(c, "SELECT id FROM students WHERE section_id=?", (a["section_id"],))}
    for sid, attended in d["attended"].items():
        sid, attended = int(sid), int(attended)
        if sid not in ids:
            raise ApiError("A student outside your section was submitted.", 403)
        if not 0 <= attended <= conducted:
            raise ApiError("Classes attended cannot exceed classes conducted.")
        old = one(c, "SELECT conducted, attended FROM attendance WHERE student_id=? AND subject_id=? AND period=?", (sid, a["subject_id"], period))
        c.execute("INSERT INTO attendance(student_id,subject_id,period,conducted,attended) VALUES(?,?,?,?,?) ON CONFLICT(student_id,subject_id,period) DO UPDATE SET conducted=excluded.conducted, attended=excluded.attended",
                  (sid, a["subject_id"], period, conducted, attended))
        if not old or (old["conducted"], old["attended"]) != (conducted, attended):
            log("Attendance modified", "Attendance", f"student {sid} / subject {a['subject_id']} / {period}", old, dict(conducted=conducted, attended=attended))
    c.commit()
    return jsonify(ok=True)

# ------------------------------------------------------------------ fees and documents
@app.post("/api/transactions")
@need("fees.manage")
def add_transaction():
    c, d = conn(), body()
    o = one(c, "SELECT * FROM student_fee_obligations WHERE id=?", (d["obligation_id"],))
    if not o:
        raise ApiError("Fee obligation not found.", 404)
    amount = float(d["amount"])
    c.execute("BEGIN IMMEDIATE")
    paid = one(c, "SELECT COALESCE(SUM(amount),0) p FROM fee_transactions WHERE obligation_id=? AND status='Verified'", (o["id"],))["p"]
    if not 0 < amount <= o["amount"] - paid:
        raise ApiError(f"Amount must be between 1 and the outstanding Rs {o['amount'] - paid:,.0f}.")
    ref = str(d.get("reference") or "DEMO-" + secrets.token_hex(5).upper())
    insert(c, "fee_transactions", student_id=o["student_id"], obligation_id=o["id"], reference=ref, amount=amount, paid_on=d.get("paid_on") or dt.date.today().isoformat(), mode=d.get("mode", "Online"))
    log("Fee transaction recorded", "Fees", ref, new=dict(amount=amount, head=o["head"], student=o["student_id"]))
    notify(c, [r["id"] for r in q(c, "SELECT id FROM users WHERE student_id=?", (o["student_id"],))], "Fee payment recorded", f"Rs {amount:,.0f} recorded against {o['head']}.", "/my/profile")
    c.commit()
    return jsonify(reference=ref)

@app.post("/api/transactions/<int:tid>/reverse")
@need("fees.manage")
def reverse_transaction(tid):
    c = conn()
    t = one(c, "SELECT * FROM fee_transactions WHERE id=? AND status='Verified'", (tid,))
    if not t:
        raise ApiError("Only a verified transaction can be reversed.")
    c.execute("UPDATE fee_transactions SET status='Reversed' WHERE id=?", (tid,))
    log("Fee transaction reversed", "Fees", t["reference"], "Verified", "Reversed")
    c.commit()
    return jsonify(ok=True)

@app.post("/api/students/<int:sid>/documents")
@need("students.edit")
def upload_document(sid):
    visible_student(sid)
    f = request.files.get("file")
    if not f or not f.filename:
        raise ApiError("Choose a file.")
    insert(conn(), "documents", student_id=sid, name=request.form.get("name") or f.filename, kind=request.form.get("kind", "Other"), filename=f.filename, content=f.read(), uploaded_by=current_user()["username"], uploaded_at=db.now())
    log("Document uploaded", "Students", sid, new=f.filename)
    conn().commit()
    return jsonify(ok=True)

@app.get("/api/documents/<int:did>")
@need("self.view", "students.contact", "students.edit")
def get_document(did):
    d = one(conn(), "SELECT * FROM documents WHERE id=?", (did,))
    if not d:
        raise ApiError("Document not found.", 404)
    visible_student(d["student_id"])
    return send_file(io.BytesIO(d["content"]), as_attachment=True, download_name=d["filename"], mimetype="application/octet-stream")
