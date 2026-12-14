"""End-to-end API tests:  python tests/test_api.py  (uses its own temporary database)."""
import io, os, sys, tempfile, datetime as dt
ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
os.environ["UEMS_DB"] = os.path.join(tempfile.mkdtemp(), "test.db")
os.environ["SECRET_KEY"] = "test"
sys.path.insert(0, ROOT)
import run, db
from scheduler import Problem

app = run.app
passed, failed = 0, []

def check(name, cond, info=""):
    global passed
    if cond:
        passed += 1
    else:
        failed.append(f"{name} {str(info)[:300]}")

class Client:
    def __init__(self, user):
        self.c = app.test_client()
        r = self.c.post("/api/demo-login", json={"username": user}, headers={"X-UEMS": "1"})
        assert r.status_code == 200, r.get_json()
    def get(self, url, code=200):
        r = self.c.get(url)
        check(f"GET {url} -> {code}", r.status_code == code, (r.status_code, r.data[:300]))
        return r.get_json() if r.is_json else r.data
    def send(self, method, url, data=None, code=200, files=None):
        kw = dict(headers={"X-UEMS": "1"})
        if files is not None:
            kw.update(data=files, content_type="multipart/form-data")
        else:
            kw["json"] = data or {}
        r = getattr(self.c, method)(url, **kw)
        check(f"{method.upper()} {url} -> {code}", r.status_code == code, (r.status_code, r.data[:400]))
        return r.get_json() if r.is_json else r.data

A, coe, staff, hod, fac, fin, inv, stu = [Client(u) for u in ["admin", "coe", "examcell", "hod.aiml", "faculty", "finance", "invigilator", "student"]]
c = db.connect()
for cl in (A, coe, staff, hod, fac, fin, inv, stu):
    cl.get("/api/me"); cl.get("/api/meta"); cl.get("/api/dashboard"); cl.get("/api/notifications"); cl.get("/api/search?q=Arun")

# structure
meta = A.get("/api/meta")
check("8 schools", len(meta["schools"]) == 8, len(meta["schools"]))
check("schools overview", len(A.get("/api/schools-overview")) == 8)
check("hod sees one school", len(hod.get("/api/schools-overview")) == 1)

aiml = next(d for d in meta["departments"] if d["code"] == "AIML")
cse = next(d for d in meta["departments"] if d["code"] == "CSE")
sec = next(s for s in meta["sections"] if s["year_no"] == 3 and s["name"] == "A" and s["programme_id"] == next(p["id"] for p in meta["programmes"] if p["department_id"] == aiml["id"]))
for m in ["list", "attendance", "arrears", "internal", "fee", "defaults", "eligibility", "registration", "results"]:
    r = A.get(f"/api/report/students?department_id={aiml['id']}&year_no=3&section_id={sec['id']}&metric={m}")
    check(f"report {m} rows", r["rows"], m)
    for fmt in ("xlsx", "pdf"):
        check(f"{m} {fmt}", len(A.get(f"/api/report/students?section_id={sec['id']}&metric={m}&format={fmt}")) > 1000)

# permissions
other = db.one(c, "SELECT id FROM students WHERE department_id=?", (cse["id"],))["id"]
hero = db.one(c, "SELECT student_id i FROM users WHERE username='student'")["i"]
hod.get(f"/api/students/{other}", 404)
stu.get(f"/api/students/{other}", 404)
stu.get("/api/report/students", 403)
check("hod CSE filter empty", hod.get(f"/api/report/students?department_id={cse['id']}")["rows"] == [])
fac.get("/api/report/students?metric=fee", 403)
p = fac.get(f"/api/students/{hero}")
check("faculty no fees", "obligations" not in p and "outstanding" not in p["summary"], p.get("summary"))
check("faculty no contact", "phone" not in p["student"])
check("faculty only own subjects", len(p["attendance"]) == 2, p["attendance"])
check("faculty no fee amounts in reasons", "Rs " not in str(fac.get("/api/report/students?metric=eligibility")))
fin.get("/api/audit", 403); hod.get("/api/users", 403); stu.get("/api/halls", 403); inv.get("/api/report/students", 403)
hod.send("post", "/api/exams", {}, 403)
anon = app.test_client()
check("anon blocked", anon.get("/api/meta").status_code == 401)
check("csrf blocked", A.c.post("/api/logout", json={}).status_code == 403)
prof = stu.get(f"/api/students/{hero}")
check("student profile", prof["exams"] and prof["obligations"] and prof["arrears"], prof.keys())
stu.get(f"/api/students/{hero}/gradesheet")

# fee consistency
fin_p = fin.get(f"/api/students/{other}")
ob = fin_p["obligations"]
total_out = sum(o["outstanding"] for o in ob)
check("fee balance", total_out == fin_p["summary"]["outstanding"])
target = db.one(c, "SELECT o.id, o.student_id, o.amount - COALESCE((SELECT SUM(amount) FROM fee_transactions t WHERE t.obligation_id=o.id AND status='Verified'),0) bal FROM student_fee_obligations o WHERE bal>100 LIMIT 1")
fin.send("post", "/api/transactions", {"obligation_id": target["id"], "amount": target["bal"] + 1}, 400)
fin.send("post", "/api/transactions", {"obligation_id": target["id"], "amount": 100})

# faculty entry
a = fac.get("/api/faculty/assignments")[0]
ro = fac.get(f"/api/faculty/roster/{a['id']}")
sid = ro["students"][0]["id"]; comp = ro["components"][0]
fac.send("post", "/api/faculty/marks", {"assignment_id": a["id"], "assessment_id": comp["id"], "marks": {sid: 15}})
fac.send("post", "/api/faculty/marks", {"assignment_id": a["id"], "assessment_id": comp["id"], "marks": {sid: 99}}, 400)
fac.send("post", "/api/faculty/marks", {"assignment_id": a["id"], "assessment_id": comp["id"], "marks": {other: 10}}, 403)
fac.send("post", "/api/faculty/attendance", {"assignment_id": a["id"], "period": "2026-11", "conducted": 10, "attended": {sid: 9}})

# imports
csvdata = b"register_no,name,department_code,programme_code,year,semester,section\nDEMOX1,New Person,AIML,BTECH-AIML,1,1,A\nDEMOX1,Dup,AIML,BTECH-AIML,1,1,A\nDEMOX2,,AIML,BTECH-AIML,1,1,A\nDEMOX3,Bad,ZZZ,BTECH-AIML,1,1,A\n"
pv = staff.send("post", "/api/import/students/preview", files={"file": (io.BytesIO(csvdata), "s.csv")})
check("preview counts", pv["valid"] == 1 and pv["invalid"] == 3, pv)
done = staff.send("post", "/api/import/commit", {"token": pv["token"]})
check("import counts", done["imported"] == 1 and done["failed"] == 3, done)
for t in A.get("/api/import/types"):
    A.get(f"/api/import/template/{t['key']}")

# scheduler: new session -> generate -> approve -> publish
start = dt.date.today() + dt.timedelta(days=90)
form = dict(name="Test session", exam_type="Arrear Examination", start_date=str(start), end_date=str(start + dt.timedelta(days=20)), weekdays=[0, 1, 2, 3, 4, 5],
            slots=meta["slots"], duration_min=180, max_per_day=1, min_gap_days=0, holidays=[str(start + dt.timedelta(days=2))], restricted=[],
            department_ids=[aiml["id"]], load_semesters=[3, 5, 7], load_regular=True, load_arrear=True)
x = staff.send("post", "/api/exams", form)["id"]
det = staff.get(f"/api/exams/{x}")
check("graph built", det["graph"]["conflict_edges"] > 0, det["graph"])
base = staff.send("post", f"/api/exams/{x}/generate", {"strategy": "baseline"})
check("baseline clashes", base["stats"]["violations"] > 0, base)
con = staff.get(f"/api/versions/{base['id']}/conflicts")["conflicts"]
check("conflict detail", any(k["type"] == "Student clash" and k["students"] and k["suggestions"] for k in con), con[:2])
staff.send("post", f"/api/versions/{base['id']}/action", {"action": "submit"}, 409)
for strat in ("compact", "gaps", "balanced"):
    g = staff.send("post", f"/api/exams/{x}/generate", {"strategy": strat})
    check(f"{strat} conflict free", g["complete"] and g["stats"]["violations"] == 0, g)
    # independent check straight from the database
    n = db.one(c, """SELECT COUNT(*) n FROM (SELECT ec.student_id, t.exam_date, COUNT(*) k FROM exam_timetable t JOIN exam_candidates ec ON ec.exam_subject_id=t.exam_subject_id
        WHERE t.version_id=? GROUP BY 1,2 HAVING k>1)""", (g["id"],))["n"]
    check(f"{strat} independent", n == 0, n)
vid = g["id"]
view = staff.get(f"/api/versions/{vid}")
check("holiday avoided", all(r["date"] != form["holidays"][0] for r in view["rows"]))
# manual move that clashes is reported, then undone
es = db.one(c, """SELECT a.exam_subject_id a, b.exam_subject_id b FROM exam_candidates a JOIN exam_candidates b ON a.student_id=b.student_id AND a.exam_subject_id<b.exam_subject_id
    JOIN exam_subjects e ON e.id=a.exam_subject_id JOIN exam_subjects f ON f.id=b.exam_subject_id AND f.session_id=e.session_id WHERE e.session_id=? LIMIT 1""", (x,))
pos = {r["exam_subject_id"]: r for r in view["rows"]}
mv = staff.send("put", f"/api/versions/{vid}/entry", {"exam_subject_id": es["a"], "date": pos[es["b"]]["date"], "slot": pos[es["b"]]["slot"]})
check("move flagged", mv["problems"], mv)
staff.send("put", f"/api/versions/{vid}/entry", {"exam_subject_id": es["a"], "date": pos[es["a"]]["date"], "slot": pos[es["a"]]["slot"]})
staff.send("post", f"/api/versions/{vid}/action", {"action": "submit"})
staff.send("post", f"/api/versions/{vid}/action", {"action": "approve"}, 403)
coe.send("post", f"/api/versions/{vid}/action", {"action": "approve"})

# halls
h = staff.send("post", "/api/halls", dict(code="T-1", name="Test Hall", building="B", floor="1", rows=4, benches_per_row=5, seats_per_bench=2))
check("capacity formula", h["capacity"] == 40)
staff.send("put", f"/api/halls/{h['id']}/layout", dict(rows=[4, 5, 5], aisles=[2], seats_per_bench=2, states={"1-1-1": "blocked", "1-1-2": "reserved"}))
hd = staff.get(f"/api/halls/{h['id']}")
check("layout saved", len(hd["seats"]) == 28 and sum(s["state"] == "blocked" for s in hd["seats"]) == 1, len(hd["seats"]))
al = staff.get(f"/api/allocations?version_id={vid}")
slot = max(al["slots"], key=lambda s: s["candidates"])
small = db.one(c, "SELECT id FROM halls WHERE code='SR-12'")["id"]
err = staff.send("post", "/api/allocations", dict(version_id=vid, date=slot["date"], slot=slot["slot"], hall_ids=[small]), 409)
check("capacity error", "Insufficient capacity" in err["error"], err)
off = db.one(c, "SELECT id FROM halls WHERE available=0")["id"]
staff.send("post", "/api/allocations", dict(version_id=vid, date=slot["date"], slot=slot["slot"], hall_ids=[off]), 409)
res = staff.send("post", "/api/allocations", dict(version_id=vid, mode="mixed"))
check("seated", res["seated"] > 0, res)
dup = db.one(c, "SELECT COUNT(*) n FROM (SELECT 1 FROM seating_allocations GROUP BY version_id, exam_date, slot, seat_id HAVING COUNT(*)>1)")["n"]
bad = db.one(c, "SELECT COUNT(*) n FROM seating_allocations a JOIN hall_seats s ON s.id=a.seat_id JOIN halls h ON h.id=a.hall_id WHERE s.state IN('blocked','reserved') OR h.available=0 OR s.hall_id<>a.hall_id")["n"]
check("seat integrity", dup == 0 and bad == 0, (dup, bad))
for view_ in ("student", "register", "hall", "subject", "utilisation"):
    check(f"seating {view_}", staff.get(f"/api/seating/report?version_id={vid}&view={view_}")["rows"])
ap = dict(version_id=vid, date=slot["date"], slot=slot["slot"])
staff.send("post", "/api/allocations/approve", ap, 403)
coe.send("post", "/api/allocations/approve", ap)
check("hall approval", any(x["approval"] == "Approved" for x in coe.get(f"/api/allocations?version_id={vid}")["slots"]))
check("display pdf", staff.get(f"/api/seating/display.pdf?version_id={vid}&date={slot['date']}&slot={slot['slot']}")[:4] == b"%PDF")

staff.send("post", f"/api/versions/{vid}/action", {"action": "publish"}, 403)
pub = coe.send("post", f"/api/versions/{vid}/action", {"action": "publish"})
rev = coe.send("post", f"/api/versions/{vid}/action", {"action": "revise"})
check("revision created", rev.get("id"), rev)
coe.send("post", f"/api/versions/{rev['id']}/action", {"action": "submit"})
coe.send("post", f"/api/versions/{rev['id']}/action", {"action": "approve"})
pub2 = coe.send("post", f"/api/versions/{rev['id']}/action", {"action": "publish"})
check("allocations carried", pub2["sessions_carried"] > 0 and not pub2["sessions_needing_halls"], pub2)

# tickets, lookup, duties, attendance on the seeded published session
main = db.one(c, "SELECT * FROM exam_sessions WHERE status='published' ORDER BY id LIMIT 1")
mine = stu.get("/api/tickets")
check("student ticket", mine, mine)
check("ticket pdf", stu.get(f"/api/tickets/{mine[0]['id']}/pdf")[:4] == b"%PDF")
otherticket = db.one(c, "SELECT id FROM hall_tickets WHERE student_id<>? AND status='Issued'", (hero,))["id"]
stu.get(f"/api/tickets/{otherticket}/pdf", 404)
reg = db.one(c, "SELECT register_no r FROM students WHERE id=?", (hero,))["r"]
look = stu.get(f"/api/seating/lookup?register_no={reg}")
check("seat lookup", look and look[0]["hall"] and look[0]["label"], look)
check("verify", coe.get(f"/api/tickets/verify?code={mine[0]['code']}")["register_no"] == reg)
out = staff.send("post", "/api/ops/tickets", {"session_id": main["id"]})
check("issue tickets", out["issued"] > 0, out)
duty = inv.get("/api/duties")["rows"]
check("invigilator duty", duty)
sheet = inv.get(f"/api/attendance/{duty[0]['allocation_id']}")
r0 = sheet["rows"][0]
inv.send("post", f"/api/attendance/{duty[0]['allocation_id']}", {"marks": [dict(student_id=r0["student_id"], exam_subject_id=r0["exam_subject_id"], status="Malpractice", remarks="Test")]})
check("malpractice", inv.get("/api/malpractice")["rows"])
notmine = db.one(c, "SELECT id FROM hall_allocations WHERE id NOT IN (SELECT hall_allocation_id FROM invigilator_assignments WHERE invigilator_id=1)")["id"]
inv.get(f"/api/attendance/{notmine}", 403)
staff.send("post", "/api/duties", {"invigilator_id": duty[0]["invigilator_id"], "allocation_id": db.one(c, "SELECT h.id FROM hall_allocations h, hall_allocations m WHERE m.id=? AND h.id<>m.id AND h.version_id=m.version_id AND h.exam_date=m.exam_date AND h.slot=m.slot", (duty[0]["allocation_id"],))["id"]}, 409)

for url in ["/api/halls", "/api/invigilators", "/api/exams", f"/api/exams/{main['id']}", f"/api/ops/registrations?session_id={main['id']}", f"/api/ops/eligibility?session_id={main['id']}",
            "/api/results/summary", "/api/revaluations", "/api/analytics?school_id=1", "/api/analytics?department_id=1", "/api/analytics", "/api/analytics?format=xlsx", "/api/analytics?format=pdf", "/api/audit", "/api/users", "/api/roles", "/api/settings"]:
    A.get(url)
for e in ["schools", "departments", "programmes", "regulations", "batches", "academic_years", "sections", "subjects", "assessments", "fee_structures"]:
    A.get(f"/api/config/{e}")

hod.get("/api/analytics"); coe.get("/api/analytics?semester=5")

# results -> publish clears the arrear
cand = db.one(c, "SELECT j.code FROM exam_candidates ec JOIN exam_subjects es ON es.id=ec.exam_subject_id JOIN subjects j ON j.id=es.subject_id WHERE es.session_id=? AND ec.student_id=? AND ec.candidate_type='Arrear'", (main["id"], hero))
pv = staff.send("post", "/api/import/results/preview", files={"file": (io.BytesIO(f"register_no,subject_code,marks\n{reg},{cand['code']},72\n{reg},NOPE,50\n".encode()), "r.csv"), "session_id": str(main["id"])})
check("result validation", pv["valid"] == 1 and pv["invalid"] == 1, pv)
staff.send("post", "/api/import/commit", {"token": pv["token"]})
before = stu.get(f"/api/students/{hero}")["summary"]["arrears"]
staff.send("post", "/api/results/publish", {"session_id": main["id"]})
after = stu.get(f"/api/students/{hero}")
check("arrear cleared", after["summary"]["arrears"] == before - 1, (before, after["summary"]["arrears"]))
rid = next(r["id"] for r in after["results"] if r["code"] == cand["code"] and not r["superseded"])
stu.send("post", "/api/revaluations", {"result_id": rid, "reason": "check"})
q = db.one(c, "SELECT id FROM revaluation_requests WHERE result_id=?", (rid,))["id"]
staff.send("put", f"/api/revaluations/{q}", {"status": "Revised", "new_marks": 80})

# admin
A.send("post", "/api/config/schools", {"code": "NEW", "name": "New School"})
A.send("post", "/api/users", dict(username="temp.user", full_name="Temp", role="finance", password="Password@1"))
hod.send("post", "/api/approvals", {"subject": "Condonation", "note": "Recommended"})
st = A.get("/api/settings")
st["rules"]["fee"].update(mode="block", authority="")
A.send("put", "/api/settings", {"rules": st["rules"]}, 400)
role = next(r for r in A.get("/api/roles")["roles"] if r["key"] == "hod")
A.send("put", f"/api/roles/{role['id']}", {"perms": [p for p in role["perms"] if p != "fees.view"]})
check("perm change applied", "outstanding" not in hod.get(f"/api/students/{hero}")["summary"])
staff.send("post", "/api/notifications/remind")
check("fk integrity", not c.execute("PRAGMA foreign_key_check").fetchall())
A.send("post", "/api/admin/reset")

print(f"{passed} checks passed, {len(failed)} failed")
for f in failed:
    print(" FAIL", f)
sys.exit(1 if failed else 0)
