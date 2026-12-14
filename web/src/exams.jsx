import React, { useState, useEffect } from "react";
import { LuPlus, LuPlay, LuUpload, LuTrash2, LuSend, LuCheck, LuMegaphone, LuGitBranch, LuTriangleAlert, LuEye, LuMove, LuUndo2 } from "react-icons/lu";
import { api, useApi, useApp, go, DataTable, PageHead, Stats, Tabs, Modal, Form, Load, Badge, Empty, Notice, qs } from "./ui.jsx";

const DAYS = ["Mon", "Tue", "Wed", "Thu", "Fri", "Sat", "Sun"];
const manager = (u) => u.perms.includes("exams.manage") || u.perms.includes("exams.approve");

export function Scheduler() {
  const { user } = useApp();
  const q = useApi("/exams");
  return <>
    <PageHead title={manager(user) ? "Examination Scheduler" : "Examination Schedules"} sub="Clash-free timetables for regular and arrear candidates together.">
      {user.perms.includes("exams.manage") && <button className="btn primary" onClick={() => go("/scheduler/new")}><LuPlus /> New examination session</button>}
    </PageHead>
    <Load q={q}>{({ stats: s, sessions }) => <>
      <Stats items={[["Active sessions", s.active], ["Upcoming examinations", s.upcoming], ["Subjects configured", s.subjects], ["Registrations", s.candidates], manager(user) && ["Pending schedules", s.pending, "warn"], manager(user) && ["Conflicts in drafts", s.conflicts, s.conflicts ? "bad" : "ok"], ["Published timetables", s.published, "ok"]]} />
      <DataTable rows={sessions} onRow={(r) => go("/scheduler/" + r.id)} columns={[["name", "Session"], ["exam_type", "Type"], ["start_date", "Start"], ["end_date", "End"], ["subjects", "Subjects"], ["registrations", "Registrations"], ["conflicts", "Conflicts"], ["status", "Status"]]} />
    </>}</Load>
  </>;
}

const list = (text) => String(text || "").split(/[\s,]+/).filter(Boolean);

export function SessionForm({ existing, onDone }) {
  const { meta, toast } = useApp();
  const plus = (n) => new Date(Date.now() + n * 864e5).toISOString().slice(0, 10);
  const x = existing;
  const initial = x ? { ...x, holidays: x.holidays.join(", "), restricted: x.restricted.join(", ") } : { exam_type: meta.exam_types[0], academic_year: meta.academic_year, start_date: plus(45), end_date: plus(66), weekdays: [0, 1, 2, 3, 4, 5], slots: meta.slots, duration_min: 180, max_per_day: 1, min_gap_days: 0, holidays: "", restricted: "", department_ids: [], load_semesters: [3, 5, 7], load_regular: true, load_arrear: true, semesters: "3,5,7" };
  const toggle = (v, set, key, val) => set({ ...v, [key]: v[key].includes(val) ? v[key].filter((i) => i !== val) : [...v[key], val] });
  return <Form initial={initial} submit={x ? "Save changes" : "Create session"} fields={[
    ["name", "Session name *", "text", null, { placeholder: "e.g. Nov–Dec Arrear Examination" }], ["academic_year", "Academic year"], ["exam_type", "Examination type", "select", meta.exam_types.map((t) => [t, t])], ["semesters", "Semester(s)"],
    ["regulation_id", "Applicable regulation", "select", meta.regulations.map((r) => [r.id, r.name])], ["start_date", "Start date", "date"], ["end_date", "End date", "date"], ["duration_min", "Duration (minutes)", "number"],
    ["max_per_day", "Max exams per student per day", "number", null, { min: 1 }], ["min_gap_days", "Minimum free days between a student's exams", "number", null, { min: 0 }],
    ["holidays", "Holidays (YYYY-MM-DD, comma separated)"], ["restricted", "Restricted dates (YYYY-MM-DD)"]]}
    onSubmit={async (v) => {
      const body = { ...v, holidays: list(v.holidays), restricted: list(v.restricted) };
      const r = await api(x ? "/exams/" + x.id : "/exams", { method: x ? "PUT" : "POST", body });
      toast(x ? "Session updated" : "Session created" + (r.added ? `: ${r.added.Regular} regular and ${r.added.Arrear} arrear registrations loaded` : "")); onDone(r.id);
    }}>{(v, set) => <>
      <fieldset><legend>Examination days</legend>{DAYS.map((d, i) => <label key={d} className="inline"><input type="checkbox" checked={v.weekdays.includes(i)} onChange={() => toggle(v, set, "weekdays", i)} /> {d}</label>)}</fieldset>
      <fieldset><legend>Daily sessions</legend>{v.slots.map((s, i) => <div key={i} className="filters">{[["name", "Name", "text"], ["start", "Start", "time"], ["end", "End", "time"]].map(([k, l, t]) => <label key={k}><span>{l}</span><input type={t} value={s[k]} onChange={(e) => set({ ...v, slots: v.slots.map((y, j) => j === i ? { ...y, [k]: e.target.value } : y) })} /></label>)}
        {v.slots.length > 1 && <button type="button" className="btn small" onClick={() => set({ ...v, slots: v.slots.filter((_, j) => j !== i) })}>Remove</button>}</div>)}
        <button type="button" className="btn small" onClick={() => set({ ...v, slots: [...v.slots, { name: "Evening", start: "17:00", end: "20:00" }] })}><LuPlus /> Add session</button></fieldset>
      {!x && <fieldset><legend>Load candidates from student records (you can also upload lists later)</legend>
        <div className="checks">{meta.departments.map((d) => <label key={d.id} className="inline"><input type="checkbox" checked={v.department_ids.includes(d.id)} onChange={() => toggle(v, set, "department_ids", d.id)} /> {d.code}</label>)}</div>
        <p>Regular semesters: {[1, 2, 3, 4, 5, 6, 7, 8].map((n) => <label key={n} className="inline"><input type="checkbox" checked={v.load_semesters.includes(n)} onChange={() => toggle(v, set, "load_semesters", n)} /> {n}</label>)}</p>
        <label className="inline"><input type="checkbox" checked={v.load_regular} onChange={(e) => set({ ...v, load_regular: e.target.checked })} /> Regular candidates</label>
        <label className="inline"><input type="checkbox" checked={v.load_arrear} onChange={(e) => set({ ...v, load_arrear: e.target.checked })} /> Arrear candidates</label></fieldset>}
    </>}</Form>;
}

export function NewSession() {
  return <><PageHead title="Create Examination Session" crumbs={[["Examination Scheduler", "/scheduler"], ["New session", null]]} /><div className="card"><SessionForm onDone={(id) => go("/scheduler/" + id)} /></div></>;
}

export function SessionPage({ id, params }) {
  const { user, meta, toast, confirmDo } = useApp();
  const q = useApi("/exams/" + id);
  const manage = user.perms.includes("exams.manage"), approve = user.perms.includes("exams.approve");
  const [tab, setTab] = useState(params.tab || "schedule"), [strategy, setStrategy] = useState("balanced"), [busy, setBusy] = useState(false), [vid, setVid] = useState(null), [edit, setEdit] = useState(false), [add, setAdd] = useState(false), [load, setLoad] = useState(false);
  useEffect(() => { const v = q.data?.versions; if (v?.length && !v.some((x) => x.id === vid)) setVid((v.find((x) => x.status === "published") || v[0]).id); }, [q.data]);
  const act = async (fn, message) => { setBusy(true); try { const r = await fn(); toast(typeof message === "function" ? message(r) : message); q.reload(); setBusy(false); return r; } catch (e) { toast(e.message, "bad"); setBusy(false); } };
  return <Load q={q}>{(d) => {
    const x = d.session, locked = ["approved", "published", "completed"].includes(x.status), g = d.graph;
    const version = d.versions.find((v) => v.id === vid);
    const generate = () => act(async () => { const r = await api(`/exams/${id}/generate`, { method: "POST", body: { strategy } }); setVid(r.id); return r; }, (r) => r.stats.violations ? `Draft created with ${r.stats.violations} violation(s). Open Conflict Analysis.` : "Conflict-free timetable generated and validated");
    const step = (action, label) => confirmDo(`${label} version ${version.version_no}?`, () => act(async () => { const r = await api(`/versions/${vid}/action`, { method: "POST", body: { action } }); if (r.id) setVid(r.id); return r; }, (r) => action === "publish" ? `Published. ${r.sessions_needing_halls.length} session(s) need hall allocation.` : `${label} done`));
    return <>
      <PageHead title={x.name} sub={`${x.exam_type} · ${x.start_date} to ${x.end_date} · max ${x.max_per_day}/day · ${x.min_gap_days} free day(s) minimum`} crumbs={[["Examination Scheduler", "/scheduler"], [x.name, null]]}>
        <Badge value={x.status} />
        {manage && !locked && <><button className="btn" onClick={() => setEdit(true)}>Edit session</button><button className="btn" onClick={() => confirmDo("Delete this session and its drafts?", () => act(async () => { await api("/exams/" + id, { method: "DELETE" }); go("/scheduler"); }, "Session deleted"))}><LuTrash2 /> Delete</button></>}
      </PageHead>
      {manager(user) && <Tabs tabs={[["schedule", "Timetable & Workflow"], ["subjects", `Subjects (${d.subjects.length})`], ["validation", "Candidates & Conflict Graph"], ["constraints", "Special Constraints"], ["compare", `Compare Drafts (${d.versions.length})`]]} value={tab} onChange={setTab} />}
      {tab === "schedule" && <>
        {manage && x.status !== "completed" && <div className="card filters">
          <label><span>Optimisation goal</span><select value={strategy} onChange={(e) => setStrategy(e.target.value)}>{Object.entries(d.strategies).map(([k, v]) => <option key={k} value={k}>{v}</option>)}</select></label>
          <button className="btn primary" disabled={busy} onClick={generate}><LuPlay /> {busy ? "Scheduling…" : "Generate timetable"}</button>
          <p className="muted">Student clashes, holidays, daily limit, preparation gap, duration and seat capacity are hard rules. The goal only ranks the valid options.</p></div>}
        {!d.versions.length ? <Empty text="No timetable yet. Add subjects and candidates, then generate." /> : <>
          {d.versions.length > 1 && <div className="metric-row">{d.versions.map((v) => <button key={v.id} className={"chip" + (v.id === vid ? " on" : "")} onClick={() => setVid(v.id)}>Version {v.version_no} · {v.status}{v.stats.violations ? ` · ${v.stats.violations} conflicts` : ""}</button>)}</div>}
          {version && <>
            {version.stats.notes.map((n) => <Notice key={n} tone="bad">{n}</Notice>)}
            {manager(user) && <div className="card workflow">
              <div className="steps">{["draft", "submitted", "approved", "published"].map((s) => <span key={s} className={version.status === s ? "on" : ""}>{s}</span>)}</div>
              <span className="grow" />
              {version.stats.violations > 0 && <button className="btn danger" onClick={() => go(`/scheduler/${id}/conflicts/${vid}`)}><LuTriangleAlert /> Conflict analysis ({version.stats.violations})</button>}
              {version.stats.violations === 0 && <button className="btn" onClick={() => go(`/scheduler/${id}/conflicts/${vid}`)}><LuEye /> Validation report</button>}
              {manage && version.status === "draft" && x.status !== "completed" && <button className="btn primary" disabled={busy || version.stats.violations > 0} onClick={() => step("submit", "Submit")}><LuSend /> Submit for approval</button>}
              {approve && version.status === "submitted" && <button className="btn primary" onClick={() => step("approve", "Approve")}><LuCheck /> Approve</button>}
              {approve && ["submitted", "approved"].includes(version.status) && <button className="btn" onClick={() => step("reject", "Return to draft")}><LuUndo2 /> Return</button>}
              {approve && version.status === "approved" && <><button className="btn" onClick={() => go("/halls/allocation?version=" + vid)}>Allocate halls</button><button className="btn primary" onClick={() => step("publish", "Publish")}><LuMegaphone /> Publish</button></>}
              {manage && ["approved", "published"].includes(version.status) && x.status !== "completed" && <button className="btn" onClick={() => step("revise", "Create a revision of")}><LuGitBranch /> Revise</button>}
              {version.status === "published" && x.status !== "completed" && <button className="btn" onClick={() => go("/halls/allocation?version=" + vid)}>Hall allocation</button>}
            </div>}
            <Timetable vid={vid} session={x} editable={manage && ["draft", "submitted"].includes(version.status)} onChange={q.reload} />
            {manager(user) && <details className="card"><summary>Change history of version {version.version_no}</summary><ul>{version.history.map((h, i) => <li key={i}>{h.at} · {h.by} · {h.what}</li>)}</ul></details>}
          </>}
        </>}
      </>}
      {tab === "subjects" && <>
        {manage && !locked && <div className="toolbar"><button className="btn primary" onClick={() => setAdd(true)}><LuPlus /> Add subject</button><button className="btn" onClick={() => setLoad(true)}>Load from records</button>
          <button className="btn" onClick={() => go(`/import?type=regular_candidates&session=${id}`)}><LuUpload /> Upload regular candidates</button><button className="btn" onClick={() => go(`/import?type=arrear_candidates&session=${id}`)}><LuUpload /> Upload arrear candidates</button></div>}
        <DataTable rows={d.subjects} columns={[["code", "Code"], ["name", "Subject"], ["dept", "Dept"], ["programme", "Programme"], ["semester", "Sem"], ["duration_min", "Minutes"], ["regular", "Regular"], ["arrear", "Arrear"], ["candidates", "Candidates"]]}
          actions={manage && !locked ? (r) => <button className="btn small" onClick={() => confirmDo(`Remove ${r.code} and its ${r.candidates} candidate(s)?`, () => act(() => api(`/exams/${id}/subjects/${r.id}`, { method: "DELETE" }), "Subject removed"))}><LuTrash2 /> Remove</button> : null} />
      </>}
      {tab === "validation" && g && <>
        <Stats items={[["Subjects (graph nodes)", g.subjects], ["Candidates", g.students], ["Clash pairs (edges)", g.conflict_edges], ["Exam days available", g.days], ["Date-session periods", g.periods], ["Usable seats", g.capacity], ["Ineligible students", g.ineligible, g.ineligible ? "warn" : "ok"]]} />
        {g.issues.length ? g.issues.slice(0, 20).map((i) => <Notice key={i} tone="warn">{i}</Notice>) : <Notice tone="ok">All register numbers and candidate records are valid.</Notice>}
        <h2 className="report-title">Strongest clash pairs: these subjects can never share a session</h2>
        <DataTable rows={g.top} columns={[["a", "Subject A"], ["b", "Subject B"], ["shared", "Shared students"]]} />
        <p className="muted">Ineligible students stay in the clash graph (so a later condonation cannot create a clash) but receive no seat or hall ticket.</p>
        <button className="btn" onClick={() => go("/ops/registrations?session=" + id)}>View all registrations</button>
      </>}
      {tab === "constraints" && <>
        {manage && !locked && <div className="card"><Form submit="Add constraint" fields={[["exam_subject_id", "Subject", "select", d.subjects.map((s) => [s.id, s.code + " " + s.name])], ["kind", "Rule", "select", [["fixed", "Must be held on"], ["exclude", "Must not be held on"]]], ["exam_date", "Date", "date"], ["slot", "Session", "select", x.slots.map((s) => [s.name, s.name])]]}
          onSubmit={async (v) => { await api(`/exams/${id}/constraints`, { method: "POST", body: v }); toast("Constraint added. Regenerate to apply it."); q.reload(); }} /></div>}
        <DataTable rows={d.constraints} empty="No special constraints." columns={[["code", "Subject"], ["kind", "Rule"], ["exam_date", "Date"], ["slot", "Session"]]} actions={manage && !locked ? (r) => <button className="btn small" onClick={() => act(() => api("/constraints/" + r.id, { method: "DELETE" }), "Constraint removed")}>Remove</button> : null} />
      </>}
      {tab === "compare" && <DataTable rows={d.versions.map((v) => ({ id: v.id, version: v.version_no, goal: d.strategies[v.strategy], status: v.status, ...v.stats, balance: Object.entries(v.stats.per_slot).map(([k, n]) => `${k} ${n}`).join(" / ") }))}
        columns={[["version", "Version"], ["goal", "Goal"], ["days", "Exam days"], ["sessions", "Sessions"], ["average_gap", "Avg free days"], ["back_to_back", "Back-to-back"], ["utilisation", "Seat use %"], ["balance", "Balance"], ["violations", "Unresolved"], ["quality", "Quality /100"], ["status", "Status"]]}
        empty="Generate two or more drafts to compare." actions={(r) => <button className="btn small" onClick={() => { setVid(r.id); setTab("schedule"); }}>Open</button>} />}
      {edit && <Modal wide title="Edit session" onClose={() => setEdit(false)}><SessionForm existing={x} onDone={() => { setEdit(false); q.reload(); }} /></Modal>}
      {add && <Modal title="Add subject" onClose={() => setAdd(false)}><Form submit="Add" fields={[["subject_id", "Subject", "select", meta.subjects.filter((s) => !d.subjects.some((e) => e.subject_id === s.id)).map((s) => [s.id, s.code + " – " + s.name])], ["duration_min", "Duration (blank = subject default)", "number"]]}
        onSubmit={async (v) => { await api(`/exams/${id}/subjects`, { method: "POST", body: v }); toast("Subject added. Upload or load its candidates."); setAdd(false); q.reload(); }} /></Modal>}
      {load && <Modal title="Load candidates from student records" onClose={() => setLoad(false)}><Form submit="Load" initial={{ department_id: "", semester: 5, regular: true, arrear: true }} fields={[["department_id", "Department", "select", meta.departments.map((x) => [x.id, x.name])], ["semester", "Regular semester", "number"], ["regular", "Regular candidates", "check"], ["arrear", "Arrear candidates", "check"]]}
        onSubmit={async (v) => { const r = await api(`/exams/${id}/autoload`, { method: "POST", body: { department_ids: [v.department_id], semesters: [v.semester], regular: v.regular, arrear: v.arrear } }); toast(`Added ${r.Regular} regular, ${r.Arrear} arrear`); setLoad(false); q.reload(); }} /></Modal>}
    </>;
  }}</Load>;
}

function Timetable({ vid, session, editable, onChange }) {
  const { toast } = useApp();
  const q = useApi("/versions/" + vid);
  const [view, setView] = useState("table"), [group, setGroup] = useState(""), [move, setMove] = useState(null), [reg, setReg] = useState(""), [lookup, setLookup] = useState("");
  const st = useApi(lookup ? `/versions/${vid}/student${qs({ register_no: lookup })}` : null);
  useEffect(() => setGroup(""), [view]);
  return <Load q={q}>{(d) => {
    const key = { department: "dept", semester: "semester", subject: "code" }[view];
    const options = key ? [...new Set(d.rows.map((r) => r[key]))].sort((a, b) => String(a).localeCompare(String(b), undefined, { numeric: true })) : [];
    const rows = key && group ? d.rows.filter((r) => String(r[key]) === group) : d.rows;
    const dates = [...new Set(d.rows.map((r) => r.date))];
    const s = d.version.stats;
    const actions = editable ? (r) => <button className="btn small" onClick={() => setMove(r)}><LuMove /> Move</button> : null;
    return <>
      <Stats items={[["Exam days", s.days], ["Sessions used", s.sessions], ["Avg free days", s.average_gap], ["Seat utilisation", s.utilisation + "%"], ["Violations", s.violations, s.violations ? "bad" : "ok"], ["Quality score", s.quality + "/100"]]} />
      <Tabs tabs={[["table", "Table"], ["calendar", "Calendar"], ["department", "Department-wise"], ["semester", "Semester-wise"], ["subject", "Subject-wise"], ["student", "Student-specific"]]} value={view} onChange={setView} />
      {view === "calendar" && <div className="calendar">{dates.map((date) => <div className="card day" key={date}><h4>{new Date(date + "T00:00").toLocaleDateString("en-IN", { weekday: "short", day: "numeric", month: "short" })}</h4>
        {session.slots.map((slot) => <div key={slot.name}><span className="muted">{slot.name} {slot.start}</span>{d.rows.filter((r) => r.date === date && r.slot === slot.name).map((r) => <button key={r.code} className={"exam" + (r.status === "Conflict" ? " conflict" : "")} title={r.name} onClick={() => editable && setMove(r)}><b>{r.code}</b> {r.name}<small>{r.candidates} candidates</small></button>)}</div>)}</div>)}</div>}
      {key && <div className="metric-row"><button className={"chip" + (!group ? " on" : "")} onClick={() => setGroup("")}>All</button>{options.map((o) => <button key={o} className={"chip" + (String(o) === group ? " on" : "")} onClick={() => setGroup(String(o))}>{view === "semester" ? "Semester " + o : o}</button>)}</div>}
      {(view === "table" || key) && <DataTable rows={rows} columns={d.columns} exportUrl={"/versions/" + vid} actions={actions} />}
      {view === "student" && <div className="card"><form className="filters" onSubmit={(e) => { e.preventDefault(); setLookup(reg); }}><label><span>Register number</span><input value={reg} onChange={(e) => setReg(e.target.value)} placeholder="e.g. DEMO24AIML001" /></label><button className="btn primary">Show timetable</button></form>
        {lookup && <Load q={st}>{(t) => <><h3>{t.student.register_no} – {t.student.name}</h3><DataTable rows={t.rows} columns={t.columns} exportUrl={`/versions/${vid}/student${qs({ register_no: lookup })}`} empty="No papers in this timetable." /></>}</Load>}</div>}
      {move && <Modal title={`Move ${move.code} – ${move.name}`} onClose={() => setMove(null)}><Form submit="Move and validate" initial={{ date: move.date, slot: move.slot }} fields={[["date", "Date", "date"], ["slot", "Session", "select", session.slots.map((x) => [x.name, x.name])]]}
        onSubmit={async (v) => { const r = await api(`/versions/${vid}/entry`, { method: "PUT", body: { ...v, exam_subject_id: move.exam_subject_id } }); toast(r.problems.length ? "Moved, but conflicts exist: " + r.problems[0] : "Moved. No conflicts.", r.problems.length ? "bad" : "ok"); setMove(null); q.reload(); onChange(); }} /></Modal>}
    </>;
  }}</Load>;
}

export function Conflicts({ id, vid }) {
  const { user, toast } = useApp();
  const q = useApi(`/versions/${vid}/conflicts`);
  const move = async (c, suggestion) => {
    const [date, ...slot] = suggestion.split(" ");
    try { await api(`/versions/${vid}/entry`, { method: "PUT", body: { exam_subject_id: c.move, date, slot: slot.join(" ") } }); toast(`${c.move_code} moved to ${suggestion}`); q.reload(); } catch (e) { toast(e.message, "bad"); }
  };
  return <>
    <PageHead title="Conflict Analysis" crumbs={[["Examination Scheduler", "/scheduler"], ["Session", "/scheduler/" + id], ["Conflicts", null]]} />
    <Load q={q}>{(d) => <>
      {d.notes.map((n) => <Notice key={n} tone="bad">{n}</Notice>)}
      {!d.conflicts.length ? <Notice tone="ok">Independent validation passed: no student has overlapping examinations, and no holiday, daily-limit, preparation-gap, duration or capacity rule is broken.</Notice> :
        <><Notice tone="bad">{d.conflicts.length} hard-constraint violation(s) in version {d.version.version_no}. A student cannot sit two papers in overlapping time, so each shared-student pair below must be in different sessions. This version cannot be submitted until all are resolved.</Notice>
          {d.conflicts.map((c, i) => <div className="card conflict-card" key={i}>
            <header><Badge value="Conflict" /> <b>{c.type}</b> <span className="muted">{c.date} {c.slot}</span></header>
            <div className="pair"><div><span className="muted">Subject A</span><b>{c.subject_a}</b></div><div><span className="muted">Subject B</span><b>{c.subject_b}</b></div></div>
            <p>{c.explanation}</p>
            {c.student_count > 0 && <details><summary>{c.student_count} affected student(s)</summary><div className="regs">{c.students.map((s) => <span key={s.register_no} title={s.name}>{s.register_no} <small>{s.type}{s.other ? " + " + s.other : ""}</small></span>)}</div></details>}
            {c.move && <div className="metric-row"><span>Conflict-free alternatives for {c.move_code}:</span>{c.suggestions.length ? c.suggestions.map((s) => <button key={s} className="chip" disabled={!user.perms.includes("exams.manage") || !["draft", "submitted"].includes(d.version.status)} onClick={() => move(c, s)}>{s}</button>) : <span className="muted">none free: extend the dates or add a session</span>}</div>}
          </div>)}</>}
    </>}</Load>
  </>;
}
