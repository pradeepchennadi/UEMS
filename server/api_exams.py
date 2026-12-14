"""Examination sessions, scheduling, conflict analysis, approval and publication."""
import json, datetime as dt
from flask import request, jsonify
from core import *
from scheduler import Problem, STRATEGIES
import halls as H

def get_session(xid):
    x = one(conn(), "SELECT * FROM exam_sessions WHERE id=?", (xid,))
    if not x:
        raise ApiError("Examination session not found.", 404)
    for k in ("weekdays", "slots", "holidays", "restricted"):
        x[k] = json.loads(x[k])
    return x

def get_version(vid):
    v = one(conn(), "SELECT * FROM exam_timetable_versions WHERE id=?", (vid,))
    if not v:
        raise ApiError("Timetable version not found.", 404)
    if not can("exams.manage") and not can("exams.approve") and v["status"] != "published":
        raise ApiError("Only published timetables are visible to your role.", 403)
    return v

def assignment_of(vid):
    return {r["exam_subject_id"]: (r["exam_date"], r["slot"]) for r in q(conn(), "SELECT * FROM exam_timetable WHERE version_id=?", (vid,))}

def refresh_status(c, xid):
    x = one(c, "SELECT * FROM exam_sessions WHERE id=?", (xid,))
    if x["status"] == "completed":
        return
    states = [r["status"] for r in q(c, "SELECT status FROM exam_timetable_versions WHERE session_id=?", (xid,))]
    status = next((s for s in ("published", "approved", "submitted") if s in states), "scheduled" if states else "draft")
    c.execute("UPDATE exam_sessions SET status=? WHERE id=?", (status, xid))

@app.get("/api/exams")
@need("exams.view")
def exams():
    c = conn()
    u = current_user()
    manage = can("exams.manage") or can("exams.approve")
    dep = u["department_id"] if u["role"] in ("hod", "faculty") else None
    sessions = q(c, f"""SELECT x.*, (SELECT COUNT(*) FROM exam_subjects es WHERE es.session_id=x.id) subjects,
        (SELECT COUNT(*) FROM exam_candidates ec JOIN exam_subjects es ON es.id=ec.exam_subject_id JOIN students s ON s.id=ec.student_id WHERE es.session_id=x.id {'AND s.department_id=%d' % dep if dep else ''}) registrations
        FROM exam_sessions x {'' if manage else 'WHERE x.published_version_id IS NOT NULL'} ORDER BY x.start_date DESC""")
    conflicts = 0
    for x in sessions:
        v = one(c, "SELECT stats FROM exam_timetable_versions WHERE session_id=? ORDER BY CASE status WHEN 'published' THEN 0 ELSE 1 END, id DESC LIMIT 1", (x["id"],))
        x["conflicts"] = json.loads(v["stats"])["violations"] if v else 0
        conflicts += x["conflicts"]
    today = dt.date.today().isoformat()
    stats = dict(active=sum(x["status"] != "completed" for x in sessions),
                 upcoming=one(c, "SELECT COUNT(*) n FROM exam_timetable t JOIN exam_sessions x ON x.published_version_id=t.version_id WHERE t.exam_date>=?", (today,))["n"],
                 subjects=sum(x["subjects"] for x in sessions), candidates=sum(x["registrations"] for x in sessions),
                 pending=sum(x["status"] in ("draft", "scheduled", "submitted", "approved") for x in sessions), conflicts=conflicts,
                 published=sum(x["published_version_id"] is not None for x in sessions))
    return jsonify(stats=stats, sessions=sessions)

def validate_session(d):
    for k in ("name", "exam_type", "start_date", "end_date"):
        if not d.get(k):
            raise ApiError(f"{k.replace('_', ' ').title()} is required.")
    a, b = dt.date.fromisoformat(d["start_date"]), dt.date.fromisoformat(d["end_date"])
    if b < a or (b - a).days > 120:
        raise ApiError("End date must be after the start date and within 120 days.")
    if not d.get("weekdays"):
        raise ApiError("Select at least one examination weekday.")
    slots = d.get("slots") or []
    if not slots or any(not s.get("name") or not s.get("start") or not s.get("end") or s["start"] >= s["end"] for s in slots) or len({s["name"] for s in slots}) != len(slots):
        raise ApiError("Each session needs a unique name and a start time before its end time.")
    for key in ("holidays", "restricted"):
        for day in d.get(key, []):
            dt.date.fromisoformat(day)
    if int(d.get("max_per_day", 1)) < 1 or int(d.get("min_gap_days", 0)) < 0:
        raise ApiError("Daily maximum must be at least 1 and the preparation gap cannot be negative.")
    return dict(name=d["name"], academic_year=d.get("academic_year"), exam_type=d["exam_type"], semesters=str(d.get("semesters", "")), regulation_id=d.get("regulation_id") or None,
                start_date=d["start_date"], end_date=d["end_date"], weekdays=json.dumps(d["weekdays"]), slots=json.dumps(slots), duration_min=int(d.get("duration_min", 180)),
                max_per_day=int(d.get("max_per_day", 1)), min_gap_days=int(d.get("min_gap_days", 0)), holidays=json.dumps(d.get("holidays", [])), restricted=json.dumps(d.get("restricted", [])))

def autoload(c, xid, department_ids, semesters, regular, arrear):
    if not department_ids:
        raise ApiError("Select at least one department.")
    x = one(c, "SELECT duration_min FROM exam_sessions WHERE id=?", (xid,))
    ids = [int(i) for i in department_ids]
    marks = ",".join("?" * len(ids))
    def ensure(rows):
        for r in rows:
            c.execute("INSERT OR IGNORE INTO exam_subjects(session_id,subject_id,duration_min) VALUES(?,?,?)", (xid, r["id"], x["duration_min"]))
    added = {"Regular": 0, "Arrear": 0}
    if regular:
        sems = [int(s) for s in semesters]
        if not sems:
            raise ApiError("Select the semesters for regular candidates.")
        sm = ",".join("?" * len(sems))
        ensure(q(c, f"SELECT DISTINCT j.id FROM subjects j JOIN students s ON s.department_id=j.department_id AND s.semester=j.semester WHERE j.department_id IN ({marks}) AND j.semester IN ({sm})", ids + sems))
        added["Regular"] = c.execute(f"""INSERT OR IGNORE INTO exam_candidates(exam_subject_id,student_id,candidate_type) SELECT es.id, s.id, 'Regular' FROM exam_subjects es JOIN subjects j ON j.id=es.subject_id
            JOIN students s ON s.department_id=j.department_id AND s.semester=j.semester AND s.status='Active' WHERE es.session_id=? AND j.department_id IN ({marks}) AND j.semester IN ({sm})""", [xid, *ids, *sems]).rowcount
    if arrear:
        ensure(q(c, f"SELECT DISTINCT a.subject_id id FROM arrear_records a JOIN students s ON s.id=a.student_id WHERE a.status='Active' AND s.department_id IN ({marks})", ids))
        added["Arrear"] = c.execute(f"""INSERT OR IGNORE INTO exam_candidates(exam_subject_id,student_id,candidate_type) SELECT es.id, a.student_id, 'Arrear' FROM exam_subjects es
            JOIN arrear_records a ON a.subject_id=es.subject_id AND a.status='Active' JOIN students s ON s.id=a.student_id WHERE es.session_id=? AND s.department_id IN ({marks})""", [xid, *ids]).rowcount
    return added

@app.post("/api/exams")
@need("exams.manage")
def create_exam():
    c, d = conn(), body()
    vals = validate_session(d)
    xid = insert(c, "exam_sessions", **vals, created_at=db.now())
    added = autoload(c, xid, d["department_ids"], d.get("load_semesters", []), d.get("load_regular"), d.get("load_arrear")) if d.get("department_ids") else None
    log("Examination session created", "Examination Scheduler", xid, new=vals["name"])
    c.commit()
    return jsonify(id=xid, added=added)

def editable(x):
    if x["status"] in ("approved", "published", "completed"):
        raise ApiError("This session is approved or published. Use 'Revise' on the timetable to change it.", 409)

@app.put("/api/exams/<int:xid>")
@need("exams.manage")
def update_exam(xid):
    editable(get_session(xid))
    vals = validate_session(body())
    conn().execute(f"UPDATE exam_sessions SET {','.join(k + '=?' for k in vals)} WHERE id=?", [*vals.values(), xid])
    log("Examination session updated", "Examination Scheduler", xid, new=vals)
    conn().commit()
    return jsonify(ok=True)

@app.delete("/api/exams/<int:xid>")
@need("exams.manage")
def delete_exam(xid):
    x = get_session(xid)
    editable(x)
    if one(conn(), "SELECT 1 x FROM results WHERE session_id=?", (xid,)):
        raise ApiError("Sessions with results are kept for history.", 409)
    conn().execute("DELETE FROM exam_sessions WHERE id=?", (xid,))
    log("Draft examination session deleted", "Examination Scheduler", xid, old=x["name"])
    conn().commit()
    return jsonify(ok=True)

@app.get("/api/exams/<int:xid>")
@need("exams.view")
def exam_detail(xid):
    c = conn()
    x = get_session(xid)
    manage = can("exams.manage") or can("exams.approve")
    if not manage and not x["published_version_id"]:
        raise ApiError("This session is not published.", 403)
    subjects = q(c, """SELECT es.id, j.id subject_id, j.code, j.name, d.code dept, p.name programme, j.semester, es.duration_min,
        SUM(ec.candidate_type='Regular') regular, SUM(ec.candidate_type='Arrear') arrear, COUNT(ec.id) candidates
        FROM exam_subjects es JOIN subjects j ON j.id=es.subject_id JOIN departments d ON d.id=j.department_id JOIN programmes p ON p.id=j.programme_id
        LEFT JOIN exam_candidates ec ON ec.exam_subject_id=es.id WHERE es.session_id=? GROUP BY es.id ORDER BY j.code""", (xid,))
    versions = q(c, f"SELECT * FROM exam_timetable_versions WHERE session_id=? {'' if manage else 'AND status=' + chr(39) + 'published' + chr(39)} ORDER BY version_no DESC", (xid,))
    for v in versions:
        v["stats"], v["history"] = json.loads(v["stats"]), json.loads(v["history"])
    constraints = q(c, "SELECT k.*, j.code FROM exam_constraints k JOIN exam_subjects es ON es.id=k.exam_subject_id JOIN subjects j ON j.id=es.subject_id WHERE k.session_id=?", (xid,))
    graph = None
    if manage:
        p = Problem(c, xid)
        edges = sum(len(v) for v in p.neigh.values()) // 2
        top = sorted(((len(s), a, b) for a, n in p.neigh.items() for b, s in n.items() if a < b), reverse=True)[:12]
        issues = []
        if not p.subjects:
            issues.append("No subjects have been added.")
        for e, s in p.students_of.items():
            if not s:
                issues.append(f"{p.subjects[e]['code']} has no candidates.")
        stale = q(c, """SELECT s.register_no, j.code FROM exam_candidates ec JOIN exam_subjects es ON es.id=ec.exam_subject_id JOIN subjects j ON j.id=es.subject_id JOIN students s ON s.id=ec.student_id
            LEFT JOIN arrear_records a ON a.student_id=s.id AND a.subject_id=j.id AND a.status='Active' WHERE es.session_id=? AND ec.candidate_type='Arrear' AND a.id IS NULL""", (xid,))
        if x["status"] != "completed":
            issues += [f"{r['register_no']} is listed as arrear for {r['code']} but has no active arrear." for r in stale]
        elig = H.session_eligibility(c, xid)
        bad = sum(m["eligibility"] == "Ineligible" for m in elig.values())
        graph = dict(subjects=len(p.subjects), students=len(p.subjects_of), conflict_edges=edges, days=len(p.days), periods=len(p.periods), capacity=p.capacity, ineligible=bad, issues=issues,
                     top=[dict(a=p.subjects[a]["code"], b=p.subjects[b]["code"], shared=n) for n, a, b in top])
    return jsonify(session=x, subjects=subjects, versions=versions, constraints=constraints, graph=graph, strategies=STRATEGIES)

@app.post("/api/exams/<int:xid>/subjects")
@need("exams.manage")
def add_exam_subject(xid):
    editable(get_session(xid))
    j = one(conn(), "SELECT * FROM subjects WHERE id=?", (body()["subject_id"],))
    if not j:
        raise ApiError("Subject not found.", 404)
    insert(conn(), "exam_subjects", session_id=xid, subject_id=j["id"], duration_min=int(body().get("duration_min") or j["exam_duration"]))
    log("Subject added to session", "Examination Scheduler", xid, new=j["code"])
    conn().commit()
    return jsonify(ok=True)

@app.delete("/api/exams/<int:xid>/subjects/<int:es>")
@need("exams.manage")
def remove_exam_subject(xid, es):
    editable(get_session(xid))
    conn().execute("DELETE FROM exam_subjects WHERE id=? AND session_id=?", (es, xid))
    log("Subject removed from session", "Examination Scheduler", xid, old=es)
    conn().commit()
    return jsonify(ok=True)

@app.post("/api/exams/<int:xid>/autoload")
@need("exams.manage")
def load_candidates(xid):
    editable(get_session(xid))
    d = body()
    added = autoload(conn(), xid, d.get("department_ids"), d.get("semesters", []), d.get("regular"), d.get("arrear"))
    log("Candidates loaded from records", "Examination Scheduler", xid, new=added)
    conn().commit()
    return jsonify(added)

@app.post("/api/exams/<int:xid>/constraints")
@need("exams.manage")
def add_constraint(xid):
    x, d = get_session(xid), body()
    editable(x)
    if not one(conn(), "SELECT 1 x FROM exam_subjects WHERE id=? AND session_id=?", (d["exam_subject_id"], xid)):
        raise ApiError("Subject is not in this session.")
    dt.date.fromisoformat(d["exam_date"])
    insert(conn(), "exam_constraints", session_id=xid, exam_subject_id=d["exam_subject_id"], kind=d["kind"], exam_date=d["exam_date"], slot=d["slot"])
    conn().commit()
    return jsonify(ok=True)

@app.delete("/api/constraints/<int:cid>")
@need("exams.manage")
def del_constraint(cid):
    r = one(conn(), "SELECT session_id FROM exam_constraints WHERE id=?", (cid,))
    if r:
        editable(get_session(r["session_id"]))
        conn().execute("DELETE FROM exam_constraints WHERE id=?", (cid,))
        conn().commit()
    return jsonify(ok=True)

def history(c, vid, what):
    v = one(c, "SELECT history FROM exam_timetable_versions WHERE id=?", (vid,))
    h = json.loads(v["history"]) + [dict(at=db.now(), by=current_user()["username"], what=what)]
    c.execute("UPDATE exam_timetable_versions SET history=? WHERE id=?", (json.dumps(h[-200:]), vid))

def new_version(c, xid, strategy, assign, stats, p, what):
    n = one(c, "SELECT COALESCE(MAX(version_no),0)+1 n FROM exam_timetable_versions WHERE session_id=?", (xid,))["n"]
    vid = insert(c, "exam_timetable_versions", session_id=xid, version_no=n, strategy=strategy, stats=json.dumps(stats), created_by=current_user()["username"], created_at=db.now())
    for e, (d, sl) in assign.items():
        t = p.slots[sl]
        insert(c, "exam_timetable", version_id=vid, exam_subject_id=e, exam_date=d, slot=sl, start_time=t["start"], end_time=t["end"])
    history(c, vid, what)
    return vid

@app.post("/api/exams/<int:xid>/generate")
@need("exams.manage")
def generate(xid):
    c = conn()
    x = get_session(xid)
    if x["status"] == "completed":
        raise ApiError("This session is completed.", 409)
    strategy = body().get("strategy", "balanced")
    if strategy not in STRATEGIES:
        raise ApiError("Unknown strategy.")
    c.execute("BEGIN IMMEDIATE")
    p = Problem(c, xid)
    if not p.subjects or not p.subjects_of:
        raise ApiError("Add subjects and candidates before generating a timetable.")
    assign, notes = p.solve(strategy)
    stats = p.stats(assign, notes)
    vid = new_version(c, xid, strategy, assign, stats, p, f"Generated ({STRATEGIES[strategy]})")
    refresh_status(c, xid)
    log("Examination schedule created", "Examination Scheduler", f"session {xid} version {vid}", new=stats)
    c.commit()
    return jsonify(id=vid, stats=stats, complete=len(assign) == len(p.subjects))

def entries(c, vid, dept=None):
    rows = q(c, f"""SELECT t.exam_subject_id, j.code, j.name, d.code dept, d.name department, j.semester, t.exam_date date, t.slot, t.start_time start, t.end_time end,
        SUM(ec.candidate_type='Regular') regular, SUM(ec.candidate_type='Arrear') arrear, COUNT(ec.id) candidates,
        (SELECT GROUP_CONCAT(DISTINCT h.code) FROM seating_allocations a JOIN halls h ON h.id=a.hall_id WHERE a.version_id=t.version_id AND a.exam_subject_id=t.exam_subject_id) halls
        FROM exam_timetable t JOIN exam_subjects es ON es.id=t.exam_subject_id JOIN subjects j ON j.id=es.subject_id JOIN departments d ON d.id=j.department_id
        LEFT JOIN exam_candidates ec ON ec.exam_subject_id=es.id WHERE t.version_id=?
        {'AND es.id IN (SELECT ec2.exam_subject_id FROM exam_candidates ec2 JOIN students s ON s.id=ec2.student_id WHERE s.department_id=%d)' % dept if dept else ''}
        GROUP BY t.id ORDER BY t.exam_date, t.start_time, j.code""", (vid,))
    for r in rows:
        r["type"] = "Regular + Arrear" if r["regular"] and r["arrear"] else "Arrear" if r["arrear"] else "Regular"
    return rows

@app.get("/api/versions/<int:vid>")
@need("exams.view")
def version_view(vid):
    c = conn()
    v = get_version(vid)
    u = current_user()
    rows = entries(c, vid, u["department_id"] if u["role"] in ("hod", "faculty") else None)
    v["stats"], v["history"] = json.loads(v["stats"]), json.loads(v["history"])
    x = get_session(v["session_id"])
    bad = set()
    if can("exams.manage") or can("exams.approve"):
        p = Problem(c, v["session_id"])
        if x["status"] != "completed" and v["status"] != "superseded":
            violations = p.validate(assignment_of(vid))
            bad = {i for y in violations for i in (y["subject_a"], y["subject_b"]) if i}
            v["stats"] = p.stats(assignment_of(vid), v["stats"]["notes"])
    for r in rows:
        r["status"] = "Conflict" if r["exam_subject_id"] in bad else v["status"].title()
    return table_response(f"Examination Timetable - {x['name']} v{v['version_no']}",
                          [["date", "Date"], ["slot", "Session"], ["start", "Start"], ["end", "End"], ["code", "Code"], ["name", "Subject"], ["dept", "Dept"], ["semester", "Sem"], ["type", "Type"], ["candidates", "Candidates"], ["halls", "Halls"], ["status", "Status"]],
                          rows, version=v, session=x)

@app.get("/api/versions/<int:vid>/student")
@need("exams.view")
def version_student(vid):
    c = conn()
    v = get_version(vid)
    w, a = scope("s")
    s = one(c, f"SELECT s.id, s.register_no, s.name FROM students s WHERE s.register_no=? AND {w}", [request.args.get("register_no", "").strip().upper(), *a])
    if not s:
        raise ApiError("No student with that register number within your access.", 404)
    rows = q(c, """SELECT t.exam_date date, t.slot, t.start_time start, j.code, j.name, ec.candidate_type type FROM exam_timetable t JOIN exam_candidates ec ON ec.exam_subject_id=t.exam_subject_id
        JOIN exam_subjects es ON es.id=t.exam_subject_id JOIN subjects j ON j.id=es.subject_id WHERE t.version_id=? AND ec.student_id=? ORDER BY date, start""", (vid, s["id"]))
    return table_response(f"Timetable {s['register_no']} {s['name']}", [["date", "Date"], ["slot", "Session"], ["start", "Start"], ["code", "Code"], ["name", "Subject"], ["type", "Type"]], rows, student=s)

@app.get("/api/versions/<int:vid>/conflicts")
@need("exams.manage", "exams.approve")
def conflicts(vid):
    c = conn()
    v = get_version(vid)
    p = Problem(c, v["session_id"])
    a = assignment_of(vid)
    reg = {r["id"]: r for r in q(c, "SELECT id, register_no, name FROM students")}
    out = []
    cache = {}
    for y in p.validate(a)[:150]:
        move = y["subject_b"] or y["subject_a"]
        if move and move not in cache:
            cache[move] = p.suggestions(move, a)
        label = lambda e: f"{p.subjects[e]['code']} {p.subjects[e]['name']}" if e else "-"
        types = lambda e: [dict(register_no=reg[s]["register_no"], name=reg[s]["name"], type=p.type_of.get((e, s), ""), other=p.type_of.get((y["subject_b"], s), "")) for s in y["students"][:40]]
        out.append(dict(type=y["type"], subject_a=label(y["subject_a"]), subject_b=label(y["subject_b"]), students=types(y["subject_a"]), student_count=len(y["students"]),
                        date=y["date"], slot=y["slot"], explanation=y["explanation"], move=move, move_code=p.subjects[move]["code"] if move else None, suggestions=cache.get(move, [])))
    return jsonify(conflicts=out, version=v, notes=json.loads(v["stats"])["notes"])

@app.put("/api/versions/<int:vid>/entry")
@need("exams.manage")
def move_entry(vid):
    c, d = conn(), body()
    v = get_version(vid)
    if v["status"] not in ("draft", "submitted"):
        raise ApiError("Approved or published versions are locked. Create a revision first.", 409)
    p = Problem(c, v["session_id"])
    e = int(d["exam_subject_id"])
    if e not in p.subjects or d["slot"] not in p.slots:
        raise ApiError("Unknown subject or session.")
    dt.date.fromisoformat(d["date"])
    old = assignment_of(vid).get(e)
    t = p.slots[d["slot"]]
    c.execute("INSERT INTO exam_timetable(version_id,exam_subject_id,exam_date,slot,start_time,end_time) VALUES(?,?,?,?,?,?) ON CONFLICT(version_id,exam_subject_id) DO UPDATE SET exam_date=excluded.exam_date, slot=excluded.slot, start_time=excluded.start_time, end_time=excluded.end_time",
              (vid, e, d["date"], d["slot"], t["start"], t["end"]))
    a = assignment_of(vid)
    stats = p.stats(a)
    c.execute("UPDATE exam_timetable_versions SET stats=?, status='draft' WHERE id=?", (json.dumps(stats), vid))
    history(c, vid, f"Moved {p.subjects[e]['code']} from {' '.join(old) if old else 'unscheduled'} to {d['date']} {d['slot']}")
    refresh_status(c, v["session_id"])
    log("Timetable entry moved", "Examination Scheduler", f"version {vid} {p.subjects[e]['code']}", old, (d["date"], d["slot"]))
    c.commit()
    mine = [y["explanation"] for y in p.validate(a) if e in (y["subject_a"], y["subject_b"])]
    return jsonify(stats=stats, problems=mine)

def audience(c, xid):
    users = [r["id"] for r in q(c, "SELECT u.id FROM users u WHERE u.student_id IN (SELECT ec.student_id FROM exam_candidates ec JOIN exam_subjects es ON es.id=ec.exam_subject_id WHERE es.session_id=?)", (xid,))]
    users += [r["id"] for r in q(c, "SELECT u.id FROM users u JOIN roles r ON r.id=u.role_id WHERE r.key IN('coe','examcell','hod','invigilator') AND u.active=1")]
    return users

def publish(c, v, x):
    old_id = x["published_version_id"]
    c.execute("UPDATE exam_timetable_versions SET status='superseded' WHERE session_id=? AND status='published'", (x["id"],))
    c.execute("UPDATE exam_timetable_versions SET status='published' WHERE id=?", (v["id"],))
    c.execute("UPDATE exam_sessions SET published_version_id=?, status='published' WHERE id=?", (v["id"], x["id"]))
    carried, redo = 0, []
    if old_id and old_id != v["id"]:
        def slots_of(vid):
            out = {}
            for e, p in assignment_of(vid).items():
                out.setdefault(p, set()).add(e)
            return out
        before, after = slots_of(old_id), slots_of(v["id"])
        for key, papers in after.items():
            if before.get(key) == papers:
                for table, cols in (("hall_allocations", "hall_id,student_count,status,approved_by,approved_at"), ("seating_allocations", "hall_id,seat_id,student_id,exam_subject_id")):
                    c.execute(f"INSERT OR IGNORE INTO {table}(version_id,exam_date,slot,{cols}) SELECT ?,exam_date,slot,{cols} FROM {table} WHERE version_id=? AND exam_date=? AND slot=?", (v["id"], old_id, *key))
                c.execute("""INSERT OR IGNORE INTO invigilator_assignments(invigilator_id,hall_allocation_id) SELECT ia.invigilator_id, n.id FROM invigilator_assignments ia JOIN hall_allocations o ON o.id=ia.hall_allocation_id
                    JOIN hall_allocations n ON n.version_id=? AND n.exam_date=o.exam_date AND n.slot=o.slot AND n.hall_id=o.hall_id WHERE o.version_id=? AND o.exam_date=? AND o.slot=?""", (v["id"], old_id, *key))
                carried += 1
            else:
                redo.append(f"{key[0]} {key[1]}")
        c.execute("UPDATE hall_allocations SET status='stale' WHERE version_id=?", (old_id,))
        c.execute("UPDATE hall_tickets SET status='Revoked' WHERE session_id=?", (x["id"],))
        notify(c, audience(c, x["id"]), "Examination timetable changed", f"A revised timetable for {x['name']} has been published. Check dates and seats again.", f"/scheduler/{x['id']}")
    else:
        redo = sorted({f"{d} {s}" for d, s in assignment_of(v["id"]).values()})
        notify(c, audience(c, x["id"]), "Examination timetable published", f"The timetable for {x['name']} is now available.", "/my/timetable")
    return dict(sessions_carried=carried, sessions_needing_halls=redo)

@app.post("/api/versions/<int:vid>/action")
@need("exams.manage", "exams.approve")
def version_action(vid):
    c = conn()
    action = body().get("action")
    c.execute("BEGIN IMMEDIATE")
    v = get_version(vid)
    x = get_session(v["session_id"])
    if x["status"] == "completed":
        raise ApiError("This session is completed.", 409)
    extra = {}
    if action in ("submit", "approve", "publish"):
        p = Problem(c, x["id"])
        problems = p.validate(assignment_of(vid))
        if problems:
            raise ApiError(f"Cannot {action}: {len(problems)} hard-constraint violation(s) remain. {problems[0]['explanation']}", 409)
    if action == "submit" and v["status"] == "draft" and can("exams.manage"):
        c.execute("UPDATE exam_timetable_versions SET status='submitted' WHERE id=?", (vid,))
        notify(c, [r["id"] for r in q(c, "SELECT u.id FROM users u JOIN roles r ON r.id=u.role_id WHERE r.key='coe'")], "Timetable awaiting approval", f"{x['name']} version {v['version_no']} was submitted.", f"/scheduler/{x['id']}")
    elif action in ("approve", "reject", "publish") and not can("exams.approve"):
        raise ApiError("Only the Controller of Examinations can approve or publish.", 403)
    elif action == "approve" and v["status"] == "submitted":
        c.execute("UPDATE exam_timetable_versions SET status='draft' WHERE session_id=? AND status='approved'", (x["id"],))
        c.execute("UPDATE exam_timetable_versions SET status='approved' WHERE id=?", (vid,))
    elif action == "reject" and v["status"] in ("submitted", "approved"):
        c.execute("UPDATE exam_timetable_versions SET status='draft' WHERE id=?", (vid,))
    elif action == "publish" and v["status"] == "approved":
        extra = publish(c, v, x)
    elif action == "revise" and can("exams.manage") and v["status"] in ("approved", "published"):
        p = Problem(c, x["id"])
        a = assignment_of(vid)
        extra = dict(id=new_version(c, x["id"], v["strategy"], a, p.stats(a), p, f"Revision of version {v['version_no']}"))
    else:
        raise ApiError("That step is not available for this version. The order is: submit, approve, publish.", 409)
    history(c, vid, action.title())
    refresh_status(c, x["id"])
    log(f"Timetable {action}", "Examination Scheduler", f"session {x['id']} version {v['version_no']}", v["status"], action)
    c.commit()
    return jsonify(ok=True, **extra)
