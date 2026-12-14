"""Dashboard, search, analytics, configuration, users, notifications and audit."""
import json, datetime as dt, io
from flask import request, jsonify, send_from_directory, g
from werkzeug.security import generate_password_hash
from PIL import Image
from core import *
from metrics import metrics, DEFAULT_RULES, min_attendance
from api_students import summarise, student_filters

@app.get("/api/meta")
@need()
def meta():
    c = conn()
    t = lambda sql: q(c, sql)
    return jsonify(schools=t("SELECT * FROM schools WHERE active=1 ORDER BY id"), departments=t("SELECT * FROM departments WHERE active=1 ORDER BY school_id, id"), programmes=t("SELECT * FROM programmes ORDER BY id"),
                   years=t("SELECT * FROM academic_years ORDER BY year_no"), sections=t("SELECT * FROM sections ORDER BY year_no, name"), regulations=t("SELECT * FROM academic_regulations"),
                   batches=t("SELECT * FROM academic_batches ORDER BY start_year DESC"), subjects=t("SELECT id, code, name, department_id, programme_id, semester FROM subjects ORDER BY code"),
                   exam_types=get_setting(c, "exam_types"), slots=get_setting(c, "slot_templates"), academic_year=get_setting(c, "academic_year"))

@app.get("/api/dashboard")
@need()
def dashboard():
    c, u = conn(), current_user()
    today = dt.date.today().isoformat()
    role = u["role"]
    cards, charts, upcoming = [], [], []
    def card(label, value, link="", tone=""):
        cards.append(dict(label=label, value=value, link=link, tone=tone))
    def up(where="1=1", args=()):
        return q(c, f"""SELECT t.exam_date date, t.slot, j.code, j.name, x.name session FROM exam_timetable t JOIN exam_sessions x ON x.published_version_id=t.version_id JOIN exam_subjects es ON es.id=t.exam_subject_id
            JOIN subjects j ON j.id=es.subject_id WHERE t.exam_date>=? AND {where} ORDER BY t.exam_date, t.start_time LIMIT 8""", [today, *args])
    if role == "student":
        m = metrics(c, "s.id=?", (u["student_id"],))[u["student_id"]]
        card("Attendance", f"{m['attendance']}%", "/my/profile")
        card("Active arrears", m["arrears"], "/my/profile")
        card("Fee outstanding", f"Rs {m['outstanding']:,.0f}", "/my/profile")
        card("Examination eligibility", m["eligibility"], "/my/profile")
        card("Hall tickets", one(c, "SELECT COUNT(*) n FROM hall_tickets WHERE student_id=? AND status='Issued'", (u["student_id"],))["n"], "/my/hallticket")
        upcoming = up("es.id IN (SELECT exam_subject_id FROM exam_candidates WHERE student_id=?)", [u["student_id"]])
    elif role == "invigilator":
        rows = q(c, "SELECT h.exam_date date, h.slot, hl.name hall, h.student_count n FROM invigilator_assignments ia JOIN invigilators i ON i.id=ia.invigilator_id JOIN hall_allocations h ON h.id=ia.hall_allocation_id JOIN halls hl ON hl.id=h.hall_id JOIN exam_timetable_versions v ON v.id=h.version_id WHERE i.user_id=? AND v.status='published' AND h.exam_date>=? ORDER BY 1", (u["id"], today))
        card("Upcoming duties", len(rows), "/ops/duties")
        card("Candidates in my halls", sum(r["n"] for r in rows), "/ops/duties")
        card("Next duty", f"{rows[0]['date']} {rows[0]['slot']}" if rows else "None", "/ops/duties")
        upcoming = [dict(date=r["date"], slot=r["slot"], code=r["hall"], name=f"{r['n']} candidates", session="") for r in rows[:8]]
    else:
        w, a = scope("s")
        ms = metrics(c, w, a)
        s = summarise(ms)
        card("My students" if role in ("hod", "faculty") else "Total students", s["total"], "/students")
        if role != "finance":
            card("Attendance shortage", s["shortage"], "/students", "warn")
            card("Students with arrears", s["arrears"], "/students", "warn")
            card("Fully eligible", s["eligible"], "/students", "ok")
        if "fees.view" in u["perms"]:
            card("Fee defaulters", s["defaulters"], "/students", "bad")
            card("Overdue amount", f"Rs {sum(m['overdue'] for m in ms.values()) / 1e7:.2f} Cr", "/analytics" if "reports.view" in u["perms"] else "", "bad")
        if role == "faculty":
            card("Assigned classes", one(c, "SELECT COUNT(*) n FROM faculty_assignments WHERE user_id=?", (u["id"],))["n"], "/faculty")
        if role in ("superadmin", "coe", "examcell"):
            card("Examination sessions", one(c, "SELECT COUNT(*) n FROM exam_sessions")["n"], "/scheduler")
            card("Timetables awaiting action", one(c, "SELECT COUNT(*) n FROM exam_sessions WHERE status IN('draft','scheduled','submitted','approved')")["n"], "/scheduler", "warn")
            card("Hall tickets issued", one(c, "SELECT COUNT(*) n FROM hall_tickets WHERE status='Issued'")["n"], "/ops/tickets", "ok")
        names = q(c, f"SELECT CASE WHEN {int(role in ('hod', 'faculty'))} THEN y.label||' '||x.name ELSE sc.code END k, COUNT(*) v FROM students s JOIN departments d ON d.id=s.department_id JOIN schools sc ON sc.id=d.school_id JOIN sections x ON x.id=s.section_id LEFT JOIN academic_years y ON y.year_no=s.year_no WHERE {w} GROUP BY k ORDER BY MIN(sc.id), k", a)
        charts.append(dict(title="Student strength", data=[[r["k"], r["v"]] for r in names]))
        if role != "finance":
            bands = {"Below 65%": 0, "65-75%": 0, "75-85%": 0, "85%+": 0}
            for m in ms.values():
                p = m["attendance"] or 0
                bands["Below 65%" if p < 65 else "65-75%" if p < 75 else "75-85%" if p < 85 else "85%+"] += 1
            charts.append(dict(title="Attendance distribution", data=list(bands.items())))
        else:
            charts.append(dict(title="Fee payment status", data=[[k, sum(m["fee_status"] == k for m in ms.values())] for k in ("Paid", "Partially paid", "Pending", "Overdue")]))
        dep = u["department_id"] if role in ("hod", "faculty") else None
        upcoming = up("j.department_id=?", [dep]) if dep else up() if role != "finance" else []
    return jsonify(cards=cards, charts=charts, upcoming=upcoming)

@app.get("/api/search")
@need()
def search():
    c = conn()
    term = request.args.get("q", "").strip()
    if len(term) < 2:
        return jsonify([])
    like = f"%{term}%"
    w, a = scope("s")
    out = [dict(type="Student", label=f"{r['register_no']} - {r['name']}", link=f"/students/profile/{r['id']}") for r in q(c, f"SELECT s.id, s.register_no, s.name FROM students s WHERE (s.name LIKE ? OR s.register_no LIKE ?) AND {w} LIMIT 8", [like, like, *a])]
    if can("students.view") and current_user()["role"] not in ("hod", "faculty"):
        out += [dict(type="School", label=r["name"], link=f"/students/school/{r['id']}") for r in q(c, "SELECT * FROM schools WHERE name LIKE ? LIMIT 4", (like,))]
        out += [dict(type="Department", label=r["name"], link=f"/students/school/{r['school_id']}?department={r['id']}") for r in q(c, "SELECT * FROM departments WHERE name LIKE ? OR code LIKE ? LIMIT 4", (like, like))]
    if can("exams.view"):
        published = "" if can("exams.manage") or can("exams.approve") else "AND published_version_id IS NOT NULL"
        out += [dict(type="Examination", label=r["name"], link=f"/scheduler/{r['id']}") for r in q(c, f"SELECT id, name FROM exam_sessions WHERE name LIKE ? {published} LIMIT 4", (like,))]
    if can("halls.view"):
        out += [dict(type="Hall", label=f"{r['code']} - {r['name']}", link=f"/halls/{r['id']}") for r in q(c, "SELECT * FROM halls WHERE name LIKE ? OR code LIKE ? LIMIT 4", (like, like))]
    return jsonify(out)

@app.get("/api/analytics")
@need("reports.view")
def analytics():
    c = conn()
    where, args = student_filters()
    if request.args.get("semester"):
        where += " AND s.semester=?"; args.append(int(request.args["semester"]))
    xid = request.args.get("session_id", type=int)
    if xid:
        where += " AND s.id IN (SELECT ec.student_id FROM exam_candidates ec JOIN exam_subjects es ON es.id=ec.exam_subject_id WHERE es.session_id=?)"; args.append(xid)
    ms = metrics(c, where, args)
    sub = f"SELECT s.id FROM students s WHERE {where}"
    pairs = lambda sql: [[r["k"], r["v"]] for r in q(c, sql.format(sub=sub), args if "{sub}" in sql else [])]
    v = list(ms.values())
    sx = f" AND es.session_id={xid}" if xid else ""
    counts = dict(schools=one(c, f"SELECT COUNT(DISTINCT d.school_id) n FROM students s JOIN departments d ON d.id=s.department_id WHERE {where}", args)["n"],
                  departments=one(c, f"SELECT COUNT(DISTINCT s.department_id) n FROM students s WHERE {where}", args)["n"],
                  programmes=one(c, f"SELECT COUNT(DISTINCT s.programme_id) n FROM students s WHERE {where}", args)["n"], students=len(v),
                  batches=one(c, f"SELECT COUNT(DISTINCT s.batch_id) n FROM students s WHERE {where}", args)["n"], sessions=one(c, "SELECT COUNT(*) n FROM exam_sessions")["n"],
                  candidates=one(c, f"SELECT COUNT(DISTINCT ec.student_id) n FROM exam_candidates ec JOIN exam_subjects es ON es.id=ec.exam_subject_id WHERE ec.student_id IN ({sub}){sx}", args)["n"])
    bands = lambda key, edges: [[label, sum(1 for m in v if m[key] is not None and lo <= m[key] < hi)] for label, lo, hi in edges]
    charts = [
        ("Academic", "School-wise strength", pairs("SELECT sc.code k, COUNT(*) v FROM students s JOIN departments d ON d.id=s.department_id JOIN schools sc ON sc.id=d.school_id WHERE s.id IN ({sub}) GROUP BY sc.id")),
        ("Academic", "Department-wise strength", pairs("SELECT d.code k, COUNT(*) v FROM students s JOIN departments d ON d.id=s.department_id WHERE s.id IN ({sub}) GROUP BY d.id")),
        ("Academic", "Attendance distribution", bands("attendance", [("<65%", 0, 65), ("65-75%", 65, 75), ("75-85%", 75, 85), ("85%+", 85, 101)])),
        ("Academic", "Attendance shortage by department", pairs("SELECT d.code k, SUM(p<%g) v FROM (SELECT a.student_id i, SUM(attended)*100.0/SUM(conducted) p FROM attendance a WHERE a.student_id IN ({sub}) GROUP BY 1) t JOIN students s ON s.id=t.i JOIN departments d ON d.id=s.department_id GROUP BY d.id" % float(min_attendance(c)))),
        ("Academic", "Arrears per student", [[k, sum(1 for m in v if (m["arrears"] == n if n < 3 else m["arrears"] >= 3))] for n, k in enumerate(["None", "One", "Two", "Three+"])]),
        ("Academic", "Subjects with most arrears", pairs("SELECT j.code k, COUNT(*) v FROM arrear_records a JOIN subjects j ON j.id=a.subject_id WHERE a.status='Active' AND a.student_id IN ({sub}) GROUP BY j.id ORDER BY v DESC, k LIMIT 10")),
        ("Academic", "Internal marks analysis", bands("internal_percent", [("<40%", 0, 40), ("40-60%", 40, 60), ("60-75%", 60, 75), ("75%+", 75, 101)])),
        ("Examination", "Regular vs arrear registrations", pairs("SELECT ec.candidate_type k, COUNT(*) v FROM exam_candidates ec JOIN exam_subjects es ON es.id=ec.exam_subject_id WHERE ec.student_id IN ({sub})" + sx + " GROUP BY 1")),
        ("Examination", "Examination attendance", pairs("SELECT a.status k, COUNT(*) v FROM exam_attendance a JOIN exam_subjects es ON es.id=a.exam_subject_id WHERE a.student_id IN ({sub})" + sx + " GROUP BY 1")),
        ("Examination", "Pass percentage by semester", pairs("SELECT 'Sem '||j.semester k, ROUND(SUM(r.passed)*100.0/COUNT(*),1) v FROM results r JOIN subjects j ON j.id=r.subject_id WHERE r.superseded=0 AND r.status='Published' AND r.student_id IN ({sub}) GROUP BY j.semester")),
        ("Examination", "Revaluation requests", pairs("SELECT x.status k, COUNT(*) v FROM revaluation_requests x JOIN results r ON r.id=x.result_id WHERE r.student_id IN ({sub}) GROUP BY 1")),
        ("Examination", "Hall utilisation % (upcoming)", pairs("SELECT h.code k, ROUND(AVG(a.student_count*100.0/(SELECT COUNT(*) FROM hall_seats z WHERE z.hall_id=h.id AND z.state IN('available','accessible'))),1) v FROM hall_allocations a JOIN halls h ON h.id=a.hall_id JOIN exam_timetable_versions tv ON tv.id=a.version_id WHERE tv.status='published' AND a.status='valid' GROUP BY h.id")),
    ]
    finance = None
    if can("fees.view"):
        finance = dict(payable=sum(m["payable"] for m in v), collected=sum(m["paid"] for m in v), outstanding=sum(m["outstanding"] for m in v), overdue=sum(m["overdue"] for m in v))
        by = {}
        for r in q(c, f"SELECT s.id, d.code FROM students s JOIN departments d ON d.id=s.department_id WHERE {where}", args):
            b = by.setdefault(r["code"], [0, 0, 0, 0]); m = ms[r["id"]]
            b[0] += m["payable"]; b[1] += m["paid"]; b[2] += m["outstanding"]; b[3] += m["overdue"] > 0
        finance["departments"] = [dict(dept=k, payable=b[0], collected=b[1], outstanding=b[2], defaulters=b[3]) for k, b in sorted(by.items())]
        charts.append(("Financial", "Fee defaulters by department", [[d["dept"], d["defaulters"]] for d in finance["departments"]]))
        charts.append(("Financial", "Payment status", [[k, sum(m["fee_status"] == k for m in v)] for k in ("Paid", "Partially paid", "Pending", "Overdue")]))
    if current_user()["role"] == "finance":
        charts = [x for x in charts if x[0] == "Financial"]
    if request.args.get("format"):
        rows = [dict(section="University", metric=k, label="", value=val) for k, val in counts.items()]
        rows += [dict(section=a, metric=b, label=k, value=val) for a, b, data in charts for k, val in data]
        if finance:
            rows += [dict(section="Financial", metric="Totals (Rs)", label=k, value=finance[k]) for k in ("payable", "collected", "outstanding", "overdue")]
        return table_response("University Analytics Report", [["section", "Section"], ["metric", "Metric"], ["label", "Item"], ["value", "Value"]], rows)
    return jsonify(counts=counts, charts=[dict(group=a, title=b, data=d) for a, b, d in charts], finance=finance)

# ------------------------------------------------------------------ configuration (generic CRUD)
# entity: (table, [(column, label, type)])  type: text | number | date | fk:<entity>
CONFIG = {
    "schools": ("schools", [("code", "Code", "text"), ("name", "School name", "text"), ("active", "Active (1/0)", "number")]),
    "departments": ("departments", [("school_id", "School", "fk:schools"), ("code", "Code", "text"), ("name", "Department", "text"), ("active", "Active (1/0)", "number")]),
    "programmes": ("programmes", [("department_id", "Department", "fk:departments"), ("code", "Code", "text"), ("name", "Programme", "text"), ("duration_years", "Years", "number")]),
    "regulations": ("academic_regulations", [("code", "Code", "text"), ("name", "Name", "text"), ("effective_from", "Effective from", "number")]),
    "batches": ("academic_batches", [("name", "Batch", "text"), ("start_year", "Start year", "number"), ("regulation_id", "Regulation", "fk:regulations")]),
    "academic_years": ("academic_years", [("year_no", "Year number", "number"), ("label", "Label", "text")]),
    "sections": ("sections", [("programme_id", "Programme", "fk:programmes"), ("year_no", "Year", "number"), ("name", "Section", "text")]),
    "subjects": ("subjects", [("code", "Code", "text"), ("name", "Subject", "text"), ("department_id", "Department", "fk:departments"), ("programme_id", "Programme", "fk:programmes"), ("semester", "Semester", "number"), ("regulation_id", "Regulation", "fk:regulations"), ("credits", "Credits", "number"), ("exam_duration", "Exam minutes", "number")]),
    "assessments": ("internal_assessments", [("subject_id", "Subject", "fk:subjects"), ("name", "Component", "text"), ("max_marks", "Max marks", "number")]),
    "fee_structures": ("fee_structures", [("programme_id", "Programme", "fk:programmes"), ("year_no", "Year", "number"), ("head", "Fee head", "text"), ("amount", "Amount", "number"), ("due_date", "Due date", "date")]),
}

def config_spec(entity, write=False):
    if entity not in CONFIG:
        raise ApiError("Unknown configuration item.", 404)
    if write and not (can("config.manage") or (entity == "fee_structures" and can("fees.manage"))):
        raise ApiError("Your role cannot change this configuration.", 403)
    if not write and not (can("config.view") or can("config.manage") or (entity == "fee_structures" and can("fees.view"))):
        raise ApiError("Your role cannot view configuration.", 403)
    return CONFIG[entity]

@app.get("/api/config/<entity>")
@need("config.view", "config.manage", "fees.manage")
def config_list(entity):
    table, fields = config_spec(entity)
    c = conn()
    options = {}
    for _, _, t in fields:
        if t.startswith("fk:"):
            other = CONFIG[t[3:]][0]
            label = "code||' - '||name" if t[3:] in ("departments", "programmes", "subjects", "regulations") else "name"
            options[t] = q(c, f"SELECT id, {label} label FROM {other} ORDER BY label")
    return jsonify(fields=fields, rows=q(c, f"SELECT * FROM {table} ORDER BY id"), options=options)

def clean(fields, d):
    out = {}
    for col, label, t in fields:
        v = d.get(col)
        if v in (None, ""):
            raise ApiError(f"{label} is required.")
        if t == "number" or t.startswith("fk:"):
            v = float(v)
            v = int(v) if v.is_integer() else v
        elif t == "date":
            dt.date.fromisoformat(v)
        out[col] = v
    return out

@app.post("/api/config/<entity>")
@app.put("/api/config/<entity>/<int:rid>")
@need("config.manage", "fees.manage")
def config_save(entity, rid=None):
    table, fields = config_spec(entity, True)
    c = conn()
    d = clean(fields, {**({"active": 1} if not rid else {}), **body()})
    if rid:
        old = one(c, f"SELECT * FROM {table} WHERE id=?", (rid,))
        c.execute(f"UPDATE {table} SET {','.join(k + '=?' for k in d)} WHERE id=?", [*d.values(), rid])
    else:
        old, rid = None, insert(c, table, **d)
    if entity == "fee_structures":
        # new structures create obligations for matching students; existing obligations are history and stay unchanged
        c.execute("INSERT OR IGNORE INTO student_fee_obligations(student_id,head,academic_year,amount,due_date) SELECT id,?,?,?,? FROM students WHERE programme_id=? AND year_no=? AND status='Active'",
                  (d["head"], get_setting(c, "academic_year"), d["amount"], d["due_date"], d["programme_id"], d["year_no"]))
    log("Configuration saved", "Configuration", f"{entity} {rid}", old, d)
    c.commit()
    return jsonify(id=rid)

@app.delete("/api/config/<entity>/<int:rid>")
@need("config.manage", "fees.manage")
def config_delete(entity, rid):
    table, _ = config_spec(entity, True)
    old = one(conn(), f"SELECT * FROM {table} WHERE id=?", (rid,))
    conn().execute(f"DELETE FROM {table} WHERE id=?", (rid,))
    log("Configuration deleted", "Configuration", f"{entity} {rid}", old)
    conn().commit()
    return jsonify(ok=True)

SETTING_KEYS = ["university", "academic_year", "rules", "exam_types", "slot_templates", "ticket_instructions", "students_per_invigilator"]

@app.get("/api/settings")
@need("config.view", "config.manage", "settings.manage")
def settings_get():
    return jsonify({k: get_setting(conn(), k) for k in SETTING_KEYS})

@app.put("/api/settings")
@need("config.manage")
def settings_put():
    c = conn()
    for k, v in body().items():
        if k not in SETTING_KEYS:
            raise ApiError("Unknown setting.")
        if k == "rules":
            for name in DEFAULT_RULES:
                r = v[name]
                if r["mode"] not in ("block", "warn") or (r["enabled"] and r["mode"] == "block" and not str(r.get("authority", "")).strip()):
                    raise ApiError(f"The {name} rule can block students only when an authorising rule reference is recorded.")
            a = v["attendance"]
            a["minimum"], a["conditional_from"] = float(a["minimum"]), float(a["conditional_from"])
            if not 0 <= a["conditional_from"] <= a["minimum"] <= 100:
                raise ApiError("Attendance thresholds must satisfy 0 <= condonation <= minimum <= 100.")
            v["academic"]["min_internal_percent"] = int(v["academic"]["min_internal_percent"])
            v["fee"]["overdue_limit"] = float(v["fee"]["overdue_limit"])
        if k == "university":
            if not str(v.get("name", "")).strip():
                raise ApiError("University name is required.")
            v["logo"] = get_setting(c, "university")["logo"]
        if k == "students_per_invigilator":
            v = max(1, int(v))
        old = get_setting(c, k)
        db.set_setting(c, k, v)
        if old != v:
            log("Setting changed", "Configuration", k, old, v)
    c.commit()
    return jsonify(ok=True)

@app.post("/api/settings/logo")
@need("config.manage")
def logo_upload():
    try:
        im = Image.open(request.files["file"].stream).convert("RGBA")
    except Exception:
        raise ApiError("Upload a PNG or JPEG image.")
    im.thumbnail((400, 400))
    os.makedirs(os.path.join(ROOT, "static", "uploads"), exist_ok=True)
    im.save(os.path.join(ROOT, "static", "uploads", "logo.png"))
    u = get_setting(conn(), "university")
    u["logo"] = f"/static/uploads/logo.png?v={int(dt.datetime.now().timestamp())}"
    db.set_setting(conn(), "university", u)
    log("Logo changed", "Configuration", "university")
    conn().commit()
    return jsonify(ok=True)

# ------------------------------------------------------------------ roles and users
@app.get("/api/roles")
@need("users.manage")
def roles():
    c = conn()
    rows = q(c, "SELECT * FROM roles ORDER BY id")
    for r in rows:
        r["perms"] = [p["perm"] for p in q(c, "SELECT perm FROM permissions WHERE role_id=?", (r["id"],))]
    from seed import ALL_PERMS
    return jsonify(roles=rows, all=ALL_PERMS)

@app.put("/api/roles/<int:rid>")
@need("users.manage")
def set_role(rid):
    from seed import ALL_PERMS
    c = conn()
    r = one(c, "SELECT * FROM roles WHERE id=?", (rid,))
    if not r or r["key"] in ("superadmin", "student", "invigilator"):
        raise ApiError("Permissions of this role are fixed.", 409)
    new = sorted(set(body()["perms"]) & set(ALL_PERMS) - {"users.manage", "self.view"})
    old = [p["perm"] for p in q(c, "SELECT perm FROM permissions WHERE role_id=?", (rid,))]
    c.execute("DELETE FROM permissions WHERE role_id=?", (rid,))
    for p in new:
        insert(c, "permissions", role_id=rid, perm=p)
    log("Permissions changed", "User Management", r["name"], old, new)
    c.commit()
    return jsonify(ok=True)

@app.get("/api/users")
@need("users.manage")
def users():
    return jsonify(q(conn(), "SELECT u.id, u.username, u.full_name, r.key role, r.name role_name, u.department_id, d.code dept, u.student_id, s.register_no, u.active FROM users u JOIN roles r ON r.id=u.role_id LEFT JOIN departments d ON d.id=u.department_id LEFT JOIN students s ON s.id=u.student_id ORDER BY u.id"))

@app.post("/api/users")
@app.put("/api/users/<int:uid>")
@need("users.manage")
def save_user(uid=None):
    c, d = conn(), body()
    old = one(c, "SELECT u.*, r.key role FROM users u JOIN roles r ON r.id=u.role_id WHERE u.id=?", (uid,)) if uid else None
    role = one(c, "SELECT * FROM roles WHERE key=?", (d.get("role") or (old or {}).get("role"),))
    if not role:
        raise ApiError("Select a role.")
    vals = dict(username=str(d.get("username") or (old or {}).get("username", "")).strip().lower(), full_name=d.get("full_name") or (old or {}).get("full_name"), role_id=role["id"],
                department_id=d.get("department_id") or None, active=int(bool(d.get("active", True))), student_id=None)
    if not vals["username"] or not vals["full_name"]:
        raise ApiError("Username and full name are required.")
    if role["key"] in ("hod", "faculty") and not vals["department_id"]:
        raise ApiError("HOD and Faculty accounts need a department.")
    if role["key"] == "student":
        s = one(c, "SELECT * FROM students WHERE register_no=?", (str(d.get("register_no", "")).upper(),))
        if not s:
            raise ApiError("A student account needs a valid register number.")
        vals["student_id"], vals["department_id"] = s["id"], s["department_id"]
    if uid == current_user()["id"] and (not vals["active"] or role["key"] != current_user()["role"]):
        raise ApiError("You cannot deactivate or change the role of your own account.")
    password = d.get("password")
    if password:
        if len(password) < 8:
            raise ApiError("Passwords need at least 8 characters.")
        vals["password_hash"] = generate_password_hash(password)
    elif not uid:
        raise ApiError("Set an initial password.")
    if uid:
        c.execute(f"UPDATE users SET {','.join(k + '=?' for k in vals)} WHERE id=?", [*vals.values(), uid])
    else:
        uid = insert(c, "users", **vals)
    if role["key"] == "invigilator":
        c.execute("INSERT OR IGNORE INTO invigilators(user_id,staff_no,name,department_id) VALUES(?,?,?,?)", (uid, f"STAFF-{uid:04d}", vals["full_name"], vals["department_id"]))
    log("User saved", "User Management", vals["username"], {k: old[k] for k in ("role", "active")} if old else None, dict(role=role["key"], active=vals["active"], password_reset=bool(password)))
    c.commit()
    return jsonify(id=uid)

@app.get("/api/users/<int:uid>/assignments")
@need("users.manage")
def user_assignments(uid):
    return jsonify(q(conn(), "SELECT f.id, j.code, j.name, x.name section, x.year_no FROM faculty_assignments f JOIN subjects j ON j.id=f.subject_id JOIN sections x ON x.id=f.section_id WHERE f.user_id=?", (uid,)))

@app.post("/api/users/<int:uid>/assignments")
@need("users.manage")
def add_assignment(uid):
    c, d = conn(), body()
    if not one(c, "SELECT 1 x FROM subjects j JOIN sections x ON x.programme_id=j.programme_id AND x.year_no=(j.semester+1)/2 WHERE j.id=? AND x.id=?", (d["subject_id"], d["section_id"])):
        raise ApiError("The section must belong to the subject's programme and year.")
    insert(c, "faculty_assignments", user_id=uid, subject_id=d["subject_id"], section_id=d["section_id"])
    log("Faculty assignment added", "User Management", uid, new=d)
    c.commit()
    return jsonify(ok=True)

@app.delete("/api/assignments/<int:aid>")
@need("users.manage")
def del_assignment(aid):
    conn().execute("DELETE FROM faculty_assignments WHERE id=?", (aid,))
    log("Faculty assignment removed", "User Management", aid)
    conn().commit()
    return jsonify(ok=True)

# ------------------------------------------------------------------ approvals, notifications, audit
@app.post("/api/approvals")
@need("approvals.submit")
def approvals():
    c, u, d = conn(), current_user(), body()
    note = str(d.get("note", "")).strip()[:500]
    if not note:
        raise ApiError("Enter the recommendation or approval note.")
    notify(c, [r["id"] for r in q(c, "SELECT u.id FROM users u JOIN roles r ON r.id=u.role_id WHERE r.key IN('coe','examcell')")], f"HOD submission: {d.get('subject', 'Approval')}", f"{u['full_name']}: {note}", "")
    log("HOD approval submitted", "Approvals", d.get("subject", ""), new=note)
    c.commit()
    return jsonify(ok=True)

@app.get("/api/notifications")
@need()
def notifications():
    return jsonify(q(conn(), "SELECT * FROM notifications WHERE user_id=? ORDER BY id DESC LIMIT 100", (current_user()["id"],)))

@app.post("/api/notifications/read")
@need()
def read_notifications():
    d = body()
    if d.get("id"):
        conn().execute("UPDATE notifications SET is_read=1 WHERE id=? AND user_id=?", (d["id"], current_user()["id"]))
    else:
        conn().execute("UPDATE notifications SET is_read=1 WHERE user_id=?", (current_user()["id"],))
    conn().commit()
    return jsonify(ok=True)

@app.post("/api/notifications/remind")
@need("ops.manage")
def remind():
    c = conn()
    until = (dt.date.today() + dt.timedelta(days=14)).isoformat()
    users = [r["id"] for r in q(c, """SELECT DISTINCT u.id FROM users u JOIN exam_candidates ec ON ec.student_id=u.student_id JOIN exam_subjects es ON es.id=ec.exam_subject_id JOIN exam_sessions x ON x.id=es.session_id
        JOIN exam_timetable t ON t.version_id=x.published_version_id AND t.exam_subject_id=es.id WHERE t.exam_date BETWEEN date('now') AND ?""", (until,))]
    notify(c, users, "Examination reminder", "You have examinations in the next 14 days. Check your timetable and hall ticket.", "/my/timetable")
    log("Examination reminders sent (in-app)", "Notifications", "", new=len(users))
    c.commit()
    return jsonify(sent=len(users))

@app.get("/api/audit")
@need("audit.view")
def audit_list():
    rows = q(conn(), "SELECT * FROM audit_logs ORDER BY id DESC LIMIT 3000")
    return table_response("Audit Log", [["at", "Timestamp"], ["username", "User"], ["action", "Action"], ["module", "Module"], ["record_ref", "Record"], ["old_value", "Previous value"], ["new_value", "New value"]], rows)

@app.post("/api/admin/reset")
@need("settings.manage")
def reset():
    if not DEMO_MODE:
        raise ApiError("Reset is only available in demo mode.", 403)
    c = g.pop("db", None)
    if c:
        c.close()
    import seed
    seed.run()
    from flask import session
    session.pop("uid", None)
    return jsonify(ok=True)

@app.get("/")
def index():
    return send_from_directory(app.static_folder, "index.html")

@app.get("/healthz")
def healthz():
    return "ok"
