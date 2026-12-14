import React, { useState, useEffect } from "react";
import { LuPlus, LuPencil, LuTrash2, LuDownload, LuRotateCcw } from "react-icons/lu";
import { api, useApi, useApp, go, qs, download, DataTable, PageHead, Stats, Tabs, Modal, Form, Load, Badge, Empty, Notice, Bars } from "./ui.jsx";

export function Dashboard() {
  const { user } = useApp();
  const q = useApi("/dashboard");
  return <>
    <PageHead title={`Welcome, ${user.full_name}`} sub={`${user.role_name} dashboard · all figures are computed from DEMO DATA`} />
    <Load q={q}>{(d) => <>
      <Stats items={d.cards.map((c) => [c.label, c.value, c.tone, c.link])} />
      <div className="two">{d.charts.map((c) => <Bars key={c.title} {...c} />)}</div>
      {d.upcoming.length > 0 && <><h2 className="report-title">{user.role === "invigilator" ? "Upcoming duties" : "Upcoming examinations"}</h2>
        <DataTable rows={d.upcoming} pageSize={10} columns={[["date", "Date"], ["slot", "Session"], ["code", user.role === "invigilator" ? "Hall" : "Code"], ["name", user.role === "invigilator" ? "Candidates" : "Subject"], ["session", "Examination"]]} /></>}
    </>}</Load>
  </>;
}

export function Analytics() {
  const { meta, user, toast } = useApp();
  const [f, setF] = useState({ school_id: "", department_id: "", programme_id: "", year_no: "", semester: "", session_id: "" });
  const exams = useApi(user.perms.includes("exams.view") ? "/exams" : null);
  const url = "/analytics" + qs(f);
  const q = useApi(url);
  const sel = (key, label, options, reset = {}) => <label><span>{label}</span><select value={f[key]} onChange={(e) => setF({ ...f, ...reset, [key]: e.target.value })}><option value="">All</option>{options.map(([v, t]) => <option key={v} value={v}>{t}</option>)}</select></label>;
  const rupees = (n) => "₹" + Math.round(n).toLocaleString("en-IN");
  return <>
    <PageHead title="Analytics & Reports">
      <button className="btn" onClick={() => download(url + (url.includes("?") ? "&" : "?") + "format=xlsx", toast)}><LuDownload /> Excel</button><button className="btn" onClick={() => download(url + (url.includes("?") ? "&" : "?") + "format=pdf", toast)}><LuDownload /> PDF</button></PageHead>
    <div className="card filters">
      {sel("school_id", "School", meta.schools.map((s) => [s.id, s.name]), { department_id: "", programme_id: "" })}
      {sel("department_id", "Department", meta.departments.filter((d) => !f.school_id || d.school_id === +f.school_id).map((d) => [d.id, d.name]), { programme_id: "" })}
      {sel("programme_id", "Programme", meta.programmes.filter((p) => !f.department_id || p.department_id === +f.department_id).map((p) => [p.id, p.name]))}
      {sel("year_no", "Academic year", meta.years.map((y) => [y.year_no, y.label]))}
      {sel("semester", "Semester", [1, 2, 3, 4, 5, 6, 7, 8].map((n) => [n, n]))}
      {sel("session_id", "Exam session", (exams.data?.sessions || []).map((s) => [s.id, s.name]))}
    </div>
    <Load q={q}>{(d) => <>
      <Stats items={[["Schools", d.counts.schools], ["Departments", d.counts.departments], ["Programmes", d.counts.programmes], ["Students", d.counts.students], ["Active batches", d.counts.batches], ["Exam sessions", d.counts.sessions], ["Registered candidates", d.counts.candidates]]} />
      {exams.data && <Stats items={[["Upcoming examinations", exams.data.stats.upcoming], ["Published timetables", exams.data.stats.published], ["Conflicts in drafts", exams.data.stats.conflicts, exams.data.stats.conflicts ? "bad" : "ok"]]} />}
      {d.finance && <><h2 className="report-title">Financial summary</h2><Stats items={[["Fee obligations", rupees(d.finance.payable)], ["Collected", rupees(d.finance.collected), "ok"], ["Outstanding", rupees(d.finance.outstanding), "warn"], ["Overdue", rupees(d.finance.overdue), "bad"]]} /></>}
      {["Academic", "Examination", "Financial"].map((g) => { const list = d.charts.filter((c) => c.group === g); return list.length > 0 && <section key={g}><h2 className="report-title">{g} analytics</h2><div className="two">{list.map((c) => <Bars key={c.title} title={c.title} data={c.data} />)}</div></section>; })}
      {d.finance && <DataTable rows={d.finance.departments} columns={[["dept", "Department"], ["payable", "Payable ₹"], ["collected", "Collected ₹"], ["outstanding", "Outstanding ₹"], ["defaulters", "Defaulters"]]} />}
    </>}</Load>
  </>;
}

export function Users() {
  const { meta, toast } = useApp();
  const [tab, setTab] = useState("users"), [edit, setEdit] = useState(null), [assign, setAssign] = useState(null);
  const users = useApi("/users"), roles = useApi("/roles");
  const toggle = async (r, p) => { try { await api("/roles/" + r.id, { method: "PUT", body: { perms: r.perms.includes(p) ? r.perms.filter((x) => x !== p) : [...r.perms, p] } }); toast("Permission updated"); roles.reload(); } catch (e) { toast(e.message, "bad"); } };
  return <>
    <PageHead title="User Management">{tab === "users" && <button className="btn primary" onClick={() => setEdit({ active: true })}><LuPlus /> New user</button>}</PageHead>
    <Tabs tabs={[["users", "Users"], ["roles", "Roles & Permissions"]]} value={tab} onChange={setTab} />
    {tab === "users" && <Load q={users}>{(rows) => <DataTable rows={rows.map((u) => ({ ...u, status: u.active ? "Active" : "Unavailable" }))} columns={[["username", "Username"], ["full_name", "Name"], ["role_name", "Role"], ["dept", "Dept"], ["register_no", "Register No"], ["status", "Status"]]}
      actions={(u) => <><button className="btn small" onClick={() => setEdit({ ...u, active: !!u.active })}><LuPencil /> Edit</button>{u.role === "faculty" && <button className="btn small" onClick={() => setAssign(u)}>Classes</button>}</>} />}</Load>}
    {tab === "roles" && <Load q={roles}>{(d) => <div className="card scroll"><p className="muted">Changes apply immediately and are enforced by the server. Super Administrator, Student and Invigilator are fixed.</p>
      <table><thead><tr><th>Permission</th>{d.roles.map((r) => <th key={r.id}>{r.name}</th>)}</tr></thead><tbody>{d.all.map((p) => <tr key={p}><td>{p}</td>{d.roles.map((r) => <td key={r.id}><input type="checkbox" aria-label={r.name + " " + p} disabled={["superadmin", "student", "invigilator"].includes(r.key) || ["users.manage", "self.view"].includes(p)} checked={r.perms.includes(p)} onChange={() => toggle(r, p)} /></td>)}</tr>)}</tbody></table></div>}</Load>}
    {edit && <Modal title={edit.id ? "Edit user" : "New user"} onClose={() => setEdit(null)}><Form initial={edit} fields={[["username", "Username"], ["full_name", "Full name"], ["role", "Role", "select", (roles.data?.roles || []).map((r) => [r.key, r.name])], ["department_id", "Department (HOD / Faculty)", "select", meta.departments.map((x) => [x.id, x.name])], ["register_no", "Register number (Student)"], ["password", edit.id ? "New password (optional)" : "Initial password", "password"], ["active", "Active", "check"]]}
      onSubmit={async (v) => { await api(edit.id ? "/users/" + edit.id : "/users", { method: edit.id ? "PUT" : "POST", body: v }); toast("User saved"); setEdit(null); users.reload(); }} /></Modal>}
    {assign && <Assignments user={assign} onClose={() => setAssign(null)} />}
  </>;
}

function Assignments({ user, onClose }) {
  const { meta, toast } = useApp();
  const q = useApi(`/users/${user.id}/assignments`);
  return <Modal wide title={"Classes of " + user.full_name} onClose={onClose}>
    <Form submit="Assign class" fields={[["subject_id", "Subject", "select", meta.subjects.filter((s) => s.department_id === user.department_id).map((s) => [s.id, s.code + " " + s.name])],
      ["section_id", "Section", "select", (v) => { const s = meta.subjects.find((x) => x.id === +v.subject_id); return s ? meta.sections.filter((x) => x.programme_id === s.programme_id && x.year_no === Math.ceil(s.semester / 2)).map((x) => [x.id, `Year ${x.year_no} ${x.name}`]) : []; }]]}
      onSubmit={async (v) => { await api(`/users/${user.id}/assignments`, { method: "POST", body: v }); toast("Assigned"); q.reload(); }} />
    <Load q={q}>{(rows) => <DataTable rows={rows} pageSize={10} columns={[["code", "Code"], ["name", "Subject"], ["year_no", "Year"], ["section", "Section"]]} actions={(r) => <button className="btn small" onClick={async () => { await api("/assignments/" + r.id, { method: "DELETE" }); q.reload(); }}>Remove</button>} />}</Load>
  </Modal>;
}

const ENTITIES = [["schools", "Schools"], ["departments", "Departments"], ["programmes", "Programmes"], ["regulations", "Regulations"], ["batches", "Admission Batches"], ["academic_years", "Academic Years"], ["sections", "Sections"], ["subjects", "Subjects & Credits"], ["assessments", "Assessment Components"], ["fee_structures", "Fee Structures"]];

export function EntityConfig({ entity }) {
  const { toast, confirmDo, refreshMeta, user } = useApp();
  const q = useApi("/config/" + entity);
  const [edit, setEdit] = useState(null);
  const canEdit = user.perms.includes("config.manage") || (entity === "fee_structures" && user.perms.includes("fees.manage"));
  const done = () => { setEdit(null); q.reload(); refreshMeta(); };
  return <Load q={q}>{(d) => <>
    {canEdit && <button className="btn primary" onClick={() => setEdit({})}><LuPlus /> Add</button>}
    <DataTable rows={d.rows} filterKey="none" columns={d.fields.map(([k, label, type]) => ({ key: k, label, render: type.startsWith("fk:") ? (r) => d.options[type].find((o) => o.id === r[k])?.label : undefined }))}
      actions={canEdit ? (r) => <><button className="btn small" onClick={() => setEdit(r)}><LuPencil /> Edit</button><button className="btn small" onClick={() => confirmDo("Delete this entry? Entries linked to records cannot be deleted.", async () => { try { await api(`/config/${entity}/${r.id}`, { method: "DELETE" }); toast("Deleted"); done(); } catch (e) { toast(e.message, "bad"); } })}><LuTrash2 /></button></> : null} />
    {edit && <Modal title={edit.id ? "Edit" : "Add"} onClose={() => setEdit(null)}><Form initial={edit.id ? edit : { active: 1 }} fields={d.fields.map(([k, label, type]) => type.startsWith("fk:") ? [k, label, "select", d.options[type].map((o) => [o.id, o.label])] : [k, label, type])}
      onSubmit={async (v) => { await api(`/config/${entity}${edit.id ? "/" + edit.id : ""}`, { method: edit.id ? "PUT" : "POST", body: v }); toast("Saved"); done(); }} /></Modal>}
  </>}</Load>;
}

export function Config({ tab = "university" }) {
  const { toast, refreshMeta, user, refreshMe } = useApp();
  const q = useApi("/settings");
  const manage = user.perms.includes("config.manage");
  const save = async (body) => { await api("/settings", { method: "PUT", body }); toast("Configuration saved"); q.reload(); refreshMeta(); refreshMe(); };
  const tabs = [["university", "University"], ["rules", "Eligibility Rules"], ["exam", "Examination Settings"], ...ENTITIES, ["halls", "Halls"], ["roles", "Roles"]];
  return <>
    <PageHead title="University Configuration" sub="Nothing about the structure is hard-coded; edit it here." />
    <Tabs tabs={tabs} value={tab} onChange={(k) => go(k === "halls" ? "/halls" : k === "roles" ? "/users" : "/config/" + k)} />
    {ENTITIES.some((e) => e[0] === tab) ? <EntityConfig key={tab} entity={tab} /> : <Load q={q}>{(s) => <>
      {!manage && <Notice>You can view these settings. Only the Super Administrator can change them.</Notice>}
      {tab === "university" && <div className="card"><Form initial={{ ...s.university, academic_year: s.academic_year }} fields={[["name", "University name"], ["short", "Short name"], ["city", "City"], ["academic_year", "Current academic year"]]}
        onSubmit={({ academic_year, ...u }) => save({ university: u, academic_year })} />
        {manage && <label><span>Replace logo (PNG or JPEG)</span><input type="file" accept="image/png,image/jpeg" onChange={async (e) => { const f = new FormData(); f.append("file", e.target.files[0]); try { await api("/settings/logo", { method: "POST", form: f }); toast("Logo updated"); refreshMe(); } catch (x) { toast(x.message, "bad"); } }} /></label>}</div>}
      {tab === "rules" && <RulesForm rules={s.rules} save={save} />}
      {tab === "exam" && <div className="card"><Form initial={{ types: s.exam_types.join("\n"), slots: s.slot_templates.map((x) => `${x.name},${x.start},${x.end}`).join("\n"), per: s.students_per_invigilator, instructions: s.ticket_instructions.join("\n") }}
        fields={[["types", "Examination types (one per line)", "textarea", null, { rows: 6 }], ["slots", "Default sessions: name,start,end (one per line)", "textarea"], ["per", "Candidates per invigilator", "number"], ["instructions", "Hall ticket instructions (one per line)", "textarea", null, { rows: 6 }]]}
        onSubmit={(v) => { const lines = (t) => t.split("\n").map((x) => x.trim()).filter(Boolean); return save({ exam_types: lines(v.types), slot_templates: lines(v.slots).map((l) => { const [name, start, end] = l.split(",").map((x) => x.trim()); if (!end) throw new Error("Each session line must be name,start,end"); return { name, start, end }; }), students_per_invigilator: v.per, ticket_instructions: lines(v.instructions) }); }} />
        <p className="muted">Preparation gaps, daily limits, holidays and durations are set per examination session. Subject durations are under Subjects.</p></div>}
    </>}</Load>}
  </>;
}

function RulesForm({ rules, save }) {
  const labels = { attendance: "Attendance", academic: "Academic requirement", fee: "Fee clearance", registration: "Examination registration" };
  const extra = { attendance: [["minimum", "Required %"], ["conditional_from", "Condonation from %"]], academic: [["min_internal_percent", "Minimum internal %"]], fee: [["overdue_limit", "Overdue allowed (₹)"]], registration: [] };
  return <>
    <Notice>A rule can block a student only when it is enabled, set to Block and has an authorising reference. Otherwise it only warns.</Notice>
    <div className="two">{Object.keys(labels).map((k) => <div className="card" key={k}><h3>{labels[k]}</h3>
      <Form initial={rules[k]} fields={[["enabled", "Enabled", "check"], ["mode", "Effect when not met", "select", [["warn", "Warn (conditional)"], ["block", "Block (ineligible)"]]], ...extra[k].map(([n, l]) => [n, l, "number"]), ...(k === "attendance" ? [["count_leave", "Count approved leave as present", "check"]] : []), ["authority", "Authorising rule reference"]]}
        onSubmit={(v) => save({ rules: { ...rules, [k]: v } })} /></div>)}</div>
  </>;
}

export function Audit() {
  const q = useApi("/audit");
  return <><PageHead title="Audit Logs" sub="Latest 3,000 sensitive actions." /><Load q={q}>{(d) => <DataTable rows={d.rows} columns={d.columns} exportUrl="/audit" filterKey="module" pageSize={25} />}</Load></>;
}

export function Settings() {
  const { user, toast, confirmDo, demo } = useApp();
  return <>
    <PageHead title="Settings" />
    <div className="two">
      <div className="card"><h3>My account</h3><dl className="info"><div><dt>Name</dt><dd>{user.full_name}</dd></div><div><dt>Username</dt><dd>{user.username}</dd></div><div><dt>Role</dt><dd>{user.role_name}</dd></div></dl>
        <Form submit="Change password" fields={[["current", "Current password", "password"], ["new", "New password (8+ characters)", "password"]]} onSubmit={async (v) => { await api("/password", { method: "POST", body: v }); toast("Password changed"); }} /></div>
      <div className="card"><h3>Notification channels</h3><dl className="info"><div><dt>In-app</dt><dd><Badge value="Active" /></dd></div><div><dt>Email</dt><dd><Badge value="Unavailable" /> No provider configured; nothing is emailed.</dd></div><div><dt>SMS</dt><dd><Badge value="Unavailable" /> No provider configured; nothing is texted.</dd></div></dl>
        {demo && user.perms.includes("settings.manage") && <><h3>Demonstration data</h3><p>Restore the original demo dataset. Every change made during a demo is discarded.</p>
          <button className="btn danger" onClick={() => confirmDo("Reset ALL data to the original demo dataset?", async () => { try { toast("Resetting, about 10 seconds…"); await api("/admin/reset", { method: "POST" }); location.hash = "/"; location.reload(); } catch (e) { toast(e.message, "bad"); } })}><LuRotateCcw /> Reset demo data</button></>}</div>
    </div>
  </>;
}
