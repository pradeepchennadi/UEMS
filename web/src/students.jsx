import React, { useState, useEffect } from "react";
import { LuUpload, LuUserPlus, LuPencil, LuDownload, LuArrowRight, LuGraduationCap, LuPlus, LuUndo2 } from "react-icons/lu";
import { api, useApi, useApp, qs, go, download, DataTable, PageHead, Stats, Tabs, Modal, Form, Load, Badge, Empty, Notice, ErrorBox } from "./ui.jsx";

export function Schools() {
  const { user, meta } = useApp();
  const q = useApi("/schools-overview");
  const fees = user.perms.includes("fees.view");
  return <>
    <PageHead title="Student Management" sub="Choose a school, then narrow down by department, year and section.">
      <button className="btn" onClick={() => go("/students/all")}>All students & reports</button>
      {user.perms.some((p) => ["imports.manage", "students.edit"].includes(p)) && <button className="btn primary" onClick={() => go("/import")}><LuUpload /> Bulk import</button>}
    </PageHead>
    <Load q={q}>{(list) => <div className="cards">{list.map((s) => <button key={s.id} className="school" onClick={() => go("/students/school/" + s.id)}>
      <header><LuGraduationCap size={22} /><h3>{s.name}</h3></header>
      <dl><div><dt>Students</dt><dd>{s.total.toLocaleString("en-IN")}</dd></div><div><dt>Departments</dt><dd>{s.departments}</dd></div><div><dt>With arrears</dt><dd>{s.arrears}</dd></div><div><dt>Attendance short</dt><dd>{s.shortage}</dd></div>{fees && <div><dt>Fee defaulters</dt><dd>{s.defaulters}</dd></div>}</dl>
      <footer>Open school dashboard <LuArrowRight /></footer>
    </button>)}</div>}</Load>
  </>;
}

const METRICS = [["list", "Student List"], ["attendance", "Attendance", "attendance.view"], ["arrears", "Arrears", "marks.view"], ["internal", "Internal Marks", "marks.view"], ["fee", "Fee Details", "fees.view"], ["defaults", "Fee Defaults", "fees.view"], ["eligibility", "Examination Eligibility"], ["registration", "Examination Registration"], ["results", "Results", "marks.view"]];

function StudentReport({ filters, params }) {
  const { user, meta } = useApp();
  const [metric, setMetric] = useState(params.metric || "list"), [subject, setSubject] = useState(""), [status, setStatus] = useState(""), [student, setStudent] = useState("");
  const url = "/report/students" + qs({ ...filters, metric, subject_id: subject, status });
  const q = useApi(url);
  const every = useApi("/report/students" + qs({ ...filters, metric: "list" }));
  useEffect(() => { setSubject(""); setStatus(""); }, [metric]);
  useEffect(() => setSubject(""), [filters.department_id, filters.year_no]);
  const subjects = meta.subjects.filter((s) => (!filters.department_id || s.department_id === +filters.department_id) && (!filters.year_no || Math.ceil(s.semester / 2) <= +filters.year_no));
  const statuses = { attendance: ["Shortage", "Satisfactory"], eligibility: ["Eligible", "Conditional", "Ineligible"], fee: ["Paid", "Partially paid", "Pending", "Overdue"], defaults: ["Partially paid", "Pending", "Overdue"], registration: ["Registered", "Not registered"], results: ["Passed", "Has arrears"], arrears: ["Pending", "No arrears"], internal: ["Complete", "Pending"], list: ["Eligible", "Conditional", "Ineligible"] }[metric];
  const s = q.data?.summary || every.data?.summary;
  return <>
    {s && <Stats items={[["Total students", s.total], ["Attendance shortage", s.shortage, "warn"], ["With arrears", s.arrears, "warn"], ["Fee defaulters", s.defaulters, "bad"], ["Exam eligible", s.eligible, "ok"], ["Need attention", s.attention, "bad"]]} />}
    <div className="metric-row">{METRICS.filter((m) => !m[2] || user.perms.includes(m[2])).map(([k, l]) => <button key={k} className={"chip" + (k === metric ? " on" : "")} onClick={() => setMetric(k)}>{l}</button>)}</div>
    <div className="filters">
      {metric !== "list" && !["fee", "defaults", "eligibility"].includes(metric) && <label><span>Subject</span><select value={subject} onChange={(e) => setSubject(e.target.value)}><option value="">All subjects</option>{subjects.map((x) => <option key={x.id} value={x.id}>{x.code} – {x.name}</option>)}</select></label>}
      <label><span>Status</span><select value={status} onChange={(e) => setStatus(e.target.value)}><option value="">All</option>{statuses.map((x) => <option key={x}>{x}</option>)}</select></label>
      <label><span>Student</span><select value={student} onChange={(e) => setStudent(e.target.value)}><option value="">All students</option>{(every.data?.rows || []).slice(0, 600).map((x) => <option key={x.id} value={x.id}>{x.register_no} – {x.name}</option>)}</select></label>
    </div>
    <Load q={q}>{(d) => <><h2 className="report-title">{d.title}</h2>
      <DataTable key={metric} columns={d.columns} rows={student ? d.rows.filter((r) => r.id === +student) : d.rows} filterKey="none" exportUrl={student ? url + (url.includes("?") ? "&" : "?") + "student_id=" + student : url} onRow={(r) => go("/students/profile/" + r.id)} /></>}</Load>
  </>;
}

/** School dashboard (schoolId) or university-wide report (no schoolId). */
export function SchoolView({ schoolId, params }) {
  const { meta, user } = useApp();
  const [f, setF] = useState({ department_id: params.department || (user.role === "hod" ? user.department_id : ""), programme_id: "", year_no: "", section_id: "" });
  useEffect(() => { if (params.department) setF({ department_id: params.department, programme_id: "", year_no: "", section_id: "" }); }, [params.department]);
  const overview = useApi(schoolId ? "/schools-overview" : null);
  const school = meta.schools.find((s) => s.id === +schoolId);
  const info = overview.data?.find((s) => s.id === +schoolId);
  const depts = meta.departments.filter((d) => !schoolId || d.school_id === +schoolId).filter((d) => user.role !== "hod" || d.id === user.department_id);
  const progs = meta.programmes.filter((p) => p.department_id === +f.department_id);
  const sections = meta.sections.filter((s) => progs.some((p) => p.id === s.programme_id) && (!f.programme_id || s.programme_id === +f.programme_id) && (!f.year_no || s.year_no === +f.year_no));
  const dept = meta.departments.find((d) => d.id === +f.department_id);
  const name = (s) => (f.year_no ? "" : (meta.years.find((y) => y.year_no === s.year_no)?.label || s.year_no) + " – ") + s.name + (progs.length > 1 && !f.programme_id ? ` (${progs.find((p) => p.id === s.programme_id)?.code})` : "");
  if (schoolId && !school) return <ErrorBox error="School not found." />;
  return <>
    <PageHead title={school ? school.name : "All Students & Reports"} crumbs={[["Student Management", "/students"], [school ? school.code : "All students", null], ...(dept ? [[dept.name, null]] : [])]} />
    {info && !f.department_id && <Stats items={[["Departments", info.departments], ["Programmes", info.programmes], ["Academic batches", info.batches], ["Students", info.total], ["With arrears", info.arrears, "warn"], ["Attendance shortage", info.shortage, "warn"], ["Fee defaulters", info.defaulters, "bad"]]} />}
    <div className="card filters">
      <label><span>Department</span><select value={f.department_id} onChange={(e) => setF({ department_id: e.target.value, programme_id: "", year_no: "", section_id: "" })}><option value="">All departments</option>{depts.map((d) => <option key={d.id} value={d.id}>{d.name}</option>)}</select></label>
      <label><span>Programme</span><select value={f.programme_id} disabled={!f.department_id} onChange={(e) => setF({ ...f, programme_id: e.target.value, section_id: "" })}><option value="">All programmes</option>{progs.map((p) => <option key={p.id} value={p.id}>{p.name}</option>)}</select></label>
      <label><span>Academic year</span><select value={f.year_no} onChange={(e) => setF({ ...f, year_no: e.target.value, section_id: "" })}><option value="">All years</option>{meta.years.map((y) => <option key={y.id} value={y.year_no}>{y.label}</option>)}</select></label>
      <label><span>Section</span><select value={f.section_id} disabled={!f.department_id} onChange={(e) => setF({ ...f, section_id: e.target.value })}><option value="">All sections</option>{sections.map((s) => <option key={s.id} value={s.id}>{name(s)}</option>)}</select></label>
    </div>
    {dept && <p className="muted">Department of {dept.name} ({dept.code}) · Programme(s): {progs.map((p) => p.name).join(", ")}</p>}
    <StudentReport filters={{ school_id: schoolId, ...f }} params={params} />
    {user.perms.includes("approvals.submit") && <Approval />}
  </>;
}

function Approval() {
  const { toast } = useApp();
  const [open, setOpen] = useState(false);
  return <><button className="btn" onClick={() => setOpen(true)}>Submit approval / recommendation to Exam Cell</button>
    {open && <Modal title="HOD approval submission" onClose={() => setOpen(false)}><Form submit="Submit" fields={[["subject", "Subject", "select", [["Attendance condonation", "Attendance condonation"], ["Internal marks verified", "Internal marks verified"], ["Eligibility list reviewed", "Eligibility list reviewed"]]], ["note", "Note (include register numbers)", "textarea"]]}
      onSubmit={async (v) => { await api("/approvals", { method: "POST", body: v }); toast("Submitted to the examination cell"); setOpen(false); }} /></Modal>}</>;
}

export function StudentForm({ initial, onDone }) {
  const { meta, toast, user } = useApp();
  const opt = (list, label = "name") => list.map((x) => [x.id, x[label]]);
  return <Form initial={initial} fields={[
    ["register_no", "Register number *"], ["name", "Full name *"], ["gender", "Gender", "select", [["Female", "Female"], ["Male", "Male"], ["Other", "Other"]]], ["dob", "Date of birth", "date"], ["email", "Email", "email"], ["phone", "Phone"], ["guardian_name", "Guardian"], ["address", "Address"],
    ["department_id", "Department *", "select", opt(meta.departments)],
    ["programme_id", "Programme *", "select", (v) => opt(meta.programmes.filter((p) => p.department_id === +v.department_id))],
    ["year_no", "Year *", "select", meta.years.map((y) => [y.year_no, y.label])], ["semester", "Semester *", "number", null, { min: 1, max: 16 }],
    ["section_id", "Section *", "select", (v) => opt(meta.sections.filter((s) => s.programme_id === +v.programme_id && s.year_no === +v.year_no))],
    ["batch_id", "Admission batch", "select", opt(meta.batches)], ["status", "Academic status", "select", ["Active", "Graduated", "Discontinued", "On leave"].map((x) => [x, x])]]}
    onSubmit={async (v) => { const r = await api(initial.id ? "/students/" + initial.id : "/students", { method: initial.id ? "PUT" : "POST", body: v }); toast("Student record saved"); onDone(r.id); }} />;
}

export function Profile({ id, own }) {
  const { user, toast } = useApp();
  const q = useApi("/students/" + id);
  const [tab, setTab] = useState("overview"), [edit, setEdit] = useState(false), [pay, setPay] = useState(null), [reval, setReval] = useState(null), [up, setUp] = useState(false);
  return <Load q={q}>{(d) => {
    const s = d.student, m = d.summary;
    const tabs = [["overview", "Overview"], ["personal", "Personal Information"], ["academic", "Academic Information"], d.attendance && ["attendance", "Attendance"], d.internal && ["internal", "Internal Marks"], d.arrears && ["arrears", "Arrears"], d.obligations && ["fees", "Fee Details"], d.transactions && ["transactions", "Fee Transactions"], d.exams && ["exams", "Examination History"], ["eligibility", "Examination Eligibility"], d.results && ["results", "Results"], d.documents && ["documents", "Documents"]].filter(Boolean);
    const latestSem = d.results?.length ? Math.max(...d.results.map((r) => r.semester)) : null;
    const latest = d.results?.filter((r) => r.semester === latestSem && !r.superseded) || [];
    const info = (pairs) => <div className="card"><dl className="info">{pairs.map(([k, v]) => <div key={k}><dt>{k}</dt><dd>{v || "–"}</dd></div>)}</dl></div>;
    const sum = (k) => d.obligations.reduce((a, o) => a + o[k], 0);
    return <>
      <PageHead title={own ? "My Profile" : s.name} crumbs={own ? [] : [["Student Management", "/students"], [s.dept, null], [s.register_no, null]]}>
        {user.perms.includes("students.edit") && <button className="btn" onClick={() => setEdit(true)}><LuPencil /> Edit record</button>}
        {d.results?.length > 0 && <button className="btn" onClick={() => download(`/students/${id}/gradesheet`, toast)}><LuDownload /> Grade sheet</button>}
      </PageHead>
      <div className="card profile-head"><div className="avatar">{s.name.split(" ").slice(0, 2).map((w) => w[0]).join("")}</div>
        <div><h2>{s.name}</h2><p>{s.register_no} · {s.programme}</p><p className="muted">{s.department} · {s.year} · Section {s.section} · Batch {s.batch || "–"} · <Badge value={s.status} /> <span className="demo-tag">DEMO DATA</span></p></div></div>
      <Tabs tabs={tabs} value={tab} onChange={setTab} />
      {tab === "overview" && <Stats items={[["Attendance", m.attendance !== undefined && m.attendance !== null ? m.attendance + "%" : undefined], ["Active arrears", m.arrears], ["Internal assessment", m.internal_status], ["Fee outstanding", m.outstanding !== undefined ? "₹" + m.outstanding.toLocaleString("en-IN") : undefined], ["Eligibility", m.eligibility, m.eligibility === "Eligible" ? "ok" : "warn"], ["Latest result", d.results ? (latest.length ? `Sem ${latestSem}: ${latest.every((r) => r.status === "Pass") ? "All passed" : latest.filter((r) => r.status !== "Pass").length + " failed"}` : "None yet") : undefined]]} />}
      {tab === "personal" && (s.email === undefined ? <Notice>Contact and personal details are not visible to your role.</Notice> : info([["Gender", s.gender], ["Date of birth", s.dob], ["Email", s.email], ["Phone", s.phone], ["Guardian", s.guardian_name], ["Address", s.address]]))}
      {tab === "academic" && info([["Department", s.department], ["Programme", s.programme], ["Academic year", s.year], ["Semester", s.semester], ["Section", s.section], ["Admission batch", s.batch], ["Status", s.status]])}
      {tab === "attendance" && <DataTable rows={d.attendance} columns={[["code", "Code"], ["name", "Subject"], ["conducted", "Conducted"], ["attended", "Attended"], ["leave", "Approved leave"], ["percent", "Attendance %"], ["required", "Required %"], ["shortage", "Shortage %"], ["status", "Status"]]} />}
      {tab === "internal" && <DataTable rows={d.internal} columns={[["code", "Code"], ["name", "Subject"], ["components", "Components"], ["total", "Total"], ["max", "Maximum"], ["status", "Status"], ["faculty", "Faculty"]]} />}
      {tab === "arrears" && <DataTable rows={d.arrears} empty="No arrear history." columns={[["code", "Code"], ["name", "Subject"], ["semester", "Semester"], ["regulation", "Regulation"], ["attempts", "Attempts"], ["last_exam_date", "Last exam"], ["last_result", "Result"], ["status", "Status"]]} />}
      {tab === "fees" && <><Stats items={[["Total payable", "₹" + sum("amount").toLocaleString("en-IN")], ["Total paid", "₹" + sum("paid").toLocaleString("en-IN"), "ok"], ["Outstanding", "₹" + sum("outstanding").toLocaleString("en-IN"), "bad"]]} />
        <DataTable rows={d.obligations} columns={[["head", "Fee head"], ["academic_year", "Year"], ["amount", "Payable ₹"], ["paid", "Paid ₹"], ["outstanding", "Outstanding ₹"], ["due_date", "Due date"], ["status", "Status"]]}
          actions={user.perms.includes("fees.manage") ? (o) => o.outstanding > 0 && <button className="btn small" onClick={() => setPay(o)}><LuPlus /> Record payment</button> : null} /></>}
      {tab === "transactions" && <DataTable rows={d.transactions} empty="No transactions recorded." columns={[["reference", "Reference"], ["head", "Fee head"], ["amount", "Amount ₹"], ["paid_on", "Paid on"], ["mode", "Mode"], ["status", "Status"]]}
        actions={user.perms.includes("fees.manage") ? (t) => t.status === "Verified" && <button className="btn small" onClick={async () => { if (confirm("Reverse this transaction? The history is kept.")) { try { await api(`/transactions/${t.id}/reverse`, { method: "POST" }); toast("Transaction reversed"); q.reload(); } catch (e) { toast(e.message, "bad"); } } }}><LuUndo2 /> Reverse</button> : null} />}
      {tab === "exams" && <DataTable rows={d.exams} empty="No examination registrations." columns={[["session", "Examination"], ["code", "Code"], ["name", "Subject"], ["type", "Type"], ["date", "Date"], ["slot", "Session"], ["hall", "Hall"], ["seat", "Seat"], ["attendance", "Exam attendance"]]} />}
      {tab === "eligibility" && <><Notice tone={m.eligibility === "Eligible" ? "ok" : "warn"}>Overall: <b>{m.eligibility}</b>. {m.reasons}</Notice><DataTable rows={m.checks} filterKey="none" columns={[["label", "Check"], { key: "state", label: "Result", render: (r) => <Badge value={r.state} /> }, ["reason", "Reason"], ["authority", "Rule reference"]]} /></>}
      {tab === "results" && <DataTable rows={d.results} empty="No published results." filterKey="semester" columns={[["semester", "Sem"], ["code", "Code"], ["name", "Subject"], ["credits", "Credits"], ["attempt", "Attempt"], ["exam_date", "Date"], ["marks", "Marks"], ["grade", "Grade"], ["status", "Result"], { key: "revaluation", label: "Revaluation", render: (r) => r.superseded ? <span className="muted">Superseded</span> : <Badge value={r.revaluation} /> }]}
        actions={own ? (r) => !r.superseded && !["Requested", "Under review"].includes(r.revaluation) && r.marks !== null && <button className="btn small" onClick={() => setReval(r)}>Request revaluation</button> : null} />}
      {tab === "documents" && <>{user.perms.includes("students.edit") && <button className="btn" onClick={() => setUp(true)}><LuPlus /> Upload document</button>}
        <DataTable rows={d.documents} empty="No documents uploaded." columns={[["name", "Document"], ["kind", "Type"], ["uploaded_by", "Uploaded by"], ["uploaded_at", "Date"]]} actions={(x) => <button className="btn small" onClick={() => download("/documents/" + x.id, toast)}><LuDownload /> Download</button>} /></>}
      {edit && <Modal wide title="Edit student" onClose={() => setEdit(false)}><StudentForm initial={s} onDone={() => { setEdit(false); q.reload(); }} /></Modal>}
      {pay && <Modal title={"Record payment – " + pay.head} onClose={() => setPay(null)}><Form initial={{ amount: pay.outstanding, mode: "Online" }} fields={[["amount", "Amount (₹)", "number"], ["mode", "Mode", "select", ["Online", "UPI", "DD", "Cash"].map((x) => [x, x])], ["reference", "Transaction reference (optional)"], ["paid_on", "Paid on", "date"]]}
        onSubmit={async (v) => { await api("/transactions", { method: "POST", body: { ...v, obligation_id: pay.id } }); toast("Payment recorded"); setPay(null); q.reload(); }} /></Modal>}
      {reval && <Modal title={"Revaluation – " + reval.code} onClose={() => setReval(null)}><Form submit="Submit request" fields={[["reason", "Reason", "textarea"]]} onSubmit={async (v) => { await api("/revaluations", { method: "POST", body: { ...v, result_id: reval.id } }); toast("Revaluation requested"); setReval(null); q.reload(); }} /></Modal>}
      {up && <Modal title="Upload document" onClose={() => setUp(false)}><form onSubmit={async (e) => { e.preventDefault(); try { await api(`/students/${id}/documents`, { method: "POST", form: new FormData(e.target) }); toast("Uploaded"); setUp(false); q.reload(); } catch (x) { toast(x.message, "bad"); } }}>
        <div className="grid-form"><label><span>Name</span><input name="name" /></label><label><span>Type</span><input name="kind" defaultValue="Certificate" /></label><label className="span"><span>File</span><input type="file" name="file" required /></label></div><div className="form-actions"><button className="btn primary">Upload</button></div></form></Modal>}
    </>;
  }}</Load>;
}

export function ImportPage({ params }) {
  const { toast, user } = useApp();
  const types = useApi("/import/types");
  const exams = useApi(user.perms.includes("exams.view") ? "/exams" : null);
  const [type, setType] = useState(params.type || ""), [session, setSession] = useState(params.session || ""), [file, setFile] = useState(null), [preview, setPreview] = useState(null), [done, setDone] = useState(null), [error, setError] = useState(null), [busy, setBusy] = useState(false);
  const reset = () => { setPreview(null); setDone(null); setError(null); };
  const t = types.data?.find((x) => x.key === type);
  const upload = async () => {
    reset(); setBusy(true);
    const form = new FormData(); form.append("file", file); if (session) form.append("session_id", session);
    try { setPreview(await api(`/import/${type}/preview`, { method: "POST", form })); } catch (e) { setError(e.message); }
    setBusy(false);
  };
  const commit = async () => {
    if (!confirm(`Import ${preview.valid} valid row(s)? ${preview.invalid} row(s) with errors will be skipped.`)) return;
    setBusy(true);
    try { const r = await api("/import/commit", { method: "POST", body: { token: preview.token } }); setDone(r); setPreview(null); toast(`${r.imported} imported, ${r.failed} failed`); } catch (e) { setError(e.message); }
    setBusy(false);
  };
  return <>
    <PageHead title="Bulk Import" sub="Download a template, fill it, preview the validation, then confirm. Accepts .xlsx and .csv." />
    <Load q={types}>{(list) => <div className="card">
      <div className="filters">
        <label><span>1. Data type</span><select value={type} onChange={(e) => { setType(e.target.value); reset(); }}><option value="">Select…</option>{list.map((x) => <option key={x.key} value={x.key}>{x.label}</option>)}</select></label>
        {t?.needs_session && <label><span>Examination session</span><select value={session} onChange={(e) => { setSession(e.target.value); reset(); }}><option value="">Select…</option>{exams.data?.sessions.map((x) => <option key={x.id} value={x.id}>{x.name}</option>)}</select></label>}
        {t && <button className="btn" onClick={() => download("/import/template/" + type, toast)}><LuDownload /> Template</button>}
        {t && <label><span>2. File</span><input type="file" accept=".xlsx,.csv" onChange={(e) => { setFile(e.target.files[0]); reset(); }} /></label>}
        {t && <button className="btn primary" disabled={!file || busy || (t.needs_session && !session)} onClick={upload}><LuUpload /> {busy ? "Working…" : "Preview"}</button>}
      </div>
      {t && <p className="muted">Required columns: {t.required.join(", ")}</p>}
    </div>}</Load>
    {error && <ErrorBox error={error} />}
    {preview && <><Notice tone={preview.invalid ? "warn" : "ok"}>{preview.valid} valid row(s), {preview.invalid} with errors. Fix the file and preview again, or import only the valid rows.</Notice>
      <button className="btn primary" disabled={!preview.valid || busy} onClick={commit}>Confirm import of {preview.valid} row(s)</button>
      <DataTable rows={preview.rows.map((r) => ({ id: r.row, row: r.row, status: r.status, error: r.error, ...Object.fromEntries(preview.columns.map((c) => ["c_" + c, r.data[c]])) }))} columns={[["row", "Row"], ["status", "Status"], ["error", "Problem"], ...preview.columns.map((c) => ["c_" + c, c])]} /></>}
    {done && <><Notice tone={done.failed ? "warn" : "ok"}>Import finished: <b>{done.imported}</b> succeeded, <b>{done.failed}</b> failed.</Notice>{done.errors.length > 0 && <DataTable rows={done.errors} columns={[["row", "Row"], ["error", "Problem"]]} />}</>}
  </>;
}

export function AddStudent() {
  const [open, setOpen] = useState(false);
  return <><button className="btn primary" onClick={() => setOpen(true)}><LuUserPlus /> Add student</button>
    {open && <Modal wide title="Add student" onClose={() => setOpen(false)}><StudentForm initial={{ status: "Active" }} onDone={(id) => { setOpen(false); go("/students/profile/" + id); }} /></Modal>}</>;
}

export function Faculty() {
  const { toast } = useApp();
  const list = useApi("/faculty/assignments");
  const [aid, setAid] = useState(""), [mode, setMode] = useState("attendance"), [comp, setComp] = useState(""), [period, setPeriod] = useState(new Date().toISOString().slice(0, 7)), [conducted, setConducted] = useState(12), [values, setValues] = useState({});
  const roster = useApi(aid ? "/faculty/roster/" + aid : null);
  useEffect(() => { if (!aid && list.data?.length) setAid(String(list.data[0].id)); }, [list.data]);
  useEffect(() => {
    const d = roster.data; if (!d) return;
    const component = d.components.find((c) => String(c.id) === comp) || d.components[0];
    if (String(component?.id) !== comp) setComp(String(component?.id || ""));
    setValues(Object.fromEntries(d.students.map((s) => [s.id, mode === "marks" ? s.marks[component?.id] ?? "" : s.periods[period]?.[1] ?? ""])));
    if (mode === "attendance") { const p = d.students.find((s) => s.periods[period]); if (p) setConducted(p.periods[period][0]); }
  }, [roster.data, mode, comp, period]);
  const save = async () => {
    try {
      const filled = Object.fromEntries(Object.entries(values).filter(([, v]) => mode === "marks" || v !== ""));
      if (mode === "marks") await api("/faculty/marks", { method: "POST", body: { assignment_id: +aid, assessment_id: +comp, marks: filled } });
      else await api("/faculty/attendance", { method: "POST", body: { assignment_id: +aid, period, conducted, attended: filled } });
      toast("Saved"); roster.reload();
    } catch (e) { toast(e.message, "bad"); }
  };
  const component = roster.data?.components.find((c) => String(c.id) === comp);
  return <>
    <PageHead title="My Classes" sub="Enter attendance and internal marks for your assigned subjects and sections only." />
    <Load q={list}>{(rows) => !rows.length ? <Empty text="No subjects are assigned to you." /> : <>
      <div className="card filters">
        <label><span>Subject and section</span><select value={aid} onChange={(e) => setAid(e.target.value)}>{rows.map((r) => <option key={r.id} value={r.id}>{r.code} {r.subject} – Year {r.year_no} {r.section}</option>)}</select></label>
        {mode === "marks" ? <label><span>Assessment</span><select value={comp} onChange={(e) => setComp(e.target.value)}>{roster.data?.components.map((c) => <option key={c.id} value={c.id}>{c.name} (max {c.max_marks})</option>)}</select></label>
          : <><label><span>Month</span><input type="month" value={period} onChange={(e) => setPeriod(e.target.value)} /></label><label><span>Classes conducted</span><input type="number" min="0" value={conducted} onChange={(e) => setConducted(+e.target.value)} /></label></>}
      </div>
      <Tabs tabs={[["attendance", "Attendance"], ["marks", "Internal Marks"]]} value={mode} onChange={setMode} />
      <Load q={roster}>{(d) => <div className="card scroll"><table><thead><tr><th>Register No</th><th>Student</th><th>{mode === "marks" ? `Marks / ${component?.max_marks}` : `Attended / ${conducted}`}</th></tr></thead>
        <tbody>{d.students.map((s) => <tr key={s.id}><td><a href={"#/students/profile/" + s.id}>{s.register_no}</a></td><td>{s.name}</td><td><input className="num" aria-label={s.register_no} type="number" min="0" max={mode === "marks" ? component?.max_marks : conducted} value={values[s.id] ?? ""} onChange={(e) => setValues({ ...values, [s.id]: e.target.value })} /></td></tr>)}</tbody></table>
        <div className="form-actions"><button className="btn primary" onClick={save}>Save {mode === "marks" ? "marks" : "attendance"}</button></div></div>}</Load>
    </>}</Load>
  </>;
}
