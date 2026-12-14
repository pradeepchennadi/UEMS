"""Generates internally consistent DEMO DATA. Nothing here is a real university record."""
import json, random, datetime as dt, os, sys
from werkzeug.security import generate_password_hash
import db
from db import insert, q, one, now, set_setting
from metrics import DEFAULT_RULES, grade_for
from scheduler import Problem
import halls as H

rnd = random.Random(2026)
TODAY = dt.date.today()
AY_START = TODAY.year if TODAY.month >= 6 else TODAY.year - 1
AY = f"{AY_START}-{(AY_START + 1) % 100:02d}"
DEMO_PASSWORD = "Demo@123"

ROLE_PERMS = {
    "superadmin": ("Super Administrator", "*"),
    "coe": ("Controller of Examinations", "students.view students.contact fees.view marks.view attendance.view exams.view exams.manage exams.approve halls.view halls.manage ops.manage results.manage invigilation.view reports.view audit.view imports.manage config.view"),
    "examcell": ("Examination Cell Staff", "students.view students.contact students.edit marks.view attendance.view fees.view exams.view exams.manage halls.view halls.manage ops.manage results.manage invigilation.view reports.view imports.manage"),
    "hod": ("HOD", "students.view students.contact marks.view attendance.view fees.view exams.view reports.view approvals.submit"),
    "faculty": ("Faculty", "students.view marks.view marks.edit attendance.view attendance.edit exams.view"),
    "finance": ("Finance Staff", "students.view fees.view fees.manage reports.view imports.manage"),
    "invigilator": ("Invigilator", "invigilation.view attendance.exam"),
    "student": ("Student", "self.view"),
}
ALL_PERMS = sorted({p for _, ps in ROLE_PERMS.values() if ps != "*" for p in ps.split()} | {"users.manage", "config.manage", "settings.manage"})

SCHOOLS = [
    ("SET", "School of Engineering and Technology", "B.Tech", 4, [("AIML", "Artificial Intelligence and Machine Learning"), ("CSE", "Computer Science and Engineering"), ("IT", "Information Technology"), ("ECE", "Electronics and Communication Engineering"), ("MECH", "Mechanical Engineering"), ("CIVIL", "Civil Engineering")]),
    ("SOM", "School of Management", "BBA", 4, [("MGT", "General Management"), ("FIN", "Finance"), ("MKT", "Marketing")]),
    ("SAHS", "School of Allied Health Sciences", "B.Sc", 4, [("MLT", "Medical Laboratory Technology"), ("RIT", "Radiology and Imaging Technology"), ("CCT", "Cardiac Care Technology")]),
    ("SPT", "School of Physiotherapy", "BPT", 4, [("MSK", "Musculoskeletal Physiotherapy"), ("NEU", "Neurological Physiotherapy"), ("CPT", "Cardiopulmonary Physiotherapy")]),
    ("SOL", "School of Law", "LL.B", 4, [("CONL", "Constitutional Law"), ("CORL", "Corporate Law"), ("CRIL", "Criminal Law")]),
    ("SMED", "School of Medicine", "MBBS", 4, [("ANAT", "Anatomy"), ("PHYS", "Physiology"), ("BIOC", "Biochemistry")]),
    ("SAGS", "School of Agriculture Sciences", "B.Sc", 4, [("AGRO", "Agronomy"), ("HORT", "Horticulture"), ("SOIL", "Soil Science")]),
    ("SON", "School of Nursing", "B.Sc", 4, [("MSN", "Medical-Surgical Nursing"), ("CHN", "Community Health Nursing"), ("PED", "Child Health Nursing")]),
]
AIML = [
    ["Engineering Mathematics I", "Programming in C", "Engineering Physics", "Technical English", "Digital Fundamentals"],
    ["Engineering Mathematics II", "Data Structures", "Engineering Chemistry", "Object Oriented Programming", "Computer Organisation"],
    ["Discrete Mathematics", "Database Management Systems", "Design and Analysis of Algorithms", "Foundations of AI", "Java Programming"],
    ["Probability and Statistics", "Operating Systems", "Machine Learning", "Computer Networks", "Software Engineering"],
    ["Optimisation Mathematics", "Python for Machine Learning", "Deep Learning", "Natural Language Processing", "Data Warehousing and Mining"],
    ["Computer Vision", "Reinforcement Learning", "Big Data Analytics", "Cloud Computing", "Web Technology"],
    ["Generative AI", "MLOps", "AI Ethics and Governance", "Information Security", "Robotics"],
    ["Speech Processing", "Edge AI", "Professional Practice", "Entrepreneurship", "Project Management"],
]
FIRST = "Aarav Aditi Akash Ananya Arjun Bhavana Charan Deepika Dinesh Divya Gokul Harini Harish Ishaan Janani Karthik Kavya Keerthana Lokesh Madhan Meena Mohan Nandhini Naveen Nisha Pavithra Prakash Priya Rahul Ramya Ranjith Rithika Sanjay Santhosh Saranya Shalini Sneha Sriram Surya Swathi Tharun Varsha Vignesh Vijay Yamini Yogesh Fathima Imran Joseph Mary".split()
LAST = "Kumar Raj Selvam Murugan Reddy Nair Iyer Pillai Rao Sharma Krishnan Natarajan Subramanian Venkatesh Balaji Anand Devi Priyan Mani Ahmed Thomas Naidu Chandran Sekar".split()

def person():
    return f"{rnd.choice(FIRST)} {rnd.choice(LAST)}"

def run():
    rnd.seed(2026)
    if os.path.exists(db.DB_PATH):
        os.remove(db.DB_PATH)
    c = db.connect()
    c.executescript(db.SCHEMA)
    role = {}
    for key, (name, perms) in ROLE_PERMS.items():
        role[key] = insert(c, "roles", key=key, name=name)
        for p in (ALL_PERMS if perms == "*" else perms.split()):
            insert(c, "permissions", role_id=role[key], perm=p)
    set_setting(c, "university", dict(name="University Examination Management System", short="UEMS", city="", logo="/static/logo.png"))
    set_setting(c, "academic_year", AY)
    set_setting(c, "rules", DEFAULT_RULES)
    set_setting(c, "students_per_invigilator", 30)
    set_setting(c, "exam_types", ["End Semester Examination", "Regular Examination", "Arrear Examination", "Supplementary Examination", "Internal Examination", "Special Examination"])
    set_setting(c, "slot_templates", [dict(name="Morning", start="09:30", end="12:30"), dict(name="Afternoon", start="13:30", end="16:30")])
    set_setting(c, "ticket_instructions", ["Carry this hall ticket and your university ID card to every examination.", "Report to the hall 30 minutes before the start time.", "Mobile phones, smart watches and written material are not permitted.", "Occupy only the seat allotted to you.", "Verify the subject code on your question paper before answering."])
    reg = insert(c, "academic_regulations", code="R2023", name="Regulation 2023 (demo)", effective_from=2023)
    insert(c, "academic_regulations", code="R2021", name="Regulation 2021 (demo)", effective_from=2021)
    batch = {y: insert(c, "academic_batches", name=f"{AY_START - y + 1}-{AY_START - y + 5}", start_year=AY_START - y + 1, regulation_id=reg) for y in range(1, 5)}
    for i, l in enumerate(["I Year", "II Year", "III Year", "IV Year"], 1):
        insert(c, "academic_years", year_no=i, label=l)

    depts, att_rows, mark_rows, ss_rows, res_rows, txn_n, stu_n = {}, [], [], [], [], 0, 0
    past_dates = {s: (dt.date(AY_START - (8 - s) // 2, 11 if s % 2 else 5, 15)).isoformat() for s in range(1, 9)}
    for sc, sname, deg, dur, dlist in SCHOOLS:
        school = insert(c, "schools", code=sc, name=sname)
        for dc, dname in dlist:
            dep = insert(c, "departments", school_id=school, code=dc, name=dname)
            prog = insert(c, "programmes", department_id=dep, code=f"{deg.replace('.', '').upper()}-{dc}", name=f"{deg} {dname}", duration_years=dur)
            if dc == "MGT":
                insert(c, "programmes", department_id=dep, code="MBA-MGT", name="MBA General Management", duration_years=2)
            subj = {}
            for sem in range(1, 9):
                if dc == "AIML":
                    names = AIML[sem - 1]
                else:
                    roman = ["I", "II", "III", "IV", "V", "VI", "VII", "VIII"][sem - 1]
                    names = [f"{t} {roman}" for t in [f"Foundations of {dname}", f"Applied {dname}", f"{dname} Practice", f"{dname} Methods", "Professional Studies"]]
                subj[sem] = []
                for i, nm in enumerate(names, 1):
                    sid = insert(c, "subjects", code=f"{dc}{sem}0{i}", name=nm, department_id=dep, programme_id=prog, semester=sem, regulation_id=reg, credits=4 if i <= 2 else 3, exam_duration=180)
                    ias = [(insert(c, "internal_assessments", subject_id=sid, name=n, max_marks=m), m) for n, m in (("CIA 1", 20), ("CIA 2", 20), ("Assignment", 10))]
                    subj[sem].append((sid, ias))
            depts[dc] = dict(id=dep, prog=prog, subj=subj, sections={}, students=[])
            size = 24 if dc == "AIML" else 18 if sc == "SET" else 15
            for year in range(1, 5):
                sem = 2 * year - 1
                fees = [("Tuition Fee", 85000 if sc != "SMED" else 450000, f"{AY_START}-08-31"), ("Examination Fee", 2500, f"{AY_START}-10-31"), ("Library and Lab Fee", 7500, f"{AY_START + 1}-01-31")]
                for head, amt, due in fees:
                    insert(c, "fee_structures", programme_id=prog, year_no=year, head=head, amount=amt, due_date=due)
                for sec_name in ("A", "B"):
                    sec = insert(c, "sections", programme_id=prog, year_no=year, name=sec_name)
                    depts[dc]["sections"][(year, sec_name)] = sec
                    for n in range(size):
                        serial = n + 1 + (0 if sec_name == "A" else size)
                        regno = f"DEMO{(AY_START - year + 1) % 100}{dc}{serial:03d}"
                        name = person()
                        st = insert(c, "students", register_no=regno, name=name, gender=rnd.choice(["Female", "Male"]), dob=f"{AY_START - 18 - year}-{rnd.randint(1, 12):02d}-{rnd.randint(1, 28):02d}",
                                    email=f"{regno.lower()}@example.edu", phone=f"90000{rnd.randint(0, 99999):05d}", address="Demo address", guardian_name=person(),
                                    department_id=dep, programme_id=prog, batch_id=batch[year], year_no=year, semester=sem, section_id=sec, needs_accessible=int(rnd.random() < 0.01))
                        stu_n += 1
                        depts[dc]["students"].append(dict(id=st, year=year, sec=sec_name, sem=sem, regno=regno, name=name))
                        profile = rnd.random()
                        base = rnd.uniform(0.45, 0.64) if profile < 0.04 else rnd.uniform(0.66, 0.745) if profile < 0.12 else rnd.uniform(0.77, 0.98)
                        ability = rnd.gauss(70, 10)
                        for sid, ias in subj[sem]:
                            ss_rows.append((st, sid, sem, AY))
                            for month, cond in ((f"{AY_START}-07", 12), (f"{AY_START}-08", 14), (f"{AY_START}-09", 13), (f"{AY_START}-10", 11)):
                                att_rows.append((st, sid, month, cond, max(0, min(cond, round(cond * base + rnd.uniform(-1, 1))))))
                            for k, (ia, mx) in enumerate(ias):
                                score = max(0, min(mx, round(mx * (ability + rnd.gauss(0, 9)) / 100)))
                                mark_rows.append((ia, st, None if k == 2 and rnd.random() < 0.03 else score, "seed", now()))
                        # history and arrears
                        arrear_n = 0 if year == 1 else rnd.choices([0, 1, 2, 3], [78, 13, 6, 3])[0]
                        earlier = [(s, x[0]) for s in range(1, sem) for x in subj[s]]
                        failed = set(x[1] for x in rnd.sample(earlier, min(arrear_n, len(earlier))))
                        for s, sid in earlier:
                            ss_rows.append((st, sid, s, f"{AY_START - (sem - s + 1) // 2}"))
                            if sid in failed:
                                attempts = rnd.choice([1, 1, 2])
                                for a in range(1, attempts + 1):
                                    m = rnd.randint(22, 49)
                                    res_rows.append((st, sid, past_dates[s], a, m, "U", 0))
                                insert(c, "arrear_records", student_id=st, subject_id=sid, semester=s, regulation="R2023", attempts=attempts, last_exam_date=past_dates[s], last_result="U", status="Active")
                            else:
                                m = round(max(50, min(99, rnd.gauss(ability, 7))))
                                if rnd.random() < 0.02:
                                    res_rows.append((st, sid, past_dates[s], 1, rnd.randint(25, 49), "U", 0))
                                    insert(c, "arrear_records", student_id=st, subject_id=sid, semester=s, regulation="R2023", attempts=2, last_exam_date=past_dates[s], last_result=grade_for(m), status="Cleared")
                                    res_rows.append((st, sid, past_dates[s], 2, m, grade_for(m), 1))
                                else:
                                    res_rows.append((st, sid, past_dates[s], 1, m, grade_for(m), 1))
                        pay = rnd.choices(["full", "partial", "none"], [76, 16, 8])[0]
                        for head, amt, due in fees:
                            ob = insert(c, "student_fee_obligations", student_id=st, head=head, academic_year=AY, amount=amt, due_date=due)
                            paid = amt if pay == "full" else (round(amt * rnd.uniform(0.3, 0.8), -2) if pay == "partial" and head == "Tuition Fee" else amt if pay == "partial" and head == "Examination Fee" else 0)
                            if paid:
                                txn_n += 1
                                insert(c, "fee_transactions", student_id=st, obligation_id=ob, reference=f"DEMO-TXN-{txn_n:06d}", amount=paid, paid_on=f"{AY_START}-{rnd.randint(7, 9):02d}-{rnd.randint(1, 28):02d}", mode=rnd.choice(["Online", "DD", "UPI"]))
    c.executemany("INSERT INTO attendance(student_id,subject_id,period,conducted,attended) VALUES(?,?,?,?,?)", att_rows)
    c.executemany("INSERT INTO internal_marks(assessment_id,student_id,marks,updated_by,updated_at) VALUES(?,?,?,?,?)", mark_rows)
    c.executemany("INSERT INTO student_subjects(student_id,subject_id,semester,academic_year) VALUES(?,?,?,?)", ss_rows)
    c.executemany("INSERT INTO results(student_id,subject_id,exam_date,attempt,marks,grade,passed) VALUES(?,?,?,?,?,?,?)", res_rows)

    # ---- demonstration student: shared regular + arrear papers ----
    ai = depts["AIML"]
    hero = next(s for s in ai["students"] if s["year"] == 3 and s["sec"] == "A")
    twins = [s for s in ai["students"] if s["year"] == 3 and s["id"] != hero["id"]][:5]
    c.execute("UPDATE students SET name='Arun Prasath (Demo Student A)' WHERE id=?", (hero["id"],))
    dbms, osy = ai["subj"][3][1][0], ai["subj"][4][1][0]
    for s, subs in [(hero, [(3, dbms), (4, osy)])] + [(t, [(3, dbms)] if i % 2 else [(4, osy)]) for i, t in enumerate(twins)]:
        for sem, sid in subs:
            c.execute("DELETE FROM results WHERE student_id=? AND subject_id=?", (s["id"], sid))
            c.execute("DELETE FROM arrear_records WHERE student_id=? AND subject_id=?", (s["id"], sid))
            insert(c, "results", student_id=s["id"], subject_id=sid, exam_date=past_dates[sem], attempt=1, marks=38, grade="U", passed=0)
            insert(c, "arrear_records", student_id=s["id"], subject_id=sid, semester=sem, regulation="R2023", attempts=1, last_exam_date=past_dates[sem], last_result="U")
    # Student A carries exactly the two arrears of the worked example (DBMS and Operating Systems)
    for a in q(c, "SELECT * FROM arrear_records WHERE student_id=? AND subject_id NOT IN (?,?)", (hero["id"], dbms, osy)):
        c.execute("DELETE FROM results WHERE student_id=? AND subject_id=?", (hero["id"], a["subject_id"]))
        c.execute("DELETE FROM arrear_records WHERE id=?", (a["id"],))
        insert(c, "results", student_id=hero["id"], subject_id=a["subject_id"], exam_date=past_dates[a["semester"]], attempt=1, marks=68, grade=grade_for(68), passed=1)
    # hero: good attendance, fees paid, so a hall ticket is available
    c.execute("UPDATE attendance SET attended=conducted-1 WHERE student_id=?", (hero["id"],))
    c.execute("UPDATE internal_marks SET marks=(SELECT ROUND(max_marks*0.78) FROM internal_assessments a WHERE a.id=assessment_id) WHERE student_id=?", (hero["id"],))
    for o in q(c, "SELECT o.*, COALESCE((SELECT SUM(amount) FROM fee_transactions t WHERE t.obligation_id=o.id),0) paid FROM student_fee_obligations o WHERE student_id=?", (hero["id"],)):
        if o["amount"] > o["paid"] and o["head"] != "Library and Lab Fee":
            txn_n += 1
            insert(c, "fee_transactions", student_id=hero["id"], obligation_id=o["id"], reference=f"DEMO-TXN-{txn_n:06d}", amount=o["amount"] - o["paid"], paid_on=f"{AY_START}-08-12", mode="Online")
    for s in ai["students"][:12]:
        insert(c, "attendance_exemptions", student_id=s["id"], subject_id=ai["subj"][s["sem"]][0][0], classes=2, reason="Approved on-duty leave (symposium)", approved_by="HOD")
        insert(c, "documents", student_id=s["id"], name="Demo admission record", kind="Admission", filename="admission.txt", content=b"DEMO DATA - sample document, not a real record.", uploaded_by="seed", uploaded_at=now())
    insert(c, "documents", student_id=hero["id"], name="Demo bonafide certificate", kind="Certificate", filename="bonafide.txt", content=b"DEMO DATA - sample document, not a real record.", uploaded_by="seed", uploaded_at=now())

    # ---- halls ----
    def hall(code, name, building, floor, rows, spb, aisles, available=1, blocked=(), accessible=(), reserved=(), notes=""):
        h = insert(c, "halls", code=code, name=name, building=building, floor=floor, location=f"{building}, {floor} floor", rows=len(rows), benches_per_row=max(rows), seats_per_bench=spb, available=available, restrictions="", notes=notes)
        states = {**{k: "blocked" for k in blocked}, **{k: "accessible" for k in accessible}, **{k: "reserved" for k in reserved}}
        H.save_layout(c, h, rows, aisles, spb, states)
    hall("EH-101", "Examination Hall 101", "Main Block", "Ground", [6] * 8, 2, [3], accessible=("1-1-1", "1-1-2"), blocked=("8-6-1", "8-6-2"))
    hall("EH-102", "Examination Hall 102", "Main Block", "Ground", [5] * 8, 2, [2], accessible=("1-5-2",))
    hall("EH-201", "Examination Hall 201", "Main Block", "First", [6] * 7, 2, [2, 4])
    hall("LH-301", "Lecture Hall 301", "Technology Block", "Third", [4, 5, 6, 6, 6, 6], 2, [3], reserved=("1-1-1",))
    hall("LH-302", "Lecture Hall 302", "Technology Block", "Third", [5] * 6, 2, [2])
    hall("AUD-1", "Auditorium Annex", "Admin Block", "Ground", [10] * 10, 1, [5])
    hall("DH-1", "Drawing Hall", "Technology Block", "Second", [4] * 8, 1, [2])
    hall("SR-12", "Seminar Room 12 (small)", "Library Block", "First", [3] * 4, 1, [1], notes="Small room: use it alone to see capacity validation")
    hall("LAB-5", "Computer Lab 5", "Technology Block", "First", [5] * 5, 1, [2], available=0, notes="Under maintenance")

    # ---- users ----
    pw = generate_password_hash(DEMO_PASSWORD)
    def user(username, name, r, dep=None, student=None):
        return insert(c, "users", username=username, full_name=name, password_hash=pw, role_id=role[r], department_id=dep, student_id=student)
    user("admin", "Demo Super Administrator", "superadmin")
    user("coe", "Dr. Demo Controller", "coe")
    user("examcell", "Demo Exam Cell Officer", "examcell")
    user("hod.aiml", "Dr. Demo HOD (AIML)", "hod", ai["id"])
    fac = user("faculty", "Prof. Demo Faculty", "faculty", ai["id"])
    user("finance", "Demo Finance Officer", "finance")
    inv_user = user("invigilator", "Mr. Demo Invigilator", "invigilator", ai["id"])
    user("student", "Arun Prasath (Demo Student A)", "student", ai["id"], hero["id"])
    for t in twins[:2]:
        user(t["regno"].lower(), t["name"], "student", ai["id"], t["id"])
    for sec in ("A", "B"):
        for sem, year in ((5, 3), (3, 2)):
            for sid, _ in ai["subj"][sem][:2]:
                insert(c, "faculty_assignments", user_id=fac, subject_id=sid, section_id=ai["sections"][(year, sec)])
    insert(c, "invigilators", user_id=inv_user, staff_no="DEMO-INV-001", name="Mr. Demo Invigilator", department_id=ai["id"])
    deps = list(depts.values())
    for i in range(2, 41):
        insert(c, "invigilators", staff_no=f"DEMO-INV-{i:03d}", name=f"Prof. {person()}", department_id=deps[i % len(deps)]["id"])

    # ---- examination sessions ----
    def monday(offset_weeks):
        return TODAY + dt.timedelta(days=(7 - TODAY.weekday()) % 7 or 7) + dt.timedelta(weeks=offset_weeks)
    slots = json.dumps(db.get_setting(c, "slot_templates"))
    def session(name, start, days, codes, etype="End Semester Examination", status="draft", gap=0):
        s = insert(c, "exam_sessions", name=name, academic_year=AY, exam_type=etype, semesters="3,5,7", regulation_id=reg, start_date=start.isoformat(), end_date=(start + dt.timedelta(days=days)).isoformat(),
                   weekdays=json.dumps([0, 1, 2, 3, 4, 5]), slots=slots, duration_min=180, max_per_day=1, min_gap_days=gap, holidays="[]", restricted="[]", status=status, created_at=now())
        ids = [depts[x]["id"] for x in codes]
        marks = ",".join("?" * len(ids))
        for j in q(c, f"SELECT id, exam_duration, semester FROM subjects WHERE department_id IN ({marks}) AND semester IN (3,5,7) ORDER BY code", ids):
            insert(c, "exam_subjects", session_id=s, subject_id=j["id"], duration_min=j["exam_duration"])
        # arrear subjects (any earlier semester) join the same session
        for r in q(c, f"SELECT DISTINCT a.subject_id j FROM arrear_records a JOIN students s ON s.id=a.student_id WHERE a.status='Active' AND s.department_id IN ({marks})", ids):
            c.execute("INSERT OR IGNORE INTO exam_subjects(session_id,subject_id,duration_min) VALUES(?,?,180)", (s, r["j"]))
        c.execute(f"""INSERT OR IGNORE INTO exam_candidates(exam_subject_id,student_id,candidate_type)
            SELECT es.id, a.student_id, 'Arrear' FROM exam_subjects es JOIN arrear_records a ON a.subject_id=es.subject_id AND a.status='Active'
            JOIN students st ON st.id=a.student_id WHERE es.session_id=? AND st.department_id IN ({marks})""", [s, *ids])
        c.execute(f"""INSERT OR IGNORE INTO exam_candidates(exam_subject_id,student_id,candidate_type)
            SELECT es.id, st.id, 'Regular' FROM exam_subjects es JOIN subjects j ON j.id=es.subject_id
            JOIN students st ON st.department_id=j.department_id AND st.semester=j.semester WHERE es.session_id=? AND st.department_id IN ({marks})""", [s, *ids])
        c.execute("DELETE FROM exam_subjects WHERE session_id=? AND id NOT IN (SELECT exam_subject_id FROM exam_candidates)", (s,))
        return s
    def version(sid, strategy, status="draft"):
        p = Problem(c, sid)
        a, notes = p.solve(strategy)
        n = one(c, "SELECT COALESCE(MAX(version_no),0)+1 n FROM exam_timetable_versions WHERE session_id=?", (sid,))["n"]
        v = insert(c, "exam_timetable_versions", session_id=sid, version_no=n, strategy=strategy, status=status, stats=json.dumps(p.stats(a, notes)), history=json.dumps([dict(at=now(), by="seed", what="Generated")]), created_by="seed", created_at=now())
        for e, (d, sl) in a.items():
            insert(c, "exam_timetable", version_id=v, exam_subject_id=e, exam_date=d, slot=sl, start_time=p.slots[sl]["start"], end_time=p.slots[sl]["end"])
        return v, p, a

    main = session(f"End Semester Examination - Odd Semester {AY} (AIML & CSE)", monday(1), 24, ["AIML", "CSE"])
    v, p, a = version(main, "balanced", "published")
    assert not p.validate(a), p.validate(a)[:3]
    c.execute("UPDATE exam_sessions SET status='published', published_version_id=? WHERE id=?", (v, main))
    elig = H.session_eligibility(c, main)
    for d, sl in sorted(set(a.values())):
        H.allocate_slot(c, v, d, sl, None, "mixed", elig)
    H.auto_invigilators(c, v)
    # make sure the demo invigilator has duty on the first examination
    first = one(c, "SELECT id FROM hall_allocations WHERE version_id=? ORDER BY exam_date, slot, hall_id LIMIT 1", (v,))["id"]
    c.execute("INSERT OR IGNORE INTO invigilator_assignments(invigilator_id,hall_allocation_id) VALUES(1,?)", (first,))
    H.issue_tickets(c, main)

    demo = session("Demo Scheduling Session - AIML Regular + Arrear", monday(6), 18, ["AIML"], "Regular Examination")
    v0, p0, a0 = version(demo, "baseline")
    assert any(x["type"] == "Student clash" for x in p0.validate(a0))

    past = session(f"End Semester Examination - May {AY_START} (IT)", dt.date(AY_START, 5, 4), 24, ["IT"], status="completed")
    vp, pp, ap = version(past, "compact", "published")
    c.execute("UPDATE exam_sessions SET published_version_id=? WHERE id=?", (vp, past))
    for r in q(c, "SELECT ec.exam_subject_id e, ec.student_id s FROM exam_candidates ec JOIN exam_subjects es ON es.id=ec.exam_subject_id WHERE es.session_id=?", (past,)):
        insert(c, "exam_attendance", exam_subject_id=r["e"], student_id=r["s"], status="Absent" if rnd.random() < 0.04 else "Present", marked_by="seed", marked_at=f"{AY_START}-05-10 10:00:00")
    some = q(c, "SELECT r.id, r.marks FROM results r JOIN students s ON s.id=r.student_id WHERE s.department_id=? AND r.passed=1 LIMIT 3", (depts["IT"]["id"],))
    for i, r in enumerate(some):
        insert(c, "revaluation_requests", result_id=r["id"], reason="Expected a higher score", status=["Requested", "Under review", "No change"][i], old_marks=r["marks"], requested_at=now())

    for u in q(c, "SELECT id FROM users WHERE student_id IS NOT NULL"):
        insert(c, "notifications", user_id=u["id"], title="Timetable published", body="Your end semester timetable and seat allocation are available.", link="/my/timetable", created_at=now())
        insert(c, "notifications", user_id=u["id"], title="Hall ticket available", body="Download your hall ticket from My Hall Ticket.", link="/my/hallticket", created_at=now())
    for u in q(c, "SELECT u.id FROM users u JOIN roles r ON r.id=u.role_id WHERE r.key IN('superadmin','coe','examcell')"):
        insert(c, "notifications", user_id=u["id"], title="Draft schedule has student clashes", body="The demo scheduling session's manual baseline needs optimisation.", link=f"/scheduler/{demo}", created_at=now())
    db.audit(c, "system", "Demo data generated", "Settings", "seed", new=f"{stu_n} students")
    c.commit()
    c.close()
    return stu_n

if __name__ == "__main__":
    t = dt.datetime.now()
    print("students:", run(), "seconds:", (dt.datetime.now() - t).total_seconds())
