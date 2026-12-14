"""Student metrics and configurable eligibility rules, computed from source records."""
import datetime as dt
from db import q, get_setting

DEFAULT_RULES = {
    "attendance": {"enabled": True, "mode": "block", "minimum": 75, "conditional_from": 65, "count_leave": True, "authority": "DEMO rule AR-01 (replace with the approved regulation)"},
    "academic": {"enabled": True, "mode": "warn", "min_internal_percent": 40, "authority": "DEMO rule AC-02"},
    "fee": {"enabled": True, "mode": "warn", "overdue_limit": 0, "authority": "DEMO rule FE-03"},
    "registration": {"enabled": True, "mode": "warn", "authority": "DEMO rule RG-04"},
}

GRADES = [(91, "O"), (81, "A+"), (71, "A"), (61, "B+"), (56, "B"), (50, "C")]
GRADE_POINTS = {"O": 10, "A+": 9, "A": 8, "B+": 7, "B": 6, "C": 5, "U": 0}

def grade_for(marks):
    for floor, g in GRADES:
        if marks >= floor:
            return g
    return "U"

def min_attendance(c):
    return get_setting(c, "rules", DEFAULT_RULES)["attendance"]["minimum"]

def metrics(c, where="1=1", args=()):
    """Return {student_id: metrics} for students matching `where` (alias s)."""
    rules = get_setting(c, "rules", DEFAULT_RULES)
    sub = f"SELECT s.id FROM students s WHERE {where}"
    out = {r["id"]: dict(conducted=0, attended=0, leave=0, arrears=0, int_got=0.0, int_max=0.0, int_missing=0, low_internal=0,
                         payable=0.0, paid=0.0, overdue=0.0, registered=0, semester=r["semester"])
           for r in q(c, f"SELECT s.id,s.semester FROM students s WHERE {where}", args)}
    def each(sql):
        return q(c, sql.format(sub=sub), args)
    for r in each("SELECT a.student_id i,SUM(conducted) c,SUM(attended) a FROM attendance a JOIN students st ON st.id=a.student_id JOIN subjects j ON j.id=a.subject_id AND j.semester=st.semester WHERE a.student_id IN ({sub}) GROUP BY 1"):
        out[r["i"]].update(conducted=r["c"], attended=r["a"])
    for r in each("SELECT e.student_id i,SUM(classes) n FROM attendance_exemptions e JOIN students st ON st.id=e.student_id JOIN subjects j ON j.id=e.subject_id AND j.semester=st.semester WHERE e.student_id IN ({sub}) GROUP BY 1"):
        out[r["i"]]["leave"] = r["n"]
    for r in each("SELECT student_id i,COUNT(*) n FROM arrear_records WHERE status='Active' AND student_id IN ({sub}) GROUP BY 1"):
        out[r["i"]]["arrears"] = r["n"]
    for r in each("""SELECT i, SUM(got) got, SUM(mx) mx, SUM(missing) missing, SUM(CASE WHEN missing=0 AND got*100.0/mx < %d THEN 1 ELSE 0 END) low FROM (
        SELECT m.student_id i, ia.subject_id, SUM(COALESCE(m.marks,0)) got, SUM(ia.max_marks) mx, SUM(m.marks IS NULL) missing
        FROM internal_marks m JOIN internal_assessments ia ON ia.id=m.assessment_id JOIN students st ON st.id=m.student_id JOIN subjects j ON j.id=ia.subject_id AND j.semester=st.semester
        WHERE m.student_id IN ({sub}) GROUP BY 1,2) GROUP BY i""" % rules["academic"]["min_internal_percent"]):
        out[r["i"]].update(int_got=r["got"], int_max=r["mx"], int_missing=r["missing"], low_internal=r["low"])
    today = dt.date.today().isoformat()
    for r in each("""SELECT o.student_id i, SUM(o.amount) payable, SUM(COALESCE(t.p,0)) paid,
        SUM(CASE WHEN o.due_date<'%s' THEN MAX(o.amount-COALESCE(t.p,0),0) ELSE 0 END) overdue
        FROM student_fee_obligations o LEFT JOIN (SELECT obligation_id, SUM(amount) p FROM fee_transactions WHERE status='Verified' GROUP BY 1) t ON t.obligation_id=o.id
        WHERE o.student_id IN ({sub}) GROUP BY 1""" % today):
        out[r["i"]].update(payable=r["payable"], paid=r["paid"], overdue=r["overdue"])
    for r in each("SELECT student_id i, COUNT(*) n FROM exam_candidates WHERE student_id IN ({sub}) GROUP BY 1"):
        out[r["i"]]["registered"] = r["n"]
    open_departments = {r["d"] for r in q(c, """SELECT DISTINCT j.department_id d FROM exam_subjects es JOIN subjects j ON j.id=es.subject_id
        JOIN exam_sessions x ON x.id=es.session_id WHERE x.status<>'completed'""")}
    for r in q(c, f"SELECT s.id, s.department_id FROM students s WHERE {where}", args):
        out[r["id"]]["session_open"] = r["department_id"] in open_departments
    for m in out.values():
        finish(m, rules)
    return out

def finish(m, rules):
    a = rules["attendance"]
    eff = m["attended"] + (m["leave"] if a.get("count_leave") else 0)
    m["attendance"] = round(min(100, eff * 100 / m["conducted"]), 1) if m["conducted"] else None
    m["outstanding"] = round(m["payable"] - m["paid"], 2)
    m["internal_percent"] = round(m["int_got"] * 100 / m["int_max"], 1) if m["int_max"] else None
    m["internal_status"] = "Not started" if not m["int_max"] else "Pending" if m["int_missing"] else f"{m['low_internal']} below minimum" if m["low_internal"] else "Complete"
    m["fee_status"] = "Overdue" if m["overdue"] > 0 else "Partially paid" if m["outstanding"] > 0 and m["paid"] > 0 else "Pending" if m["outstanding"] > 0 else "Paid"
    checks = []
    def check(key, label, state, reason):
        r = rules[key]
        if not r["enabled"]:
            checks.append(dict(key=key, label=label, state="Not enforced", reason="Rule disabled in configuration", authority=r["authority"]))
            return
        if state == "fail" and not (r["mode"] == "block" and r.get("authority", "").strip()):
            state, reason = "warn", reason + " (advisory only: this rule does not block)"
        checks.append(dict(key=key, label=label, state={"pass": "Passed", "warn": "Conditional", "fail": "Failed"}[state], reason=reason, authority=r["authority"]))
    p = m["attendance"]
    if p is None:
        check("attendance", "Attendance", "pass", "No classes recorded yet")
    elif p >= a["minimum"]:
        check("attendance", "Attendance", "pass", f"Attendance {p}% meets the {a['minimum']}% requirement")
    elif p >= a["conditional_from"]:
        check("attendance", "Attendance", "warn", f"Attendance {p}% is below {a['minimum']}%; condonation required")
    else:
        check("attendance", "Attendance", "fail", f"Attendance {p}% is below the condonation floor of {a['conditional_from']}%")
    check("academic", "Academic requirements", "fail" if m["low_internal"] else "pass",
          f"{m['low_internal']} subject(s) below {rules['academic']['min_internal_percent']}% internal marks" if m["low_internal"] else "Internal mark minimum met")
    check("fee", "Fee clearance", "fail" if m["overdue"] > rules["fee"]["overdue_limit"] else "pass",
          f"Overdue fee of Rs {m['overdue']:,.0f}" if m["overdue"] > rules["fee"]["overdue_limit"] else "No overdue fee beyond the limit")
    open_now = m.get("session_open", True)
    check("registration", "Examination registration", "pass" if m["registered"] or not open_now else "fail",
          f"Registered for {m['registered']} paper(s)" if m["registered"] else "Not registered in the open examination session" if open_now else "No examination session is open for this department")
    m["checks"] = checks
    states = [x["state"] for x in checks]
    m["eligibility"] = "Ineligible" if "Failed" in states else "Conditional" if "Conditional" in states else "Eligible"
    m["reasons"] = "; ".join(x["reason"] for x in checks if x["state"] in ("Failed", "Conditional")) or "All checks passed"

def hide_fee(m):
    """Remove money details from eligibility text for roles without fee access."""
    for c in m["checks"]:
        if c["key"] == "fee" and c["state"] in ("Failed", "Conditional"):
            c["reason"] = "Fee clearance pending (contact the finance office)"
        elif c["key"] == "fee":
            c["reason"] = "Fee clearance in order"
    m["reasons"] = "; ".join(c["reason"] for c in m["checks"] if c["state"] in ("Failed", "Conditional")) or "All checks passed"
    return m
