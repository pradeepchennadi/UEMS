"""Halls, seating, invigilation, hall tickets, exam attendance, results and revaluation."""
import db
import io, json, datetime as dt
from flask import request, jsonify, send_file
from reportlab.lib import colors
from reportlab.lib.pagesizes import A4, landscape
from reportlab.lib.units import mm
from reportlab.pdfgen import canvas
from reportlab.graphics.barcode.qr import QrCodeWidget
from reportlab.graphics.shapes import Drawing
from reportlab.graphics import renderPDF
from core import *
from metrics import metrics, grade_for, GRADE_POINTS, hide_fee
import halls as H

NAVY = colors.HexColor("#14284B")

def published_sessions():
    return q(conn(), "SELECT * FROM exam_sessions WHERE published_version_id IS NOT NULL")

# ------------------------------------------------------------------ halls
@app.get("/api/halls")
@need("halls.view")
def halls_list():
    c = conn()
    rows = q(c, """SELECT h.*, SUM(s.state<>'retired') physical, SUM(s.state IN('available','accessible')) usable, SUM(s.state='blocked') blocked, SUM(s.state='reserved') reserved
        FROM halls h LEFT JOIN hall_seats s ON s.hall_id=h.id GROUP BY h.id ORDER BY h.code""")
    today = dt.date.today().isoformat()
    bookings = q(c, """SELECT a.exam_date date, a.slot, h.name hall, a.student_count students, x.name session, a.status FROM hall_allocations a JOIN exam_timetable_versions v ON v.id=a.version_id
        JOIN exam_sessions x ON x.id=v.session_id JOIN halls h ON h.id=a.hall_id WHERE v.status='published' AND a.exam_date>=? ORDER BY a.exam_date, a.slot DESC, h.code""", (today,))
    usable = sum(r["usable"] or 0 for r in rows if r["available"])
    next_slot = (bookings[0]["date"], bookings[0]["slot"]) if bookings else None
    allocated = sum(b["students"] for b in bookings if next_slot and (b["date"], b["slot"]) == next_slot)
    stats = dict(total=len(rows), available=sum(r["available"] for r in rows), unavailable=sum(not r["available"] for r in rows), capacity=sum(r["physical"] or 0 for r in rows),
                 allocated=allocated, free=usable - allocated, next=" ".join(next_slot) if next_slot else None, bookings=len(bookings))
    return jsonify(halls=rows, stats=stats, bookings=bookings[:200])

HALL_FIELDS = ["code", "name", "building", "floor", "location", "available", "restrictions", "notes"]

@app.post("/api/halls")
@need("halls.manage")
def add_hall():
    c, d = conn(), body()
    if not str(d.get("code", "")).strip() or not str(d.get("name", "")).strip():
        raise ApiError("Hall ID and hall name are required.")
    rows, per, spb = int(d["rows"]), int(d["benches_per_row"]), int(d["seats_per_bench"])
    hid = insert(c, "halls", **{k: d.get(k) for k in HALL_FIELDS if k != "available"}, available=int(bool(d.get("available", True))), rows=rows, benches_per_row=per, seats_per_bench=spb)
    H.save_layout(c, hid, [per] * rows, d.get("aisles") or [per // 2], spb, {})
    log("Hall created", "Hall Plan", d["code"], new=dict(rows=rows, benches=per, seats=spb))
    c.commit()
    return jsonify(id=hid, capacity=rows * per * spb)

@app.put("/api/halls/<int:hid>")
@need("halls.manage")
def edit_hall(hid):
    c, d = conn(), body()
    vals = {k: d[k] for k in HALL_FIELDS if k in d}
    if "available" in vals:
        vals["available"] = int(bool(vals["available"]))
        if not vals["available"] and one(c, "SELECT 1 x FROM hall_allocations a JOIN exam_timetable_versions v ON v.id=a.version_id WHERE a.hall_id=? AND v.status='published' AND a.exam_date>=date('now')", (hid,)):
            raise ApiError("This hall has upcoming published allocations. Regenerate those seating plans first.", 409)
    c.execute(f"UPDATE halls SET {','.join(k + '=?' for k in vals)} WHERE id=?", [*vals.values(), hid])
    log("Hall details updated", "Hall Plan", hid, new=vals)
    c.commit()
    return jsonify(ok=True)

@app.delete("/api/halls/<int:hid>")
@need("halls.manage")
def del_hall(hid):
    if one(conn(), "SELECT 1 x FROM hall_allocations WHERE hall_id=?", (hid,)):
        raise ApiError("This hall has allocation history. Mark it unavailable instead.", 409)
    conn().execute("DELETE FROM halls WHERE id=?", (hid,))
    log("Hall deleted", "Hall Plan", hid)
    conn().commit()
    return jsonify(ok=True)

@app.get("/api/halls/<int:hid>")
@need("halls.view", "invigilation.view")
def hall_detail(hid):
    c = conn()
    hall = one(c, "SELECT * FROM halls WHERE id=?", (hid,))
    if not hall:
        raise ApiError("Hall not found.", 404)
    layout = json.loads(one(c, "SELECT layout FROM hall_layouts WHERE hall_id=?", (hid,))["layout"])
    seats = q(c, "SELECT * FROM hall_seats WHERE hall_id=? AND state<>'retired' ORDER BY row_no,bench_no,seat_no", (hid,))
    a = request.args
    if a.get("version_id"):
        if current_user()["role"] == "invigilator" and not one(c, """SELECT 1 x FROM invigilator_assignments ia JOIN invigilators i ON i.id=ia.invigilator_id JOIN hall_allocations h ON h.id=ia.hall_allocation_id
                WHERE i.user_id=? AND h.hall_id=? AND h.version_id=? AND h.exam_date=? AND h.slot=?""", (current_user()["id"], hid, a["version_id"], a["date"], a["slot"])):
            raise ApiError("You can view seating only for your assigned halls.", 403)
        occ = {r["seat_id"]: r for r in q(c, """SELECT sa.seat_id, s.register_no, s.name, j.code, d.code dept FROM seating_allocations sa JOIN students s ON s.id=sa.student_id JOIN departments d ON d.id=s.department_id
            JOIN exam_subjects es ON es.id=sa.exam_subject_id JOIN subjects j ON j.id=es.subject_id WHERE sa.hall_id=? AND sa.version_id=? AND sa.exam_date=? AND sa.slot=?""", (hid, a["version_id"], a["date"], a["slot"]))}
        for s in seats:
            s["occupant"] = occ.get(s["id"])
    return jsonify(hall=hall, layout=layout, seats=seats)

@app.put("/api/halls/<int:hid>/layout")
@need("halls.manage")
def put_layout(hid):
    c, d = conn(), body()
    old = one(c, "SELECT layout FROM hall_layouts WHERE hall_id=?", (hid,))
    if not old:
        raise ApiError("Hall not found.", 404)
    H.save_layout(c, hid, [int(x) for x in d["rows"]], [int(x) for x in d.get("aisles", [])], int(d["seats_per_bench"]), d.get("states", {}))
    log("Hall layout changed", "Hall Plan", hid, old["layout"], d["rows"])
    c.commit()
    return jsonify(ok=True)

# ------------------------------------------------------------------ allocation
def published_version(vid):
    v = one(conn(), "SELECT v.*, x.name session, x.published_version_id FROM exam_timetable_versions v JOIN exam_sessions x ON x.id=v.session_id WHERE v.id=?", (vid,))
    if not v or v["status"] not in ("approved", "published"):
        raise ApiError("Hall allocation needs an approved or published timetable.", 409)
    return v

@app.get("/api/allocations")
@need("halls.view", "exams.view")
def allocations():
    c = conn()
    versions = q(c, "SELECT v.id, v.version_no, v.status, x.name, x.id session_id FROM exam_timetable_versions v JOIN exam_sessions x ON x.id=v.session_id WHERE v.status IN('approved','published') AND x.status<>'completed' ORDER BY x.start_date, v.version_no DESC")
    vid = request.args.get("version_id", type=int) or (versions[0]["id"] if versions else None)
    slots = []
    if vid:
        v = published_version(vid)
        elig = H.session_eligibility(c, v["session_id"])
        for r in q(c, "SELECT DISTINCT exam_date date, slot FROM exam_timetable WHERE version_id=? ORDER BY date, start_time", (vid,)):
            cands = H.slot_candidates(c, vid, r["date"], r["slot"], elig)
            halls = q(c, "SELECT a.id, a.hall_id, h.code, h.name, a.student_count, a.status, a.approved_by, (SELECT COUNT(*) FROM hall_seats s WHERE s.hall_id=h.id AND s.state IN('available','accessible')) usable, (SELECT GROUP_CONCAT(i.name, ', ') FROM invigilator_assignments ia JOIN invigilators i ON i.id=ia.invigilator_id WHERE ia.hall_allocation_id=a.id) invigilators FROM hall_allocations a JOIN halls h ON h.id=a.hall_id WHERE a.version_id=? AND a.exam_date=? AND a.slot=? ORDER BY h.code", (vid, r["date"], r["slot"]))
            seated = {x["student_id"] for x in q(c, "SELECT student_id FROM seating_allocations WHERE version_id=? AND exam_date=? AND slot=?", (vid, r["date"], r["slot"]))}
            want = {x["student_id"] for x in cands}
            status = "Not allocated" if not halls else "Allocated" if seated == want and all(h["status"] == "valid" for h in halls) else "Needs regeneration"
            slots.append({**r, "candidates": len(cands), "seated": len(seated), "halls": halls, "status": status,
                          "approval": "-" if not halls else "Approved" if all(h["approved_by"] for h in halls) else "Pending"})
    return jsonify(versions=versions, version_id=vid, slots=slots)

@app.post("/api/allocations")
@need("halls.manage")
def allocate():
    c, d = conn(), body()
    c.execute("BEGIN IMMEDIATE")
    v = published_version(d["version_id"])
    slots = [(d["date"], d["slot"])] if d.get("date") else [(r["exam_date"], r["slot"]) for r in q(c, "SELECT DISTINCT exam_date, slot FROM exam_timetable WHERE version_id=?", (v["id"],))]
    elig = H.session_eligibility(c, v["session_id"])
    done = [H.allocate_slot(c, v["id"], date, slot, [int(i) for i in d.get("hall_ids") or []] or None, d.get("mode", "mixed"), elig) for date, slot in slots]
    duty = H.auto_invigilators(c, v["id"])
    c.execute("UPDATE hall_tickets SET status='Revoked' WHERE session_id=?", (v["session_id"],))
    log("Hall allocation generated", "Hall Plan", f"version {v['id']}", new=f"{len(done)} session(s)")
    if v["status"] == "published":
        notify(c, [r["id"] for r in q(c, "SELECT id FROM users WHERE student_id IN (SELECT student_id FROM seating_allocations WHERE version_id=?)", (v["id"],))], "Hall allocation updated", "Check your hall and seat number.", "/my/timetable")
    c.commit()
    return jsonify(sessions=len(done), seated=sum(x["candidates"] for x in done), invigilators=duty)

@app.post("/api/allocations/approve")
@need("exams.approve")
def approve_allocation():
    c, d = conn(), body()
    c.execute("BEGIN IMMEDIATE")
    v = published_version(d["version_id"])
    date, slot = d["date"], d["slot"]
    rows = q(c, "SELECT * FROM hall_allocations WHERE version_id=? AND exam_date=? AND slot=?", (v["id"], date, slot))
    seated = {x["student_id"] for x in q(c, "SELECT student_id FROM seating_allocations WHERE version_id=? AND exam_date=? AND slot=?", (v["id"], date, slot))}
    want = {x["student_id"] for x in H.slot_candidates(c, v["id"], date, slot, H.session_eligibility(c, v["session_id"]))}
    if not rows or seated != want or any(r["status"] != "valid" for r in rows):
        raise ApiError("Seating for this session is incomplete or out of date. Allocate it again before approving.", 409)
    c.execute("UPDATE hall_allocations SET approved_by=?, approved_at=? WHERE version_id=? AND exam_date=? AND slot=?", (current_user()["username"], db.now(), v["id"], date, slot))
    log("Hall allocation approved", "Hall Plan", f"version {v['id']} {date} {slot}")
    c.commit()
    return jsonify(ok=True)

@app.delete("/api/allocations")
@need("halls.manage")
def clear_allocation():
    c, a = conn(), request.args
    v = published_version(a["version_id"])
    for t in ("seating_allocations", "hall_allocations"):
        c.execute(f"DELETE FROM {t} WHERE version_id=? AND exam_date=? AND slot=?", (v["id"], a["date"], a["slot"]))
    c.execute("UPDATE hall_tickets SET status='Revoked' WHERE session_id=?", (v["session_id"],))
    log("Hall allocation cleared", "Hall Plan", f"version {v['id']} {a['date']} {a['slot']}")
    c.commit()
    return jsonify(ok=True)

SEATING = """SELECT s.id student_id, s.register_no, s.name student, d.code dept, j.code, j.name subject, sa.exam_date date, sa.slot, h.code hall_code, h.name hall, h.building, h.floor,
    hs.row_no row, hs.bench_no bench, hs.seat_no seat, hs.label, x.name session FROM seating_allocations sa JOIN students s ON s.id=sa.student_id JOIN departments d ON d.id=s.department_id
    JOIN exam_subjects es ON es.id=sa.exam_subject_id JOIN subjects j ON j.id=es.subject_id JOIN halls h ON h.id=sa.hall_id JOIN hall_seats hs ON hs.id=sa.seat_id
    JOIN exam_timetable_versions v ON v.id=sa.version_id JOIN exam_sessions x ON x.id=v.session_id"""

@app.get("/api/seating/report")
@need("halls.view")
def seating_report():
    c, a = conn(), request.args
    published_version(a.get("version_id"))
    where, args = ["sa.version_id=?"], [a["version_id"]]
    for key, col in (("date", "sa.exam_date"), ("slot", "sa.slot"), ("hall_id", "sa.hall_id")):
        if a.get(key):
            where.append(f"{col}=?"); args.append(a[key])
    view = a.get("view", "student")
    order = {"register": "s.register_no, sa.exam_date", "hall": "sa.exam_date, sa.slot, h.code, hs.row_no, hs.bench_no, hs.seat_no"}.get(view, "sa.exam_date, sa.slot, j.code, s.register_no")
    rows = q(c, f"{SEATING} WHERE {' AND '.join(where)} ORDER BY {order}", args)
    if view == "subject":
        agg = {}
        for r in rows:
            k = (r["date"], r["slot"], r["code"], r["hall_code"])
            agg.setdefault(k, dict(date=r["date"], slot=r["slot"], code=r["code"], subject=r["subject"], hall=r["hall"], students=0, first=r["register_no"], last=r["register_no"]))
            agg[k]["students"] += 1; agg[k]["first"] = min(agg[k]["first"], r["register_no"]); agg[k]["last"] = max(agg[k]["last"], r["register_no"])
        return table_response("Subject-wise Hall Allocation", [["date", "Date"], ["slot", "Session"], ["code", "Code"], ["subject", "Subject"], ["hall", "Hall"], ["students", "Students"], ["first", "From"], ["last", "To"]], list(agg.values()))
    if view == "utilisation":
        rows = q(c, f"""SELECT sa.exam_date date, sa.slot, h.name hall, COUNT(*) allocated, (SELECT COUNT(*) FROM hall_seats s WHERE s.hall_id=h.id AND s.state IN('available','accessible')) usable
            FROM seating_allocations sa JOIN halls h ON h.id=sa.hall_id WHERE {' AND '.join(where)} GROUP BY sa.exam_date, sa.slot, h.id ORDER BY 1,2,3""", args)
        for r in rows:
            r["percent"] = round(r["allocated"] * 100 / r["usable"], 1) if r["usable"] else 0
        return table_response("Hall Capacity Utilisation", [["date", "Date"], ["slot", "Session"], ["hall", "Hall"], ["allocated", "Allocated"], ["usable", "Usable seats"], ["percent", "Utilisation %"]], rows)
    cols = [["register_no", "Register No"], ["student", "Student"], ["dept", "Dept"], ["code", "Subject"], ["date", "Date"], ["slot", "Session"], ["hall", "Hall"], ["row", "Row"], ["bench", "Bench"], ["seat", "Seat"], ["label", "Seat No"]]
    return table_response({"register": "Register-number-wise Seating List", "hall": "Hall-wise Seating Chart"}.get(view, "Student-wise Seating Allocation"), cols, rows)

@app.get("/api/seating/lookup")
@need("halls.view", "invigilation.view", "self.view")
def lookup():
    u = current_user()
    reg = request.args.get("register_no", "").strip().upper()
    extra, args = "", [reg]
    if u["role"] == "student":
        extra, args = " AND s.id=?", [reg, u["student_id"]]
    if u["role"] == "invigilator":
        extra, args = " AND sa.hall_id IN (SELECT h2.hall_id FROM hall_allocations h2 JOIN invigilator_assignments ia ON ia.hall_allocation_id=h2.id JOIN invigilators i ON i.id=ia.invigilator_id WHERE i.user_id=? AND h2.version_id=sa.version_id AND h2.exam_date=sa.exam_date AND h2.slot=sa.slot)", [reg, u["id"]]
    return jsonify(q(conn(), f"{SEATING} WHERE s.register_no=? AND v.status='published' {extra} ORDER BY sa.exam_date", args))

@app.get("/api/seating/display.pdf")
@need("halls.view", "invigilation.view")
def display_sheet():
    c, a = conn(), request.args
    published_version(a.get("version_id"))
    where, args = "sa.version_id=? AND sa.exam_date=? AND sa.slot=?", [a["version_id"], a["date"], a["slot"]]
    if a.get("hall_id"):
        where += " AND sa.hall_id=?"; args.append(a["hall_id"])
    if current_user()["role"] == "invigilator":
        where += " AND sa.hall_id IN (SELECT h2.hall_id FROM hall_allocations h2 JOIN invigilator_assignments ia ON ia.hall_allocation_id=h2.id JOIN invigilators i ON i.id=ia.invigilator_id WHERE i.user_id=? AND h2.version_id=sa.version_id AND h2.exam_date=sa.exam_date AND h2.slot=sa.slot)"
        args.append(current_user()["id"])
    rows = q(c, f"{SEATING} WHERE {where} ORDER BY h.code, hs.row_no, hs.bench_no, hs.seat_no", args)
    if not rows:
        raise ApiError("No seating exists for this selection.", 404)
    buf = io.BytesIO()
    W, Hh = landscape(A4)
    pdf = canvas.Canvas(buf, pagesize=(W, Hh))
    uni = get_setting(c, "university")["name"]
    for code in sorted({r["hall_code"] for r in rows}):
        mine = [r for r in rows if r["hall_code"] == code]
        hall = one(c, "SELECT * FROM halls WHERE code=?", (code,))
        pdf.setFont("Helvetica-Bold", 14); pdf.drawCentredString(W / 2, Hh - 30, uni)
        pdf.setFont("Helvetica", 11); pdf.drawCentredString(W / 2, Hh - 46, f"{hall['name']} ({code}), {hall['building']} | {a['date']} {a['slot']} | {len(mine)} candidates | DEMO DATA")
        pdf.setFillColor(NAVY); pdf.rect(W / 4, Hh - 72, W / 2, 14, fill=1, stroke=0)
        pdf.setFillColor(colors.white); pdf.setFont("Helvetica-Bold", 8); pdf.drawCentredString(W / 2, Hh - 68, "FRONT / BLACKBOARD")
        spb, per = hall["seats_per_bench"], hall["benches_per_row"]
        cw, ch = (W - 40) / (per * spb), min(36, (Hh - 120) / hall["rows"])
        for r in mine:
            x = 20 + ((r["bench"] - 1) * spb + r["seat"] - 1) * cw
            y = Hh - 82 - r["row"] * ch
            pdf.setStrokeColor(colors.HexColor("#8A99B5")); pdf.setFillColor(colors.black); pdf.rect(x + 1, y + 2, cw - 2, ch - 4)
            size = min(7, cw / 9)
            pdf.setFont("Helvetica-Bold", size); pdf.drawCentredString(x + cw / 2, y + ch / 2 + 2, r["register_no"])
            pdf.setFont("Helvetica", size); pdf.drawCentredString(x + cw / 2, y + ch / 2 - 7, f"{r['code']} | {r['label']}")
        pdf.showPage()
    pdf.save(); buf.seek(0)
    return send_file(buf, as_attachment=True, download_name=f"hall_display_{a['date']}_{a['slot']}.pdf", mimetype="application/pdf")

# ------------------------------------------------------------------ invigilators
@app.get("/api/invigilators")
@need("halls.view", "exams.manage")
def invigilators():
    c = conn()
    staff = q(c, """SELECT i.*, d.code dept, (SELECT COUNT(*) FROM invigilator_assignments ia JOIN hall_allocations h ON h.id=ia.hall_allocation_id JOIN exam_timetable_versions v ON v.id=h.version_id
        WHERE ia.invigilator_id=i.id AND v.status IN('published','approved')) duties FROM invigilators i LEFT JOIN departments d ON d.id=i.department_id ORDER BY i.staff_no""")
    return jsonify(staff=staff)

@app.post("/api/invigilators")
@app.put("/api/invigilators/<int:iid>")
@need("ops.manage")
def save_invigilator(iid=None):
    c, d = conn(), body()
    vals = {k: d[k] for k in ("staff_no", "name", "department_id", "available") if k in d}
    if iid:
        c.execute(f"UPDATE invigilators SET {','.join(k + '=?' for k in vals)} WHERE id=?", [*vals.values(), iid])
    else:
        if not vals.get("staff_no") or not vals.get("name"):
            raise ApiError("Staff number and name are required.")
        insert(c, "invigilators", **vals)
    log("Invigilator saved", "Operations", iid or vals.get("staff_no"), new=vals)
    c.commit()
    return jsonify(ok=True)

@app.get("/api/duties")
@need("invigilation.view")
def duties():
    u = current_user()
    where, args = "v.status IN('published','approved') AND x.status<>'completed'", []
    if u["role"] == "invigilator":
        where += " AND i.user_id=?"; args.append(u["id"])
    rows = q(conn(), f"""SELECT ia.id, h.id allocation_id, h.version_id, h.hall_id, h.exam_date date, h.slot, hl.code hall_code, hl.name hall, hl.building, h.student_count students, i.id invigilator_id, i.staff_no, i.name invigilator, x.name session
        FROM invigilator_assignments ia JOIN invigilators i ON i.id=ia.invigilator_id JOIN hall_allocations h ON h.id=ia.hall_allocation_id JOIN halls hl ON hl.id=h.hall_id
        JOIN exam_timetable_versions v ON v.id=h.version_id JOIN exam_sessions x ON x.id=v.session_id WHERE {where} ORDER BY h.exam_date, h.slot DESC, hl.code, i.name""", args)
    return table_response("Invigilation Duty Report", [["date", "Date"], ["slot", "Session"], ["hall", "Hall"], ["building", "Building"], ["students", "Candidates"], ["invigilator", "Invigilator"], ["staff_no", "Staff No"], ["session", "Examination"]], rows)

@app.post("/api/duties")
@need("ops.manage")
def assign_duty():
    c, d = conn(), body()
    if d.get("auto"):
        out = H.auto_invigilators(c, d["version_id"])
    else:
        i = one(c, "SELECT * FROM invigilators WHERE id=?", (d["invigilator_id"],))
        if not i or not i["available"]:
            raise ApiError("That staff member is not available.")
        clash = H.overlapping_duty(c, i["id"], d["allocation_id"])
        if clash:
            raise ApiError(f"{i['name']} already has an overlapping duty in {clash}.", 409)
        insert(c, "invigilator_assignments", invigilator_id=i["id"], hall_allocation_id=d["allocation_id"])
        if i["user_id"]:
            notify(c, [i["user_id"]], "Invigilation duty assigned", "A new duty has been added to your schedule.", "/ops/duties")
        out = dict(assigned=1)
    log("Invigilator assignment", "Operations", d.get("allocation_id") or d.get("version_id"), new=out)
    c.commit()
    return jsonify(out)

@app.delete("/api/duties/<int:did>")
@need("ops.manage")
def del_duty(did):
    conn().execute("DELETE FROM invigilator_assignments WHERE id=?", (did,))
    log("Invigilator assignment removed", "Operations", did)
    conn().commit()
    return jsonify(ok=True)

# ------------------------------------------------------------------ examination attendance
def my_allocation(aid):
    c, u = conn(), current_user()
    h = one(c, "SELECT h.*, hl.name hall FROM hall_allocations h JOIN halls hl ON hl.id=h.hall_id WHERE h.id=?", (aid,))
    if not h:
        raise ApiError("Hall allocation not found.", 404)
    if u["role"] == "invigilator" and not one(c, "SELECT 1 x FROM invigilator_assignments ia JOIN invigilators i ON i.id=ia.invigilator_id WHERE ia.hall_allocation_id=? AND i.user_id=?", (aid, u["id"])):
        raise ApiError("This hall is not assigned to you.", 403)
    return h

@app.get("/api/attendance/<int:aid>")
@need("invigilation.view")
def exam_sheet(aid):
    h = my_allocation(aid)
    rows = q(conn(), """SELECT s.id student_id, sa.exam_subject_id, s.register_no, s.name student, j.code, hs.label seat,
        a.status, a.remarks, a.marked_at, a.marked_by FROM seating_allocations sa JOIN students s ON s.id=sa.student_id JOIN exam_subjects es ON es.id=sa.exam_subject_id JOIN subjects j ON j.id=es.subject_id
        JOIN hall_seats hs ON hs.id=sa.seat_id LEFT JOIN exam_attendance a ON a.id=(SELECT MAX(id) FROM exam_attendance WHERE exam_subject_id=sa.exam_subject_id AND student_id=s.id)
        WHERE sa.version_id=? AND sa.exam_date=? AND sa.slot=? AND sa.hall_id=? ORDER BY hs.row_no, hs.bench_no, hs.seat_no""", (h["version_id"], h["exam_date"], h["slot"], h["hall_id"]))
    for r in rows:
        r["signature"] = ""
        r["status"] = r["status"] or "Not marked"
    return table_response(f"Attendance Sheet - {h['hall']} {h['exam_date']} {h['slot']}", [["seat", "Seat"], ["register_no", "Register No"], ["student", "Student"], ["code", "Subject"], ["status", "Status"], ["signature", "Signature"]], rows, allocation=h)

@app.post("/api/attendance/<int:aid>")
@need("attendance.exam", "ops.manage")
def mark_exam(aid):
    c, d = conn(), body()
    h = my_allocation(aid)
    valid = {(r["student_id"], r["exam_subject_id"]) for r in q(c, "SELECT student_id, exam_subject_id FROM seating_allocations WHERE version_id=? AND exam_date=? AND slot=? AND hall_id=?", (h["version_id"], h["exam_date"], h["slot"], h["hall_id"]))}
    for m in d["marks"]:
        key = (int(m["student_id"]), int(m["exam_subject_id"]))
        if key not in valid:
            raise ApiError("A candidate not seated in this hall was submitted.", 403)
        if m["status"] not in ("Present", "Absent", "Malpractice", "Late entry"):
            raise ApiError("Unknown attendance status.")
        if m["status"] == "Malpractice" and not str(m.get("remarks", "")).strip():
            raise ApiError("Enter remarks for every malpractice report.")
        insert(c, "exam_attendance", student_id=key[0], exam_subject_id=key[1], status=m["status"], remarks=m.get("remarks", ""), marked_by=current_user()["username"], marked_at=db.now())
    log("Examination attendance recorded", "Operations", f"allocation {aid}", new=f"{len(d['marks'])} candidate(s)")
    c.commit()
    return jsonify(ok=True)

@app.get("/api/malpractice")
@need("ops.manage", "attendance.exam")
def malpractice():
    u = current_user()
    extra, args = ("AND a.marked_by=?", [u["username"]]) if u["role"] == "invigilator" else ("", [])
    rows = q(conn(), f"""SELECT s.id student_id, s.register_no, s.name student, j.code, x.name session, a.remarks, a.marked_by, a.marked_at FROM exam_attendance a JOIN students s ON s.id=a.student_id
        JOIN exam_subjects es ON es.id=a.exam_subject_id JOIN subjects j ON j.id=es.subject_id JOIN exam_sessions x ON x.id=es.session_id WHERE a.status='Malpractice' {extra} ORDER BY a.id DESC""", args)
    return table_response("Malpractice Records", [["register_no", "Register No"], ["student", "Student"], ["code", "Subject"], ["session", "Examination"], ["remarks", "Remarks"], ["marked_by", "Reported by"], ["marked_at", "Time"]], rows)

# ------------------------------------------------------------------ registrations, eligibility, tickets
@app.get("/api/ops/registrations")
@need("ops.manage", "exams.manage")
def registrations():
    x = request.args.get("session_id", type=int)
    rows = q(conn(), """SELECT ec.id, s.id student_id, s.register_no, s.name student, d.code dept, j.code, j.name subject, ec.candidate_type type, x.name session, x.status FROM exam_candidates ec
        JOIN students s ON s.id=ec.student_id JOIN departments d ON d.id=s.department_id JOIN exam_subjects es ON es.id=ec.exam_subject_id JOIN subjects j ON j.id=es.subject_id JOIN exam_sessions x ON x.id=es.session_id
        WHERE es.session_id=? ORDER BY s.register_no, j.code""", (x,))
    return table_response("Examination Registrations", [["register_no", "Register No"], ["student", "Student"], ["dept", "Dept"], ["code", "Code"], ["subject", "Subject"], ["type", "Type"]], rows)

@app.delete("/api/ops/registrations/<int:cid>")
@need("ops.manage", "exams.manage")
def del_registration(cid):
    c = conn()
    r = one(c, "SELECT ec.student_id, es.subject_id, x.status, x.id x FROM exam_candidates ec JOIN exam_subjects es ON es.id=ec.exam_subject_id JOIN exam_sessions x ON x.id=es.session_id WHERE ec.id=?", (cid,))
    if not r:
        raise ApiError("Registration not found.", 404)
    if r["status"] in ("approved", "published", "completed"):
        raise ApiError("Registrations are locked after approval.", 409)
    c.execute("DELETE FROM exam_candidates WHERE id=?", (cid,))
    log("Examination registration removed", "Operations", cid, old=r)
    c.commit()
    return jsonify(ok=True)

@app.get("/api/ops/eligibility")
@need("ops.manage", "exams.manage")
def eligibility():
    c = conn()
    x = request.args.get("session_id", type=int)
    ms = H.session_eligibility(c, x)
    if not can("fees.view"):
        for m in ms.values():
            hide_fee(m)
    students = {r["id"]: r for r in q(c, "SELECT s.id, s.register_no, s.name, d.code dept FROM students s JOIN departments d ON d.id=s.department_id")}
    rows = [dict(student_id=i, register_no=students[i]["register_no"], student=students[i]["name"], dept=students[i]["dept"], status=m["eligibility"], reasons=m["reasons"],
                 **{k["key"]: k["state"] for k in m["checks"]}) for i, m in ms.items()]
    return table_response("Eligibility Verification", [["register_no", "Register No"], ["student", "Student"], ["dept", "Dept"], ["attendance", "Attendance"], ["academic", "Academic"], ["fee", "Fee"], ["registration", "Registration"], ["status", "Overall"], ["reasons", "Reasons"]], sorted(rows, key=lambda r: r["register_no"]))

@app.post("/api/ops/tickets")
@need("ops.manage")
def issue():
    c = conn()
    x = body()["session_id"]
    c.execute("BEGIN IMMEDIATE")
    out = H.issue_tickets(c, x)
    log("Hall tickets issued", "Operations", x, new=out)
    notify(c, [r["id"] for r in q(c, "SELECT id FROM users WHERE student_id IN (SELECT student_id FROM hall_tickets WHERE session_id=?)", (x,))], "Hall ticket available", "Your hall ticket is ready to download.", "/my/hallticket")
    c.commit()
    return jsonify(out)

@app.get("/api/tickets")
@need("ops.manage", "self.view")
def tickets():
    u = current_user()
    where, args = "1=1", []
    if u["role"] == "student":
        where, args = "t.student_id=? AND t.status='Issued'", [u["student_id"]]
    elif request.args.get("session_id"):
        where, args = "t.session_id=?", [request.args["session_id"]]
    rows = q(conn(), f"SELECT t.id, t.code, t.status, t.issued_at, s.id student_id, s.register_no, s.name student, x.name session FROM hall_tickets t JOIN students s ON s.id=t.student_id JOIN exam_sessions x ON x.id=t.session_id WHERE {where} ORDER BY s.register_no", args)
    return jsonify(rows)

def logo_path():
    c = conn()
    p = get_setting(c, "university").get("logo", "/static/logo.png").split("?")[0]
    return os.path.join(ROOT, p.lstrip("/"))

def letterhead(pdf, title, W, Hh):
    pdf.drawImage(logo_path(), 36, Hh - 92, 62, 62, mask="auto", preserveAspectRatio=True)
    pdf.setFillColor(NAVY); pdf.setFont("Helvetica-Bold", 16); pdf.drawString(110, Hh - 55, get_setting(conn(), "university")["name"].upper())
    pdf.setFont("Helvetica", 11); pdf.drawString(110, Hh - 73, title)
    pdf.setStrokeColor(NAVY); pdf.setLineWidth(1.2); pdf.line(36, Hh - 102, W - 36, Hh - 102)
    pdf.setFillColor(colors.HexColor("#B91C1C")); pdf.setFont("Helvetica-Bold", 8); pdf.drawRightString(W - 36, Hh - 22, "DEMONSTRATION COPY - NOT A VALID UNIVERSITY DOCUMENT")
    pdf.setFillColor(colors.black)

@app.get("/api/tickets/<int:tid>/pdf")
@need("ops.manage", "self.view")
def ticket_pdf(tid):
    c = conn()
    t = one(c, "SELECT t.*, x.name session, x.published_version_id v FROM hall_tickets t JOIN exam_sessions x ON x.id=t.session_id WHERE t.id=?", (tid,))
    if not t or (current_user()["role"] == "student" and t["student_id"] != current_user()["student_id"]):
        raise ApiError("Hall ticket not found.", 404)
    if t["status"] != "Issued":
        raise ApiError("This hall ticket was revoked after a change. It must be issued again.", 409)
    s = one(c, "SELECT s.*, d.name department, p.name programme FROM students s JOIN departments d ON d.id=s.department_id JOIN programmes p ON p.id=s.programme_id WHERE s.id=?", (t["student_id"],))
    papers = q(c, f"{SEATING} WHERE sa.version_id=? AND sa.student_id=? ORDER BY sa.exam_date", (t["v"], s["id"]))
    buf = io.BytesIO()
    W, Hh = A4
    pdf = canvas.Canvas(buf, pagesize=A4)
    letterhead(pdf, "EXAMINATION HALL TICKET", W, Hh)
    pdf.setFont("Helvetica", 9); pdf.drawString(36, Hh - 118, t["session"])
    y = Hh - 140
    for label, value in (("Student name", s["name"]), ("Register number", s["register_no"]), ("Department", s["department"]), ("Programme", s["programme"]), ("Semester", s["semester"])):
        pdf.setFont("Helvetica", 9); pdf.drawString(36, y, label)
        pdf.setFont("Helvetica-Bold", 10); pdf.drawString(140, y, str(value)); y -= 17
    pdf.rect(W - 126, Hh - 222, 90, 108)
    pdf.setFont("Helvetica-Bold", 26); pdf.drawCentredString(W - 81, Hh - 170, "".join(p[0] for p in s["name"].split()[:2]).upper())
    pdf.setFont("Helvetica", 7); pdf.drawCentredString(W - 81, Hh - 212, "Affix photograph")
    y = Hh - 245
    heads = [(36, "Code"), (92, "Subject"), (292, "Date"), (350, "Session"), (405, "Hall"), (500, "Seat")]
    pdf.setFillColor(NAVY); pdf.rect(32, y - 5, W - 64, 17, fill=1, stroke=0); pdf.setFillColor(colors.white); pdf.setFont("Helvetica-Bold", 8)
    for x, h_ in heads:
        pdf.drawString(x, y, h_)
    pdf.setFillColor(colors.black); pdf.setFont("Helvetica", 8)
    for r in papers:
        y -= 17
        if y < 250:
            pdf.showPage(); y = Hh - 60; pdf.setFont("Helvetica", 8)
        for x, v in zip([h_[0] for h_ in heads], [r["code"], r["subject"][:42], r["date"], r["slot"], f"{r['hall_code']}, {r['building']}"[:22], r["label"]]):
            pdf.drawString(x, y, str(v))
        pdf.setStrokeColor(colors.HexColor("#D5DCE8")); pdf.line(32, y - 5, W - 32, y - 5)
    y -= 30
    pdf.setFont("Helvetica-Bold", 9); pdf.drawString(36, y, "Instructions")
    pdf.setFont("Helvetica", 8)
    for i, line in enumerate(get_setting(c, "ticket_instructions"), 1):
        y -= 13; pdf.drawString(36, y, f"{i}. {line}")
    qr = QrCodeWidget(f"{t['code']}|{s['register_no']}")
    b = qr.getBounds(); d = Drawing(80, 80, transform=[80 / (b[2] - b[0]), 0, 0, 80 / (b[3] - b[1]), 0, 0]); d.add(qr)
    renderPDF.draw(d, pdf, 36, 55)
    pdf.drawString(36, 45, f"Verification reference: {t['code']}")
    pdf.line(W - 210, 75, W - 36, 75); pdf.drawCentredString(W - 123, 63, "Controller of Examinations")
    pdf.save(); buf.seek(0)
    return send_file(buf, as_attachment=True, download_name=f"hallticket_{s['register_no']}.pdf", mimetype="application/pdf")

@app.get("/api/tickets/verify")
@need("ops.manage", "invigilation.view")
def verify():
    r = one(conn(), "SELECT t.status, t.code, s.register_no, s.name, x.name session FROM hall_tickets t JOIN students s ON s.id=t.student_id JOIN exam_sessions x ON x.id=t.session_id WHERE t.code=?", (request.args.get("code", "").strip().upper(),))
    if not r:
        raise ApiError("No hall ticket matches that reference.", 404)
    return jsonify(r)

# ------------------------------------------------------------------ results and revaluation
def apply_result(c, r):
    """Update arrear history after a verified result."""
    j = one(c, "SELECT * FROM subjects WHERE id=?", (r["subject_id"],))
    a = one(c, "SELECT * FROM arrear_records WHERE student_id=? AND subject_id=?", (r["student_id"], j["id"]))
    status = "Cleared" if r["passed"] else "Active"
    if a:
        c.execute("UPDATE arrear_records SET attempts=?, last_exam_date=?, last_result=?, status=? WHERE id=?", (max(a["attempts"], r["attempt"]), r["exam_date"], r["grade"], status, a["id"]))
    elif not r["passed"]:
        insert(c, "arrear_records", student_id=r["student_id"], subject_id=j["id"], semester=j["semester"], regulation="R2023", attempts=r["attempt"], last_exam_date=r["exam_date"], last_result=r["grade"])
    if not a or a["status"] != status:
        log("Arrear status changed", "Results", f"student {r['student_id']} {j['code']}", a["status"] if a else None, status)

@app.get("/api/results/summary")
@need("results.manage")
def results_summary():
    rows = q(conn(), """SELECT x.id session_id, x.name session, j.code, j.name subject, r.status, COUNT(*) candidates, SUM(r.passed) passed, ROUND(AVG(r.marks),1) average
        FROM results r JOIN exam_sessions x ON x.id=r.session_id JOIN subjects j ON j.id=r.subject_id WHERE r.superseded=0 GROUP BY x.id, j.id, r.status ORDER BY x.id, j.code""")
    for r in rows:
        r["pass_percent"] = round(r["passed"] * 100 / r["candidates"], 1)
    return table_response("Result Summary", [["session", "Examination"], ["code", "Code"], ["subject", "Subject"], ["candidates", "Results"], ["passed", "Passed"], ["pass_percent", "Pass %"], ["average", "Average"], ["status", "Status"]], rows)

@app.post("/api/results/publish")
@need("results.manage")
def publish_results():
    c = conn()
    x = body()["session_id"]
    c.execute("BEGIN IMMEDIATE")
    drafts = q(c, "SELECT * FROM results WHERE session_id=? AND status='Draft'", (x,))
    if not drafts:
        raise ApiError("There are no draft results to publish for this session.")
    for r in drafts:
        c.execute("UPDATE results SET superseded=1 WHERE student_id=? AND subject_id=? AND id<>?", (r["student_id"], r["subject_id"], r["id"]))
        c.execute("UPDATE results SET status='Published' WHERE id=?", (r["id"],))
        apply_result(c, r)
    notify(c, [r["id"] for r in q(c, "SELECT id FROM users WHERE student_id IN (SELECT student_id FROM results WHERE session_id=?)", (x,))], "Results published", "Your results are now available.", "/my/profile")
    log("Results published", "Results", x, new=f"{len(drafts)} result(s)")
    c.commit()
    return jsonify(published=len(drafts))

@app.get("/api/revaluations")
@need("results.manage", "self.view")
def revaluations():
    u = current_user()
    where, args = ("r.student_id=?", [u["student_id"]]) if u["role"] == "student" else ("1=1", [])
    rows = q(conn(), f"""SELECT v.*, s.id student_id, s.register_no, s.name student, j.code, j.name subject FROM revaluation_requests v JOIN results r ON r.id=v.result_id JOIN students s ON s.id=r.student_id
        JOIN subjects j ON j.id=r.subject_id WHERE {where} ORDER BY v.id DESC""", args)
    return table_response("Revaluation Requests", [["register_no", "Register No"], ["student", "Student"], ["code", "Code"], ["old_marks", "Marks"], ["new_marks", "Revised"], ["reason", "Reason"], ["status", "Status"], ["requested_at", "Requested"]], rows)

@app.post("/api/revaluations")
@need("results.manage", "self.view")
def request_reval():
    c, d, u = conn(), body(), current_user()
    r = one(c, "SELECT * FROM results WHERE id=? AND status='Published' AND superseded=0", (d["result_id"],))
    if not r or (u["role"] == "student" and r["student_id"] != u["student_id"]):
        raise ApiError("Result not found.", 404)
    if one(c, "SELECT 1 x FROM revaluation_requests WHERE result_id=? AND status IN('Requested','Under review')", (r["id"],)):
        raise ApiError("A revaluation request is already open for this result.", 409)
    insert(c, "revaluation_requests", result_id=r["id"], reason=str(d.get("reason", ""))[:300], old_marks=r["marks"], requested_at=db.now())
    log("Revaluation requested", "Results", r["id"])
    c.commit()
    return jsonify(ok=True)

@app.put("/api/revaluations/<int:rid>")
@need("results.manage")
def decide_reval(rid):
    c, d = conn(), body()
    v = one(c, "SELECT * FROM revaluation_requests WHERE id=?", (rid,))
    if not v or v["status"] not in ("Requested", "Under review"):
        raise ApiError("This request is already closed.", 409)
    status = d["status"]
    if status not in ("Under review", "No change", "Revised"):
        raise ApiError("Unknown status.")
    r = one(c, "SELECT * FROM results WHERE id=?", (v["result_id"],))
    new = None
    if status == "Revised":
        new = float(d["new_marks"])
        if not 0 <= new <= 100:
            raise ApiError("Marks must be between 0 and 100.")
        c.execute("UPDATE results SET superseded=1 WHERE id=?", (r["id"],))
        row = {**r, "marks": new, "grade": grade_for(new), "passed": int(new >= 50), "superseded": 0}
        row.pop("id")
        insert(c, "results", **row)
        apply_result(c, row)
    c.execute("UPDATE revaluation_requests SET status=?, new_marks=?, decided_at=? WHERE id=?", (status, new, db.now(), rid))
    notify(c, [x["id"] for x in q(c, "SELECT id FROM users WHERE student_id=?", (r["student_id"],))], "Revaluation update", f"Your revaluation request is now: {status}.", "/my/profile")
    log("Revaluation updated", "Results", rid, v["status"], dict(status=status, marks=new))
    c.commit()
    return jsonify(ok=True)

@app.get("/api/students/<int:sid>/gradesheet")
@need("results.manage", "self.view", "marks.view")
def gradesheet(sid):
    c = conn()
    visible_student(sid)
    s = one(c, "SELECT s.*, p.name programme FROM students s JOIN programmes p ON p.id=s.programme_id WHERE s.id=?", (sid,))
    rows = q(c, "SELECT j.semester, j.code, j.name, j.credits, r.grade, r.passed FROM results r JOIN subjects j ON j.id=r.subject_id WHERE r.student_id=? AND r.superseded=0 AND r.status='Published' ORDER BY j.semester, j.code", (sid,))
    if not rows:
        raise ApiError("No published results yet.", 404)
    buf = io.BytesIO(); W, Hh = A4
    pdf = canvas.Canvas(buf, pagesize=A4)
    letterhead(pdf, "CONSOLIDATED GRADE SHEET", W, Hh)
    pdf.setFont("Helvetica-Bold", 10); pdf.drawString(36, Hh - 122, f"{s['name']}  |  {s['register_no']}  |  {s['programme']}")
    y = Hh - 145
    for sem in sorted({r["semester"] for r in rows}):
        part = [r for r in rows if r["semester"] == sem]
        if y < 80 + 13 * len(part):
            pdf.showPage(); y = Hh - 60
        cr = sum(r["credits"] for r in part)
        pdf.setFont("Helvetica-Bold", 9); pdf.drawString(36, y, f"Semester {sem}   SGPA {sum(r['credits'] * GRADE_POINTS[r['grade']] for r in part) / cr:.2f}")
        pdf.setFont("Helvetica", 8)
        for r in part:
            y -= 13
            pdf.drawString(46, y, r["code"]); pdf.drawString(120, y, r["name"][:60]); pdf.drawString(430, y, f"{r['credits']} cr"); pdf.drawString(490, y, r["grade"])
        y -= 22
    pdf.save(); buf.seek(0)
    return send_file(buf, as_attachment=True, download_name=f"gradesheet_{s['register_no']}.pdf", mimetype="application/pdf")
