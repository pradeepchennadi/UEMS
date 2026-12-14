"""Hall layouts, seat allocation, invigilation and hall tickets."""
import json, hmac, hashlib, os
from collections import defaultdict
from db import q, one, insert, now, get_setting
from metrics import metrics
from scheduler import Problem

class Problem409(ValueError):
    pass

def save_layout(c, hall_id, rows, aisles, seats_per_bench, states):
    """rows: bench count per row; states: {"r-b-s": state}. Physical seats are the source of truth."""
    if not rows or len(rows) > 40 or any(not 1 <= n <= 20 for n in rows) or not 1 <= seats_per_bench <= 6:
        raise ValueError("Layout needs 1-40 rows, 1-20 benches per row and 1-6 seats per bench.")
    in_use = one(c, """SELECT COUNT(*) n FROM seating_allocations a JOIN exam_timetable_versions v ON v.id=a.version_id JOIN hall_seats s ON s.id=a.seat_id
        WHERE a.hall_id=? AND v.status='published' AND a.exam_date>=date('now')""", (hall_id,))["n"]
    existing = {(r["row_no"], r["bench_no"], r["seat_no"]): r for r in q(c, "SELECT * FROM hall_seats WHERE hall_id=?", (hall_id,))}
    wanted = {}
    for r, n in enumerate(rows, 1):
        for b in range(1, n + 1):
            for s in range(1, seats_per_bench + 1):
                st = states.get(f"{r}-{b}-{s}", "available")
                if st not in ("available", "blocked", "reserved", "accessible"):
                    st = "available"
                wanted[(r, b, s)] = st
    allocated = {r["seat_id"] for r in q(c, "SELECT a.seat_id FROM seating_allocations a JOIN exam_timetable_versions v ON v.id=a.version_id WHERE a.hall_id=? AND v.status='published' AND a.exam_date>=date('now')", (hall_id,))} if in_use else set()
    for key, old in existing.items():
        if old["id"] in allocated and wanted.get(key) not in ("available", "accessible"):
            raise ValueError(f"Seat {old['label']} is allocated in a published upcoming examination. Clear that seating plan first.")
    for key, old in existing.items():
        if key not in wanted:
            used = one(c, "SELECT 1 x FROM seating_allocations WHERE seat_id=?", (old["id"],))
            c.execute("UPDATE hall_seats SET state='retired' WHERE id=?" if used else "DELETE FROM hall_seats WHERE id=?", (old["id"],))
    for (r, b, s), st in wanted.items():
        label = f"R{r}-B{b}-S{s}"
        if (r, b, s) in existing:
            c.execute("UPDATE hall_seats SET state=? WHERE id=?", (st, existing[(r, b, s)]["id"]))
        else:
            insert(c, "hall_seats", hall_id=hall_id, row_no=r, bench_no=b, seat_no=s, label=label, state=st)
    c.execute("UPDATE halls SET rows=?, benches_per_row=?, seats_per_bench=? WHERE id=?", (len(rows), max(rows), seats_per_bench, hall_id))
    layout = json.dumps(dict(rows=rows, aisles=aisles, seats_per_bench=seats_per_bench))
    c.execute("INSERT INTO hall_layouts(hall_id,layout,updated_at) VALUES(?,?,?) ON CONFLICT(hall_id) DO UPDATE SET layout=excluded.layout, updated_at=excluded.updated_at", (hall_id, layout, now()))

def session_eligibility(c, session_id):
    return metrics(c, "s.id IN (SELECT ec.student_id FROM exam_candidates ec JOIN exam_subjects es ON es.id=ec.exam_subject_id WHERE es.session_id=?)", (session_id,))

def slot_candidates(c, version_id, date, slot, elig):
    rows = q(c, """SELECT ec.student_id, t.exam_subject_id, st.register_no, st.needs_accessible, j.code FROM exam_timetable t
        JOIN exam_candidates ec ON ec.exam_subject_id=t.exam_subject_id JOIN students st ON st.id=ec.student_id
        JOIN exam_subjects es ON es.id=t.exam_subject_id JOIN subjects j ON j.id=es.subject_id
        WHERE t.version_id=? AND t.exam_date=? AND t.slot=? ORDER BY j.code, st.register_no""", (version_id, date, slot))
    return [r for r in rows if elig[r["student_id"]]["eligibility"] != "Ineligible"]

def busy_seats(c, version_id, date, slot):
    v = one(c, "SELECT s.id sid, s.slots FROM exam_timetable_versions v JOIN exam_sessions s ON s.id=v.session_id WHERE v.id=?", (version_id,))
    mine = {x["name"]: x for x in json.loads(v["slots"])}[slot]
    rows = q(c, """SELECT a.seat_id, a.slot, s.slots FROM seating_allocations a JOIN exam_timetable_versions v ON v.id=a.version_id
        JOIN exam_sessions s ON s.id=v.session_id WHERE a.exam_date=? AND v.status='published' AND s.id<>?""", (date, v["sid"]))
    out = set()
    for r in rows:
        o = {x["name"]: x for x in json.loads(r["slots"])}[r["slot"]]
        if o["start"] < mine["end"] and mine["start"] < o["end"]:
            out.add(r["seat_id"])
    return out

def allocate_slot(c, version_id, date, slot, hall_ids=None, mode="mixed", elig=None):
    """Assign every candidate of one date/session to a unique usable seat, or raise without writing."""
    if elig is None:
        sid = one(c, "SELECT session_id s FROM exam_timetable_versions WHERE id=?", (version_id,))["s"]
        elig = session_eligibility(c, sid)
    cands = slot_candidates(c, version_id, date, slot, elig)
    halls = q(c, "SELECT * FROM halls WHERE available=1 ORDER BY code")
    if hall_ids:
        bad = q(c, f"SELECT name FROM halls WHERE available=0 AND id IN ({','.join('?' * len(hall_ids))})", hall_ids)
        if bad:
            raise Problem409(f"{bad[0]['name']} is marked unavailable and cannot be allocated.")
        halls = [h for h in halls if h["id"] in hall_ids]
    busy = busy_seats(c, version_id, date, slot)
    seats = {h["id"]: [s for s in q(c, "SELECT * FROM hall_seats WHERE hall_id=? AND state IN('available','accessible') ORDER BY row_no,bench_no,seat_no", (h["id"],)) if s["id"] not in busy] for h in halls}
    capacity = sum(map(len, seats.values()))
    if len(cands) > capacity:
        raise Problem409(f"Insufficient capacity for {date} {slot}: {len(cands)} candidates need seats but the selected halls offer only {capacity} usable seats (short by {len(cands) - capacity}). Select more halls.")
    if mode == "mixed":
        groups = defaultdict(list)
        for r in cands:
            groups[r["code"]].append(r)
        queues, cands = sorted(groups.values(), key=len, reverse=True), []
        while any(queues):
            queues = sorted([g for g in queues if g], key=len, reverse=True)
            for g in queues:
                cands.append(g.pop(0))
    order = sorted(halls, key=lambda h: -len(seats[h["id"]]))
    flat = [s for h in order for s in seats[h["id"]]]
    plan, taken = [], set()
    for r in [r for r in cands if r["needs_accessible"]]:
        seat = next((s for s in flat if s["state"] == "accessible" and s["id"] not in taken), None) or next(s for s in flat if s["id"] not in taken)
        taken.add(seat["id"]); plan.append((r, seat))
    normal = iter([s for s in flat if s["state"] == "available" and s["id"] not in taken] + [s for s in flat if s["state"] == "accessible" and s["id"] not in taken])
    plan += [(r, next(normal)) for r in cands if not r["needs_accessible"]]
    c.execute("DELETE FROM seating_allocations WHERE version_id=? AND exam_date=? AND slot=?", (version_id, date, slot))
    c.execute("DELETE FROM hall_allocations WHERE version_id=? AND exam_date=? AND slot=?", (version_id, date, slot))
    count = defaultdict(int)
    for r, s in plan:
        insert(c, "seating_allocations", version_id=version_id, exam_date=date, slot=slot, hall_id=s["hall_id"], seat_id=s["id"], student_id=r["student_id"], exam_subject_id=r["exam_subject_id"])
        count[s["hall_id"]] += 1
    for h, n in count.items():
        insert(c, "hall_allocations", version_id=version_id, exam_date=date, slot=slot, hall_id=h, student_count=n)
    return dict(candidates=len(plan), halls=len(count), capacity=capacity)

def overlapping_duty(c, invigilator_id, allocation_id):
    a = one(c, "SELECT h.exam_date, h.slot, s.slots FROM hall_allocations h JOIN exam_timetable_versions v ON v.id=h.version_id JOIN exam_sessions s ON s.id=v.session_id WHERE h.id=?", (allocation_id,))
    mine = {x["name"]: x for x in json.loads(a["slots"])}[a["slot"]]
    for r in q(c, """SELECT h.slot, s.slots, hl.name FROM invigilator_assignments ia JOIN hall_allocations h ON h.id=ia.hall_allocation_id
        JOIN exam_timetable_versions v ON v.id=h.version_id JOIN exam_sessions s ON s.id=v.session_id JOIN halls hl ON hl.id=h.hall_id
        WHERE ia.invigilator_id=? AND h.exam_date=? AND h.id<>? AND v.status IN('published','approved')""", (invigilator_id, a["exam_date"], allocation_id)):
        o = {x["name"]: x for x in json.loads(r["slots"])}[r["slot"]]
        if o["start"] < mine["end"] and mine["start"] < o["end"]:
            return r["name"]
    return None

def auto_invigilators(c, version_id):
    per = get_setting(c, "students_per_invigilator", 30)
    load = {r["id"]: r["n"] for r in q(c, "SELECT i.id, COUNT(a.id) n FROM invigilators i LEFT JOIN invigilator_assignments a ON a.invigilator_id=i.id WHERE i.available=1 GROUP BY i.id")}
    added, short = 0, 0
    for h in q(c, "SELECT * FROM hall_allocations WHERE version_id=? ORDER BY exam_date, slot, hall_id", (version_id,)):
        have = one(c, "SELECT COUNT(*) n FROM invigilator_assignments WHERE hall_allocation_id=?", (h["id"],))["n"]
        need = max(1, -(-h["student_count"] // per)) - have
        for i in sorted(load, key=lambda k: (load[k], k)):
            if need <= 0:
                break
            if one(c, "SELECT 1 x FROM invigilator_assignments WHERE invigilator_id=? AND hall_allocation_id=?", (i, h["id"])) or overlapping_duty(c, i, h["id"]):
                continue
            insert(c, "invigilator_assignments", invigilator_id=i, hall_allocation_id=h["id"])
            load[i] += 1; added += 1; need -= 1
        short += max(0, need)
    return dict(assigned=added, unfilled=short)

def ticket_code(session_id, student_id):
    key = os.environ.get("SECRET_KEY", "demo-secret").encode()
    return "UEMS-" + hmac.new(key, f"{session_id}:{student_id}".encode(), hashlib.sha256).hexdigest()[:12].upper()

def issue_tickets(c, session_id):
    s = one(c, "SELECT * FROM exam_sessions WHERE id=?", (session_id,))
    if not s["published_version_id"]:
        raise Problem409("Hall tickets can be issued only after the timetable is published.")
    elig = session_eligibility(c, session_id)
    papers = {r["i"]: r["n"] for r in q(c, "SELECT ec.student_id i, COUNT(*) n FROM exam_candidates ec JOIN exam_subjects es ON es.id=ec.exam_subject_id WHERE es.session_id=? GROUP BY 1", (session_id,))}
    seated = {r["i"]: r["n"] for r in q(c, "SELECT student_id i, COUNT(*) n FROM seating_allocations WHERE version_id=? GROUP BY 1", (s["published_version_id"],))}
    c.execute("DELETE FROM hall_tickets WHERE session_id=?", (session_id,))
    issued = ineligible = unseated = 0
    for st, n in papers.items():
        if elig[st]["eligibility"] == "Ineligible":
            ineligible += 1
        elif seated.get(st, 0) < n:
            unseated += 1
        else:
            insert(c, "hall_tickets", session_id=session_id, student_id=st, code=ticket_code(session_id, st), issued_at=now())
            issued += 1
    return dict(issued=issued, withheld_ineligible=ineligible, awaiting_seats=unseated)
