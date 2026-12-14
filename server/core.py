"""Flask app, authentication, server-side authorisation and exports."""
import io, os, json, secrets, time, functools
from flask import Flask, g, request, session, jsonify, send_file, abort
from werkzeug.security import check_password_hash, generate_password_hash
from werkzeug.exceptions import HTTPException
import openpyxl
from openpyxl.styles import Font, PatternFill
from reportlab.lib import colors
from reportlab.lib.pagesizes import A4, landscape
from reportlab.lib.styles import getSampleStyleSheet
from reportlab.platypus import SimpleDocTemplate, Paragraph, Table, TableStyle, Spacer
from xml.sax.saxutils import escape
import db
from db import q, one, insert, audit, get_setting

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
DEMO_MODE = os.environ.get("DEMO_MODE", "1") == "1"
ACCESS_CODE = os.environ.get("DEMO_ACCESS_CODE", "")
app = Flask(__name__, static_folder=os.path.join(ROOT, "static"), static_url_path="/static")
app.config.update(SECRET_KEY=os.environ.get("SECRET_KEY") or secrets.token_hex(32), SESSION_COOKIE_HTTPONLY=True, SESSION_COOKIE_SAMESITE="Lax",
                  SESSION_COOKIE_SECURE=os.environ.get("COOKIE_SECURE", "0") == "1", MAX_CONTENT_LENGTH=8 * 1024 * 1024, PERMANENT_SESSION_LIFETIME=8 * 3600)

class ApiError(Exception):
    def __init__(self, message, code=400, **extra):
        super().__init__(message)
        self.code, self.extra = code, extra

def conn():
    if "db" not in g:
        g.db = db.connect()
    return g.db

@app.teardown_appcontext
def close(_e):
    c = g.pop("db", None)
    if c:
        c.close()

@app.errorhandler(Exception)
def errors(e):
    if "db" in g:
        g.db.rollback()
    if isinstance(e, ApiError):
        return jsonify(error=str(e), **e.extra), e.code
    if type(e).__name__ == "Problem409":
        return jsonify(error=str(e)), 409
    if isinstance(e, HTTPException):
        return jsonify(error=e.description), e.code
    if isinstance(e, db.sqlite3.IntegrityError):
        msg = str(e)
        return jsonify(error="This record already exists." if "UNIQUE" in msg else "This record is linked to other data and cannot be changed that way." if "FOREIGN" in msg else "Invalid or missing value: " + msg), 409
    if isinstance(e, (ValueError, KeyError, TypeError)):
        app.logger.warning("bad request", exc_info=e)
        return jsonify(error=str(e) if isinstance(e, ValueError) else f"Missing or invalid field: {e}"), 400
    app.logger.exception(e)
    return jsonify(error="Unexpected server error. The action was not completed."), 500

@app.before_request
def guard():
    if request.path.startswith("/api/"):
        if request.method != "GET" and request.headers.get("X-UEMS") != "1":
            abort(403, "Cross-site request blocked.")
        if ACCESS_CODE and not session.get("gate") and request.path not in ("/api/me", "/api/gate"):
            abort(401, "Enter the demonstration access code first.")

def current_user():
    if "user" not in g:
        g.user = None
        if session.get("uid"):
            u = one(conn(), "SELECT u.*, r.key role, r.name role_name FROM users u JOIN roles r ON r.id=u.role_id WHERE u.id=? AND u.active=1", (session["uid"],))
            if u:
                u.pop("password_hash")
                u["perms"] = {r["perm"] for r in q(conn(), "SELECT perm FROM permissions WHERE role_id=?", (u["role_id"],))}
                g.user = u
    return g.user

def need(*perms):
    """Require login and, when perms are given, at least one of them."""
    def deco(fn):
        @functools.wraps(fn)
        def wrapper(*a, **kw):
            u = current_user()
            if not u:
                raise ApiError("Please sign in.", 401)
            if perms and not u["perms"].intersection(perms):
                raise ApiError("Your role does not have permission for this action.", 403)
            return fn(*a, **kw)
        return wrapper
    return deco

def can(p):
    return p in current_user()["perms"]

def scope(alias="s"):
    """SQL restricting students to what the signed-in user may see."""
    u = current_user()
    if u["role"] == "student":
        return f"{alias}.id=?", [u["student_id"] or 0]
    if u["role"] == "hod":
        return f"{alias}.department_id=?", [u["department_id"] or 0]
    if u["role"] == "faculty":
        return f"{alias}.section_id IN (SELECT section_id FROM faculty_assignments WHERE user_id=?)", [u["id"]]
    if "students.view" in u["perms"]:
        return "1=1", []
    return "0=1", []

def visible_student(student_id):
    w, a = scope("s")
    s = one(conn(), f"SELECT s.* FROM students s WHERE s.id=? AND {w}", [student_id, *a])
    if not s:
        raise ApiError("Student not found or outside your access.", 404)
    return s

def log(action, module, ref="", old=None, new=None):
    audit(conn(), current_user()["username"] if current_user() else "anonymous", action, module, ref, old, new)

def body():
    return request.get_json(silent=True) or {}

def notify(c, user_ids, title, text, link=""):
    for u in set(user_ids):
        insert(c, "notifications", user_id=u, title=title, body=text, link=link, created_at=db.now())

def safe_cell(v):
    return "'" + v if isinstance(v, str) and v[:1] in ("=", "+", "-", "@") else v

def table_response(title, columns, rows, **extra):
    """One definition of a report -> JSON, Excel or PDF (?format=)."""
    fmt = request.args.get("format")
    uni = get_setting(conn(), "university")["name"]
    name = "".join(ch if ch.isalnum() else "_" for ch in title)[:60]
    if fmt == "xlsx":
        wb = openpyxl.Workbook()
        ws = wb.active
        ws.title = "Report"
        ws.append([uni]); ws.append([title + " (DEMO DATA)"]); ws.append([label for _, label in columns])
        for cell in ws[3]:
            cell.font = Font(bold=True, color="FFFFFF"); cell.fill = PatternFill("solid", fgColor="14284B")
        ws["A1"].font = Font(bold=True, size=14)
        for r in rows:
            ws.append([safe_cell(r.get(k)) for k, _ in columns])
        for i, (k, label) in enumerate(columns, 1):
            width = max([len(label)] + [len(str(r.get(k, ""))) for r in rows[:200]])
            ws.column_dimensions[openpyxl.utils.get_column_letter(i)].width = min(60, width + 3)
        ws.freeze_panes = "A4"
        buf = io.BytesIO(); wb.save(buf); buf.seek(0)
        return send_file(buf, as_attachment=True, download_name=name + ".xlsx", mimetype="application/vnd.openxmlformats-officedocument.spreadsheetml.sheet")
    if fmt == "pdf":
        buf = io.BytesIO()
        st = getSampleStyleSheet()
        cell = st["BodyText"].clone("cell", fontSize=7, leading=8.5)
        head = cell.clone("head", textColor=colors.white, fontName="Helvetica-Bold")
        page = landscape(A4)
        doc = SimpleDocTemplate(buf, pagesize=page, leftMargin=24, rightMargin=24, topMargin=24, bottomMargin=24)
        shown = rows[:2000]
        weights = [max(5, min(34, max([len(l)] + [len(str(r.get(k, ""))) for r in shown[:100]]))) for k, l in columns]
        widths = [w * (page[0] - 48) / sum(weights) for w in weights]
        data = [[Paragraph(escape(l), head) for _, l in columns]]
        data += [[Paragraph(escape("" if r.get(k) is None else str(r.get(k))), cell) for k, _ in columns] for r in shown]
        t = Table(data, colWidths=widths, repeatRows=1)
        t.setStyle(TableStyle([("BACKGROUND", (0, 0), (-1, 0), colors.HexColor("#14284B")), ("GRID", (0, 0), (-1, -1), .4, colors.HexColor("#C9D2E0")), ("VALIGN", (0, 0), (-1, -1), "TOP")]))
        note = f"DEMO DATA. Generated {db.now()}. {len(rows)} record(s)." + (" PDF limited to 2000 rows; use Excel for the full list." if len(rows) > 2000 else "")
        doc.build([Paragraph(escape(uni), st["Title"]), Paragraph(escape(title), st["Heading2"]), Paragraph(note, cell), Spacer(1, 8), t])
        buf.seek(0)
        return send_file(buf, as_attachment=True, download_name=name + ".pdf", mimetype="application/pdf")
    return jsonify(title=title, columns=columns, rows=rows, **extra)

# ------------------------------------------------------------------ authentication
def public_user():
    u = current_user()
    return {k: (sorted(v) if k == "perms" else v) for k, v in u.items()} if u else None

@app.get("/api/me")
def me():
    c = conn()
    gated = bool(ACCESS_CODE) and not session.get("gate")
    return jsonify(user=None if gated else public_user(), university=get_setting(c, "university"), academic_year=get_setting(c, "academic_year"), demo=DEMO_MODE, gate=gated)

_attempts = {}
def throttle():
    ip = request.remote_addr or "?"
    recent = [t for t in _attempts.get(ip, []) if time.time() - t < 300]
    if len(recent) >= 10:
        raise ApiError("Too many failed attempts. Try again in a few minutes.", 429)
    _attempts[ip] = recent
    return recent

@app.post("/api/gate")
def gate():
    recent = throttle()
    if not secrets.compare_digest(str(body().get("code", "")).encode(), ACCESS_CODE.encode()):
        recent.append(time.time())
        raise ApiError("Incorrect access code.", 401)
    session["gate"] = True
    return jsonify(ok=True)

def start_session(uid, how):
    gate_ok = session.get("gate")
    session.clear()
    session.permanent = True
    session["uid"], session["gate"] = uid, gate_ok
    g.pop("user", None)
    log(how, "Authentication", current_user()["username"])
    conn().commit()
    return jsonify(user=public_user())

@app.post("/api/login")
def login():
    recent = throttle()
    d = body()
    u = one(conn(), "SELECT * FROM users WHERE username=? AND active=1", (str(d.get("username", "")).strip().lower(),))
    if not u or not check_password_hash(u["password_hash"], str(d.get("password", ""))):
        recent.append(time.time())
        raise ApiError("Incorrect username or password.", 401)
    return start_session(u["id"], "Signed in")

DEMO_USERS = ["admin", "coe", "examcell", "hod.aiml", "faculty", "finance", "invigilator", "student"]

@app.get("/api/demo-accounts")
def demo_accounts():
    if not DEMO_MODE:
        return jsonify([])
    rows = q(conn(), f"SELECT u.username, u.full_name, r.name role FROM users u JOIN roles r ON r.id=u.role_id WHERE u.active=1 AND u.username IN ({','.join('?' * len(DEMO_USERS))})", DEMO_USERS)
    return jsonify(sorted(rows, key=lambda r: DEMO_USERS.index(r["username"])))

@app.post("/api/demo-login")
def demo_login():
    name = body().get("username")
    if not DEMO_MODE or name not in DEMO_USERS:
        raise ApiError("Demo sign-in is disabled.", 403)
    u = one(conn(), "SELECT id FROM users WHERE username=? AND active=1", (name,))
    if not u:
        raise ApiError("That demo account is inactive.", 403)
    return start_session(u["id"], "Demo sign-in")

@app.post("/api/logout")
def logout():
    gate_ok = session.get("gate")
    session.clear()
    session["gate"] = gate_ok
    return jsonify(ok=True)

@app.post("/api/password")
@need()
def password():
    d = body()
    u = one(conn(), "SELECT password_hash FROM users WHERE id=?", (current_user()["id"],))
    if current_user()["username"] in DEMO_USERS and DEMO_MODE:
        raise ApiError("Passwords of shared demo accounts are locked in demo mode.", 403)
    if not check_password_hash(u["password_hash"], d.get("current", "")):
        raise ApiError("Current password is incorrect.")
    if len(d.get("new", "")) < 8:
        raise ApiError("The new password needs at least 8 characters.")
    conn().execute("UPDATE users SET password_hash=? WHERE id=?", (generate_password_hash(d["new"]), current_user()["id"]))
    log("Password changed", "Authentication", current_user()["username"])
    conn().commit()
    return jsonify(ok=True)

@app.after_request
def headers(r):
    r.headers["X-Content-Type-Options"] = "nosniff"
    r.headers["X-Frame-Options"] = "DENY"
    if request.path.startswith("/api/"):
        r.headers["Cache-Control"] = "no-store"
    return r
