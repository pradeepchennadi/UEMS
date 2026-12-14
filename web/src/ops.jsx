import React, { useState, useEffect } from "react";
import { LuDownload, LuTicket, LuBellRing, LuWandSparkles, LuPlus, LuSave, LuMegaphone, LuUpload, LuShieldCheck, LuArmchair } from "react-icons/lu";
import { api, useApi, useApp, go, qs, download, DataTable, PageHead, Stats, Tabs, Modal, Form, Load, Badge, Empty, Notice } from "./ui.jsx";
import { SeatCards } from "./halls.jsx";

export const OPS = [["registrations", "Registration", ["ops.manage"]], ["eligibility", "Eligibility", ["ops.manage"]], ["tickets", "Hall Tickets", ["ops.manage"]], ["seating", "Seating", ["halls.manage"]], ["invigilators", "Invigilators", ["ops.manage"]], ["duties", "Duty Schedule", ["invigilation.view"]],
  ["attendance", "Exam Attendance", ["invigilation.view"]], ["malpractice", "Malpractice", ["ops.manage", "attendance.exam"]], ["results", "Results", ["results.manage"]], ["revaluation", "Revaluation", ["results.manage"]], ["reports", "Exam Reports", ["ops.manage"]]];

function SessionPick({ value, onChange, publishedOnly }) {
  const q = useApi("/exams");
  const rows = (q.data?.sessions || []).filter((s) => !publishedOnly || s.published_version_id);
  useEffect(() => { if (!value && rows.length) onChange(String((rows.find((s) => s.status === "published") || rows[0]).id)); }, [q.data]);
  return <label><span>Examination session</span><select value={value} onChange={(e) => onChange(e.target.value)}>{rows.map((s) => <option key={s.id} value={s.id}>{s.name}</option>)}</select></label>;
}

function Remote({ url, ...rest }) {
  const q = useApi(url);
  return <Load q={q}>{(d) => <DataTable rows={d.rows} columns={d.columns} exportUrl={url} {...rest} />}</Load>;
}

export function Operations({ tab, params }) {
  const { user } = useApp();
  const tabs = OPS.filter((t) => t[2].some((p) => user.perms.includes(p)));
  const at = tabs.some((t) => t[0] === tab) ? tab : tabs[0]?.[0];
  const Page = { registrations: Registrations, eligibility: Eligibility, tickets: Tickets, invigilators: Invigilators, duties: Duties, attendance: ExamAttendance, malpractice: () => <Remote url="/malpractice" empty="No malpractice has been reported." />, results: Results, revaluation: Revaluation, reports: Reports }[at];
  return <>
    <PageHead title="Examination Operations" crumbs={[["Examination Operations", null], [tabs.find((t) => t[0] === at)?.[1], null]]} />
    <Tabs tabs={tabs.map((t) => [t[0], t[1]])} value={at} onChange={(k) => go(k === "seating" ? "/halls/allocation" : "/ops/" + k)} />
    {Page && <Page params={params} />}
  </>;
}

function Registrations({ params }) {
  const { toast, confirmDo } = useApp();
  const [s, setS] = useState(params.session || ""), [stamp, setStamp] = useState(0);
  const url = s ? "/ops/registrations" + qs({ session_id: s, _: stamp }) : null;
  const q = useApi(url);
  return <>
    <div className="card filters"><SessionPick value={s} onChange={setS} /><button className="btn" onClick={() => go(`/import?type=registrations&session=${s}`)}><LuUpload /> Upload registrations</button></div>
    <Load q={q}>{(d) => <DataTable rows={d.rows} columns={d.columns} exportUrl={url} onRow={(r) => go("/students/profile/" + r.student_id)}
      actions={(r) => !["approved", "published", "completed"].includes(r.status) && <button className="btn small" onClick={() => confirmDo(`Remove ${r.register_no} from ${r.code}?`, async () => { try { await api("/ops/registrations/" + r.id, { method: "DELETE" }); toast("Registration removed"); setStamp(stamp + 1); } catch (e) { toast(e.message, "bad"); } })}>Remove</button>} />}</Load>
  </>;
}

function Eligibility() {
  const [s, setS] = useState("");
  const url = s ? "/ops/eligibility" + qs({ session_id: s }) : null;
  const q = useApi(url);
  return <><div className="card filters"><SessionPick value={s} onChange={setS} /><button className="btn" onClick={() => go("/config/rules")}>Eligibility rules</button></div>
    <Load q={q}>{(d) => <><Stats items={["Eligible", "Conditional", "Ineligible"].map((k, i) => [k, d.rows.filter((r) => r.status === k).length, ["ok", "warn", "bad"][i]])} />
      <DataTable rows={d.rows} columns={d.columns} exportUrl={url} onRow={(r) => go("/students/profile/" + r.student_id)} /></>}</Load></>;
}

function Tickets() {
  const { toast, confirmDo } = useApp();
  const [s, setS] = useState(""), [stamp, setStamp] = useState(0), [code, setCode] = useState(""), [found, setFound] = useState(null);
  const q = useApi(s ? "/tickets" + qs({ session_id: s, _: stamp }) : null);
  const issue = () => confirmDo("Issue hall tickets for all eligible, seated candidates?", async () => { try { const r = await api("/ops/tickets", { method: "POST", body: { session_id: +s } }); toast(`${r.issued} issued, ${r.withheld_ineligible} withheld (ineligible), ${r.awaiting_seats} waiting for seats`); setStamp(stamp + 1); } catch (e) { toast(e.message, "bad"); } });
  return <>
    <div className="card filters"><SessionPick value={s} onChange={setS} publishedOnly /><button className="btn primary" onClick={issue}><LuTicket /> Generate hall tickets</button>
      <button className="btn" onClick={async () => { try { const r = await api("/notifications/remind", { method: "POST" }); toast(`In-app reminder sent to ${r.sent} account(s)`); } catch (e) { toast(e.message, "bad"); } }}><LuBellRing /> Send exam reminders</button></div>
    <form className="card filters" onSubmit={async (e) => { e.preventDefault(); try { setFound(await api("/tickets/verify" + qs({ code }))); } catch (x) { setFound({ error: x.message }); } }}><label><span>Verify a hall ticket reference</span><input value={code} onChange={(e) => setCode(e.target.value)} placeholder="UEMS-XXXXXXXXXXXX" /></label><button className="btn"><LuShieldCheck /> Verify</button>
      {found && (found.error ? <Notice tone="bad">{found.error}</Notice> : <Notice tone={found.status === "Issued" ? "ok" : "bad"}>{found.register_no} {found.name} · {found.session} · {found.status}</Notice>)}</form>
    <Load q={q}>{(rows) => <DataTable rows={rows} empty="No hall tickets yet. Allocate seats, then generate." columns={[["register_no", "Register No"], ["student", "Student"], ["code", "Verification"], ["issued_at", "Issued"], ["status", "Status"]]}
      actions={(r) => r.status === "Issued" && <button className="btn small" onClick={() => download(`/tickets/${r.id}/pdf`, toast)}><LuDownload /> PDF</button>} />}</Load>
  </>;
}

function Invigilators({ params }) {
  const { user, meta, toast } = useApp();
  const [stamp, setStamp] = useState(0), [edit, setEdit] = useState(null), [vid, setVid] = useState(params.version || ""), [alloc, setAlloc] = useState(""), [person, setPerson] = useState("");
  const staff = useApi("/invigilators" + qs({ _: stamp }));
  const al = useApi("/allocations" + qs({ version_id: vid, _: stamp }));
  const current = al.data?.version_id;
  const halls = (al.data?.slots || []).flatMap((s) => s.halls.map((h) => ({ ...h, label: `${s.date} ${s.slot} · ${h.code} (${h.student_count}) · ${h.invigilators || "none"}` })));
  const post = async (body, msg) => { try { const r = await api("/duties", { method: "POST", body }); toast(body.auto ? `${r.assigned} duties assigned, ${r.unfilled} unfilled` : msg); setStamp(stamp + 1); } catch (e) { toast(e.message, "bad"); } };
  return <>
    <div className="card filters">
      <label><span>Timetable</span><select value={current || ""} onChange={(e) => { setVid(e.target.value); setAlloc(""); }}>{al.data?.versions.map((v) => <option key={v.id} value={v.id}>{v.name} v{v.version_no}</option>)}</select></label>
      <button className="btn primary" disabled={!current} onClick={() => post({ auto: true, version_id: current })}><LuWandSparkles /> Auto-assign</button>
      <label><span>Hall and session</span><select value={alloc} onChange={(e) => setAlloc(e.target.value)}><option value="">Select…</option>{halls.map((h) => <option key={h.id} value={h.id}>{h.label}</option>)}</select></label>
      <label><span>Staff member</span><select value={person} onChange={(e) => setPerson(e.target.value)}><option value="">Select…</option>{staff.data?.staff.filter((s) => s.available).map((s) => <option key={s.id} value={s.id}>{s.name} ({s.duties} duties)</option>)}</select></label>
      <button className="btn" disabled={!alloc || !person} onClick={() => post({ allocation_id: +alloc, invigilator_id: +person }, "Invigilator assigned")}>Assign</button>
    </div>
    <h2 className="report-title">Faculty and staff</h2>
    <button className="btn" onClick={() => setEdit({ available: true })}><LuPlus /> Add staff</button>
    <Load q={staff}>{(d) => <DataTable rows={d.staff.map((s) => ({ ...s, status: s.available ? "Available" : "Unavailable" }))} pageSize={10} columns={[["staff_no", "Staff No"], ["name", "Name"], ["dept", "Dept"], ["duties", "Duties"], ["status", "Status"]]} actions={(r) => <button className="btn small" onClick={() => setEdit({ ...r, available: !!r.available })}>Edit</button>} />}</Load>
    {edit && <Modal title="Staff record" onClose={() => setEdit(null)}><Form initial={edit} fields={[["staff_no", "Staff number"], ["name", "Name"], ["department_id", "Department", "select", meta.departments.map((x) => [x.id, x.name])], ["available", "Available for duty", "check"]]}
      onSubmit={async (v) => { await api(edit.id ? "/invigilators/" + edit.id : "/invigilators", { method: edit.id ? "PUT" : "POST", body: v }); toast("Saved"); setEdit(null); setStamp(stamp + 1); }} /></Modal>}
  </>;
}

export function Duties() {
  const { user, toast, confirmDo } = useApp();
  const [stamp, setStamp] = useState(0), [day, setDay] = useState("");
  const url = "/duties" + qs({ _: stamp });
  const q = useApi(url);
  return <Load q={q}>{(d) => <>
    <div className="card filters"><label><span>Daily schedule</span><select value={day} onChange={(e) => setDay(e.target.value)}><option value="">All dates</option>{[...new Set(d.rows.map((r) => r.date))].map((x) => <option key={x}>{x}</option>)}</select></label></div>
    <DataTable rows={day ? d.rows.filter((r) => r.date === day) : d.rows} columns={d.columns} exportUrl={url} empty="No duties assigned."
      actions={(r) => <><button className="btn small" onClick={() => go("/ops/attendance?allocation=" + r.allocation_id)}>Candidates</button>
        <button className="btn small" onClick={() => go(`/halls/${r.hall_id}${qs({ version: r.version_id, date: r.date, slot: r.slot })}`)}><LuArmchair /> Seat map</button>
        {user.perms.includes("ops.manage") && <button className="btn small" onClick={() => confirmDo(`Remove ${r.invigilator} from this duty?`, async () => { await api("/duties/" + r.id, { method: "DELETE" }); toast("Duty removed"); setStamp(stamp + 1); })}>Remove</button>}</>} />
  </>}</Load>;
}

function ExamAttendance({ params }) {
  const { user, toast } = useApp();
  const duties = useApi("/duties");
  const [aid, setAid] = useState(params.allocation || ""), [marks, setMarks] = useState({}), [remarks, setRemarks] = useState({}), [stamp, setStamp] = useState(0);
  const halls = [...new Map((duties.data?.rows || []).map((r) => [r.allocation_id, r])).values()];
  useEffect(() => { if (!aid && halls.length) setAid(String(halls[0].allocation_id)); }, [duties.data]);
  const url = aid ? `/attendance/${aid}` + qs({ _: stamp }) : null;
  const q = useApi(url);
  useEffect(() => { setMarks({}); setRemarks({}); }, [aid]);
  const canMark = user.perms.includes("attendance.exam") || user.perms.includes("ops.manage");
  const save = async () => {
    try {
      await api("/attendance/" + aid, { method: "POST", body: { marks: q.data.rows.filter((r) => marks[r.student_id]).map((r) => ({ student_id: r.student_id, exam_subject_id: r.exam_subject_id, status: marks[r.student_id], remarks: remarks[r.student_id] || "" })) } });
      toast("Attendance recorded"); setMarks({}); setStamp(stamp + 1);
    } catch (e) { toast(e.message, "bad"); }
  };
  return <>
    <div className="card filters"><label><span>Hall and session</span><select value={aid} onChange={(e) => setAid(e.target.value)}>{halls.map((r) => <option key={r.allocation_id} value={r.allocation_id}>{r.date} {r.slot} · {r.hall}</option>)}</select></label>
      {aid && <><button className="btn" onClick={() => download(`/attendance/${aid}?format=pdf`, toast)}><LuDownload /> Attendance sheet PDF</button><button className="btn" onClick={() => download(`/attendance/${aid}?format=xlsx`, toast)}><LuDownload /> Excel</button></>}</div>
    {!aid ? <Empty text="No assigned halls." /> : <Load q={q}>{(d) => <div className="card">
      <div className="toolbar"><button className="btn" onClick={() => setMarks(Object.fromEntries(d.rows.filter((r) => r.status === "Not marked").map((r) => [r.student_id, "Present"])))}>Mark all unmarked present</button><span className="grow" />
        {canMark && <button className="btn primary" disabled={!Object.values(marks).some(Boolean)} onClick={save}><LuSave /> Save attendance</button>}</div>
      <div className="scroll"><table><thead><tr><th>Seat</th><th>Register No</th><th>Student</th><th>Subject</th><th>Recorded</th><th>Mark</th><th>Remarks</th></tr></thead><tbody>
        {d.rows.map((r) => <tr key={r.student_id}><td>{r.seat}</td><td>{r.register_no}</td><td>{r.student}</td><td>{r.code}</td><td><Badge value={r.status} />{r.marked_at && <small className="muted"> {r.marked_at}</small>}</td>
          <td><select aria-label={"Mark " + r.register_no} value={marks[r.student_id] || ""} onChange={(e) => setMarks({ ...marks, [r.student_id]: e.target.value })}><option value="">–</option>{["Present", "Absent", "Late entry", "Malpractice"].map((x) => <option key={x}>{x}</option>)}</select></td>
          <td>{marks[r.student_id] === "Malpractice" ? <input placeholder="Required" value={remarks[r.student_id] || ""} onChange={(e) => setRemarks({ ...remarks, [r.student_id]: e.target.value })} /> : r.remarks}</td></tr>)}
      </tbody></table></div></div>}</Load>}
  </>;
}

function Results() {
  const { toast, confirmDo } = useApp();
  const [s, setS] = useState(""), [stamp, setStamp] = useState(0);
  const url = "/results/summary" + qs({ _: stamp });
  return <>
    <div className="card filters"><SessionPick value={s} onChange={setS} publishedOnly />
      <button className="btn" onClick={() => go(`/import?type=results&session=${s}`)}><LuUpload /> Upload results</button>
      <button className="btn primary" onClick={() => confirmDo("Publish all draft results of this session? Arrear records will be updated.", async () => { try { const r = await api("/results/publish", { method: "POST", body: { session_id: +s } }); toast(`${r.published} results published`); setStamp(stamp + 1); } catch (e) { toast(e.message, "bad"); } })}><LuMegaphone /> Publish results</button></div>
    <p className="muted">Grade sheets are downloaded from each student's profile. Pass mark: 50.</p>
    <Remote url={url} empty="No results uploaded for any session yet." />
  </>;
}

function Revaluation() {
  const { user, toast } = useApp();
  const [stamp, setStamp] = useState(0), [edit, setEdit] = useState(null);
  const url = "/revaluations" + qs({ _: stamp });
  const q = useApi(url);
  return <><Load q={q}>{(d) => <DataTable rows={d.rows} columns={d.columns} exportUrl={url} actions={(r) => ["Requested", "Under review"].includes(r.status) && <button className="btn small" onClick={() => setEdit(r)}>Update</button>} />}</Load>
    {edit && <Modal title={`Revaluation ${edit.register_no} ${edit.code}`} onClose={() => setEdit(null)}><Form initial={{ status: "Under review", new_marks: edit.old_marks }} fields={[["status", "Decision", "select", ["Under review", "No change", "Revised"].map((x) => [x, x])], ["new_marks", "Revised marks (when Revised)", "number"]]}
      onSubmit={async (v) => { await api("/revaluations/" + edit.id, { method: "PUT", body: v }); toast("Updated"); setEdit(null); setStamp(stamp + 1); }} /></Modal>}</>;
}

function Reports() {
  const { toast } = useApp();
  const [s, setS] = useState("");
  const al = useApi("/allocations");
  const items = [["Registrations", "/ops/registrations?session_id=" + s], ["Eligibility verification", "/ops/eligibility?session_id=" + s], ["Result summary", "/results/summary?"], ["Invigilation duties", "/duties?"], ["Malpractice records", "/malpractice?"], ["Revaluation requests", "/revaluations?"],
    al.data?.version_id && ["Seating (current timetable)", "/seating/report?version_id=" + al.data.version_id]].filter(Boolean);
  return <><div className="card filters"><SessionPick value={s} onChange={setS} /></div>
    <div className="cards">{items.map(([label, url]) => <div className="card" key={label}><h3>{label}</h3><div className="toolbar"><button className="btn" onClick={() => download(url + "&format=xlsx", toast)}><LuDownload /> Excel</button><button className="btn" onClick={() => download(url + "&format=pdf", toast)}><LuDownload /> PDF</button></div></div>)}</div></>;
}

export function MyTimetable() {
  const { user } = useApp();
  const q = useApi("/students/" + user.student_id);
  const seat = useApi(q.data ? "/seating/lookup" + qs({ register_no: q.data.student.register_no }) : null);
  return <>
    <PageHead title="My Examination Timetable" sub="Published timetables, registrations and seat allocation." />
    <Load q={q}>{(d) => <><DataTable rows={d.exams} empty="No published examinations." columns={[["date", "Date"], ["slot", "Session"], ["code", "Code"], ["name", "Subject"], ["type", "Type"], ["hall", "Hall"], ["seat", "Seat"], ["session", "Examination"]]} />
      <h2 className="report-title">My hall and seat</h2><Load q={seat}>{(rows) => rows.length ? <SeatCards rows={rows} /> : <Empty text="Seats have not been allocated yet." />}</Load></>}</Load>
  </>;
}

export function MyTickets() {
  const { toast } = useApp();
  const q = useApi("/tickets");
  return <>
    <PageHead title="My Hall Ticket" />
    <Load q={q}>{(rows) => !rows.length ? <Notice>No hall ticket is available. It is issued after the timetable is published, seats are allocated and you are eligible. Check the Eligibility tab on your profile.</Notice> :
      <div className="cards">{rows.map((t) => <div className="card" key={t.id}><h3>{t.session}</h3><p className="muted">Reference {t.code}</p><button className="btn primary" onClick={() => download(`/tickets/${t.id}/pdf`, toast)}><LuDownload /> Download hall ticket</button></div>)}</div>}</Load>
  </>;
}
