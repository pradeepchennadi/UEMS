import React, { useState, useEffect } from "react";
import { LuPlus, LuMinus, LuSave, LuArmchair, LuWandSparkles, LuPrinter, LuTrash2, LuSearch, LuMapPin, LuPencil } from "react-icons/lu";
import { api, useApi, useApp, go, qs, download, DataTable, PageHead, Stats, Tabs, Modal, Form, Load, Badge, Empty, Notice } from "./ui.jsx";

const HallNav = ({ at }) => {
  const { user } = useApp();
  return <Tabs value={at} onChange={(k) => go(k)} tabs={[user.perms.includes("halls.view") && ["/halls", "Halls"], user.perms.includes("halls.view") && ["/halls/allocation", "Seating Allocation"], ["/halls/lookup", "Student Seat Lookup"]].filter(Boolean)} />;
};

const hallFields = [["code", "Hall ID *"], ["name", "Hall name *"], ["building", "Building / block"], ["floor", "Floor"], ["location", "Location"], ["available", "Available for examinations", "check"], ["restrictions", "Special restrictions"], ["notes", "Notes", "textarea"]];

export function Halls() {
  const { user, toast } = useApp();
  const q = useApi("/halls");
  const [add, setAdd] = useState(false);
  const manage = user.perms.includes("halls.manage");
  return <>
    <PageHead title="Hall Plan Generator" sub="Register classrooms, design seating visually and allocate every candidate a seat.">{manage && <button className="btn primary" onClick={() => setAdd(true)}><LuPlus /> Add new hall</button>}</PageHead>
    <HallNav at="/halls" />
    <Load q={q}>{({ halls, stats: s, bookings }) => <>
      <Stats items={[["Total halls", s.total], ["Available", s.available, "ok"], ["Unavailable", s.unavailable, "bad"], ["Physical seats", s.capacity], [s.next ? "Allocated (" + s.next + ")" : "Allocated seats", s.allocated], ["Free usable seats", s.free], ["Upcoming hall bookings", s.bookings]]} />
      <DataTable rows={halls.map((h) => ({ ...h, status: h.available ? "Available" : "Unavailable" }))} onRow={(h) => go("/halls/" + h.id)} columns={[["code", "Hall ID"], ["name", "Name"], ["building", "Building"], ["floor", "Floor"], ["rows", "Rows"], ["benches_per_row", "Benches/row"], ["seats_per_bench", "Seats/bench"], ["physical", "Physical seats"], ["usable", "Usable"], ["status", "Status"]]} />
      <h2 className="report-title">Upcoming hall bookings</h2>
      <DataTable rows={bookings} empty="No upcoming bookings." pageSize={10} columns={[["date", "Date"], ["slot", "Session"], ["hall", "Hall"], ["students", "Students"], ["session", "Examination"], ["status", "Status"]]} />
    </>}</Load>
    {add && <Modal wide title="Add new hall" onClose={() => setAdd(false)}><Form submit="Create hall and open layout" initial={{ rows: 6, benches_per_row: 5, seats_per_bench: 2, available: true }}
      fields={[...hallFields.slice(0, 5), ["rows", "Number of rows", "number", null, { min: 1, max: 40 }], ["benches_per_row", "Benches per row", "number", null, { min: 1, max: 20 }], ["seats_per_bench", "Seats per bench", "number", null, { min: 1, max: 6 }], ...hallFields.slice(5)]}
      onSubmit={async (v) => { const r = await api("/halls", { method: "POST", body: v }); toast(`Hall created with ${r.capacity} seats`); go("/halls/" + r.id); }}>
      {(v) => <Notice tone="ok">Total capacity = {v.rows || 0} rows × {v.benches_per_row || 0} benches × {v.seats_per_bench || 0} seats = <b>{(v.rows || 0) * (v.benches_per_row || 0) * (v.seats_per_bench || 0)}</b></Notice>}</Form></Modal>}
  </>;
}

export const Legend = () => <div className="legend">{[["available", "Available"], ["occupied", "Occupied"], ["selected", "Selected"], ["blocked", "Blocked / unavailable"], ["reserved", "Reserved"], ["accessible", "Accessible ♿"]].map(([k, l]) => <span key={k}><i className={"seat " + k} /> {l}</span>)}</div>;

export function Room({ rows, aisles, spb, seatClass, seatTitle, onSeat, onBench, seatLabel }) {
  return <div className="room"><div className="board">FRONT · BLACKBOARD</div><div className="room-scroll">
    {rows.map((n, r) => <div className="seat-row" key={r}><span className="row-label">R{r + 1}</span>
      {Array.from({ length: n }, (_, b) => <React.Fragment key={b}>
        <div className="bench">
          <button type="button" className="bench-label" title={onBench ? `Select bench ${b + 1} of row ${r + 1}` : ""} disabled={!onBench} onClick={() => onBench(r + 1, b + 1)}>B{b + 1}</button>
          <div>{Array.from({ length: spb }, (_, s) => { const key = `${r + 1}-${b + 1}-${s + 1}`; return <button type="button" key={s} className={"seat " + seatClass(key)} title={seatTitle(key)} aria-label={seatTitle(key)} onClick={() => onSeat?.(key)}>{seatLabel?.(key) ?? s + 1}</button>; })}</div>
        </div>
        {aisles.includes(b + 1) && <span className="aisle" />}
      </React.Fragment>)}
    </div>)}
  </div></div>;
}

export function HallPage({ id, params }) {
  const { user, toast, confirmDo } = useApp();
  const occupancy = params.version ? qs({ version_id: params.version, date: params.date, slot: params.slot }) : "";
  const q = useApi(`/halls/${id}${occupancy}`);
  const manage = user.perms.includes("halls.manage") && !occupancy;
  const [layout, setLayout] = useState(null), [states, setStates] = useState({}), [picked, setPicked] = useState([]), [dirty, setDirty] = useState(false), [edit, setEdit] = useState(false), [info, setInfo] = useState(null);
  useEffect(() => {
    if (!q.data) return;
    setLayout(q.data.layout); setDirty(false); setPicked([]);
    setStates(Object.fromEntries(q.data.seats.map((s) => [`${s.row_no}-${s.bench_no}-${s.seat_no}`, s.state])));
  }, [q.data]);
  return <Load q={q}>{(d) => {
    if (!layout) return null;
    const occ = Object.fromEntries(d.seats.filter((s) => s.occupant).map((s) => [`${s.row_no}-${s.bench_no}-${s.seat_no}`, s.occupant]));
    const change = (patch) => { setLayout({ ...layout, ...patch }); setDirty(true); setPicked([]); };
    const spb = layout.seats_per_bench, keys = layout.rows.flatMap((n, r) => Array.from({ length: n }, (_, b) => Array.from({ length: spb }, (_, s) => `${r + 1}-${b + 1}-${s + 1}`)).flat());
    const count = (st) => keys.filter((k) => (states[k] || "available") === st).length;
    const toggle = (k) => { if (!manage) return setInfo(occ[k] ? { k, ...occ[k] } : null); setPicked(picked.includes(k) ? picked.filter((x) => x !== k) : [...picked, k]); };
    const bench = (r, b) => { const ks = Array.from({ length: spb }, (_, s) => `${r}-${b}-${s + 1}`); setPicked(ks.every((k) => picked.includes(k)) ? picked.filter((k) => !ks.includes(k)) : [...new Set([...picked, ...ks])]); };
    const mark = (st) => { setStates({ ...states, ...Object.fromEntries(picked.map((k) => [k, st])) }); setPicked([]); setDirty(true); };
    const maxB = Math.max(...layout.rows);
    const save = async () => { try { await api(`/halls/${id}/layout`, { method: "PUT", body: { rows: layout.rows, aisles: layout.aisles, seats_per_bench: spb, states: Object.fromEntries(keys.filter((k) => states[k] && states[k] !== "available").map((k) => [k, states[k]])) } }); toast("Layout saved"); q.reload(); } catch (e) { toast(e.message, "bad"); } };
    return <>
      <PageHead title={`${d.hall.name} (${d.hall.code})`} sub={`${[d.hall.building, d.hall.floor && d.hall.floor + " floor"].filter(Boolean).join(" · ")}${occupancy ? ` · Seating on ${params.date} ${params.slot}` : ""}`} crumbs={[["Hall Plan Generator", user.perms.includes("halls.view") ? "/halls" : "/ops/duties"], [d.hall.code, null]]}>
        <Badge value={d.hall.available ? "Available" : "Unavailable"} />
        {manage && <><button className="btn" onClick={() => setEdit(true)}><LuPencil /> Edit details</button><button className="btn" onClick={() => confirmDo("Delete this hall?", async () => { try { await api("/halls/" + id, { method: "DELETE" }); toast("Hall deleted"); go("/halls"); } catch (e) { toast(e.message, "bad"); } })}><LuTrash2 /> Delete</button></>}
      </PageHead>
      {d.hall.notes && <p className="muted">{d.hall.notes}</p>}
      <Stats items={[["Physical seats", keys.length], ["Usable seats", count("available") + count("accessible"), "ok"], ["Blocked", count("blocked")], ["Reserved", count("reserved"), "warn"], ["Accessible", count("accessible")], occupancy && ["Occupied", Object.keys(occ).length, "bad"]]} />
      {manage && <div className="card filters">
        <label><span>Rows ({layout.rows.length})</span><div className="stepper"><button className="btn small" aria-label="Remove row" disabled={layout.rows.length <= 1} onClick={() => change({ rows: layout.rows.slice(0, -1) })}><LuMinus /></button><button className="btn small" aria-label="Add row" disabled={layout.rows.length >= 40} onClick={() => change({ rows: [...layout.rows, maxB] })}><LuPlus /></button></div></label>
        <label><span>Benches per row</span><div className="stepper"><button className="btn small" aria-label="Remove bench column" disabled={maxB <= 1} onClick={() => change({ rows: layout.rows.map((n) => Math.max(1, n - 1)) })}><LuMinus /></button><button className="btn small" aria-label="Add bench column" disabled={maxB >= 20} onClick={() => change({ rows: layout.rows.map((n) => Math.min(20, n + 1)) })}><LuPlus /></button></div></label>
        <label><span>Seats per bench</span><select value={spb} onChange={(e) => change({ seats_per_bench: +e.target.value })}>{[1, 2, 3, 4].map((n) => <option key={n}>{n}</option>)}</select></label>
        <label><span>Aisle after bench (e.g. 2,4)</span><input value={layout.aisles.join(",")} onChange={(e) => change({ aisles: e.target.value.split(",").map((x) => parseInt(x)).filter((x) => x > 0) })} /></label>
        <details><summary>Benches in each row</summary><div className="row-benches">{layout.rows.map((n, i) => <label key={i}><span>R{i + 1}</span><input type="number" min="1" max="20" value={n} onChange={(e) => change({ rows: layout.rows.map((x, j) => j === i ? Math.max(1, Math.min(20, +e.target.value || 1)) : x) })} /></label>)}</div></details>
        <span className="grow" /><button className="btn primary" disabled={!dirty} onClick={save}><LuSave /> Save layout</button>
      </div>}
      {manage && <div className="selection-bar"><span>{picked.length ? `${picked.length} seat(s) selected` : "Click seats, or a bench number, to select them."}</span>
        {picked.length > 0 && <>{[["blocked", "Block"], ["reserved", "Reserve"], ["accessible", "Make accessible"], ["available", "Make available"]].map(([k, l]) => <button key={k} className="btn small" onClick={() => mark(k)}>{l}</button>)}<button className="btn small" onClick={() => setPicked([])}>Clear selection</button></>}</div>}
      <Legend />
      <Room rows={layout.rows} aisles={layout.aisles} spb={spb} onSeat={toggle} onBench={manage ? bench : null}
        seatClass={(k) => picked.includes(k) || info?.k === k ? "selected" : occ[k] ? "occupied" : states[k] || "available"}
        seatTitle={(k) => `Row ${k.split("-")[0]} Bench ${k.split("-")[1]} Seat ${k.split("-")[2]}: ${occ[k] ? occ[k].register_no + " " + occ[k].name + " (" + occ[k].code + ")" : states[k] || "available"}`}
        seatLabel={occupancy ? (k) => occ[k] ? occ[k].dept.slice(0, 3) : "" : null} />
      {occupancy && (info ? <Notice tone="ok"><b>{info.register_no}</b> {info.name} · {info.dept} · Subject {info.code}</Notice> : <p className="muted">Click an occupied seat to see the candidate.</p>)}
      {edit && <Modal wide title="Edit hall" onClose={() => setEdit(false)}><Form initial={{ ...d.hall, available: !!d.hall.available }} fields={hallFields} onSubmit={async (v) => { await api("/halls/" + id, { method: "PUT", body: v }); toast("Hall updated"); setEdit(false); q.reload(); }} /></Modal>}
    </>;
  }}</Load>;
}

export function Allocation({ params }) {
  const { user, toast, confirmDo } = useApp();
  const [vid, setVid] = useState(params.version || ""), [mode, setMode] = useState("mixed"), [chosen, setChosen] = useState([]), [target, setTarget] = useState("all"), [view, setView] = useState("student"), [busy, setBusy] = useState(false), [error, setError] = useState(null), [stamp, setStamp] = useState(0);
  const q = useApi("/allocations" + qs({ version_id: vid, _: stamp }));
  const halls = useApi(user.perms.includes("halls.view") ? "/halls" : null);
  const current = q.data?.version_id;
  const [date, slot] = target === "all" ? ["", ""] : target.split("|");
  const reportUrl = current ? "/seating/report" + qs({ version_id: current, view, date, slot, _: stamp }) : null;
  const report = useApi(reportUrl);
  const manage = user.perms.includes("halls.manage");
  const refresh = () => setStamp(stamp + 1);
  const run = async () => {
    setBusy(true); setError(null);
    try { const r = await api("/allocations", { method: "POST", body: { version_id: current, date: date || undefined, slot: slot || undefined, hall_ids: chosen, mode } }); toast(`${r.seated} seats allocated across ${r.sessions} session(s); ${r.invigilators.assigned} invigilator duties added${r.invigilators.unfilled ? `, ${r.invigilators.unfilled} unfilled` : ""}`); refresh(); }
    catch (e) { setError(e.message); toast(e.message, "bad"); }
    setBusy(false);
  };
  return <>
    <PageHead title="Seating Allocation" sub="Needs an approved or published timetable. Capacity is checked against actual usable seats." />
    <HallNav at="/halls/allocation" />
    <Load q={q}>{(d) => !d.versions.length ? <Empty text="No approved or published timetable yet." /> : <>
      <div className="card">
        <div className="filters">
          <label><span>Timetable</span><select value={current} onChange={(e) => { setVid(e.target.value); setTarget("all"); setError(null); }}>{d.versions.map((v) => <option key={v.id} value={v.id}>{v.name} – v{v.version_no} ({v.status})</option>)}</select></label>
          <label><span>Date and session</span><select value={target} onChange={(e) => { setTarget(e.target.value); setError(null); }}><option value="all">All sessions</option>{d.slots.map((s) => <option key={s.date + s.slot} value={s.date + "|" + s.slot}>{s.date} {s.slot} ({s.candidates} candidates)</option>)}</select></label>
          {manage && <label><span>Seating policy</span><select value={mode} onChange={(e) => setMode(e.target.value)}><option value="mixed">Mixed: alternate subjects</option><option value="sequential">Grouped: subject and register order</option></select></label>}
        </div>
        {manage && <><p className="muted">Halls to use (none ticked = every available hall):</p>
          <div className="checks">{halls.data?.halls.map((h) => <label key={h.id} className="inline"><input type="checkbox" disabled={!h.available} checked={chosen.includes(h.id)} onChange={() => setChosen(chosen.includes(h.id) ? chosen.filter((x) => x !== h.id) : [...chosen, h.id])} /> {h.code} ({h.usable}){!h.available && " unavailable"}</label>)}</div>
          <div className="form-actions"><button className="btn primary" disabled={busy} onClick={run}><LuWandSparkles /> {busy ? "Allocating…" : target === "all" ? "Allocate all sessions" : "Allocate this session"}</button></div></>}
        {error && <Notice tone="bad">{error}</Notice>}
      </div>
      <DataTable rows={d.slots.map((s) => ({ ...s, id: s.date + s.slot, hall_list: s.halls.map((h) => `${h.code} ${h.student_count}/${h.usable}`).join(", ") }))} pageSize={10} columns={[["date", "Date"], ["slot", "Session"], ["candidates", "Eligible candidates"], ["seated", "Seated"], ["hall_list", "Halls (used/usable)"], ["status", "Status"], ["approval", "Controller approval"]]}
        onRow={(r) => setTarget(r.date + "|" + r.slot)}
        actions={(r) => <>{user.perms.includes("exams.approve") && r.status === "Allocated" && r.approval === "Pending" && <button className="btn small primary" onClick={() => confirmDo(`Approve the hall allocation for ${r.date} ${r.slot}?`, async () => { try { await api("/allocations/approve", { method: "POST", body: { version_id: current, date: r.date, slot: r.slot } }); toast("Hall allocation approved"); } catch (e) { toast(e.message, "bad"); } refresh(); })}>Approve</button>}{r.seated > 0 && <button className="btn small" onClick={() => download("/seating/display.pdf" + qs({ version_id: current, date: r.date, slot: r.slot }), toast)}><LuPrinter /> Display sheets</button>}
          {manage && r.seated > 0 && <button className="btn small" onClick={() => confirmDo(`Clear seating for ${r.date} ${r.slot}?`, async () => { await api("/allocations" + qs({ version_id: current, date: r.date, slot: r.slot }), { method: "DELETE" }); toast("Seating cleared"); refresh(); })}>Clear</button>}</>} />
      {target !== "all" && <><h2 className="report-title">Hall-wise seat maps · {date} {slot}</h2><div className="cards">{d.slots.find((s) => s.date === date && s.slot === slot)?.halls.map((h) => <button key={h.id} className="school" onClick={() => go(`/halls/${h.hall_id}${qs({ version: current, date, slot })}`)}>
        <header><LuArmchair size={20} /><h3>{h.code} · {h.name}</h3></header><dl><div><dt>Seated</dt><dd>{h.student_count} / {h.usable}</dd></div><div><dt>Invigilators</dt><dd>{h.invigilators || "None"}</dd></div></dl><footer>Open seat map</footer></button>)}</div></>}
      <h2 className="report-title">Seating reports</h2>
      <div className="metric-row">{[["student", "Student-wise"], ["register", "Register-number-wise"], ["hall", "Hall-wise chart"], ["subject", "Subject-wise halls"], ["utilisation", "Capacity utilisation"]].map(([k, l]) => <button key={k} className={"chip" + (view === k ? " on" : "")} onClick={() => setView(k)}>{l}</button>)}
        <button className="chip" onClick={() => go("/ops/invigilators?version=" + current)}>Invigilator allocation</button></div>
      <Load q={report}>{(r) => <DataTable key={view} rows={r.rows} columns={r.columns} exportUrl={reportUrl} empty="No seats allocated yet." />}</Load>
    </>}</Load>
  </>;
}

export function Lookup() {
  const { user } = useApp();
  const [reg, setReg] = useState(""), [term, setTerm] = useState("");
  const q = useApi(term ? "/seating/lookup" + qs({ register_no: term }) : null);
  return <>
    <PageHead title="Student Seat Lookup" />
    <HallNav at="/halls/lookup" />
    <form className="card filters" onSubmit={(e) => { e.preventDefault(); setTerm(reg.trim()); }}><label><span>Register number</span><input value={reg} onChange={(e) => setReg(e.target.value)} placeholder="e.g. DEMO24AIML001" /></label><button className="btn primary"><LuSearch /> Find seat</button></form>
    {term && <Load q={q}>{(rows) => !rows.length ? <Empty text={"No published seat for " + term.toUpperCase() + " within your access."} /> : <><h3>{rows[0].student} · {rows[0].register_no}</h3><SeatCards rows={rows} /></>}</Load>}
  </>;
}

export const SeatCards = ({ rows }) => <div className="cards">{rows.map((r) => <div className="card seat-card" key={r.date + r.code}>
  <header><b>{r.code}</b> {r.subject}</header><p className="muted">{r.session}</p><p>{r.date} · {r.slot}</p>
  <p><LuMapPin /> {r.hall} · {r.building}, {r.floor} floor</p><div className="seat-no"><span>Row <b>{r.row}</b></span><span>Bench <b>{r.bench}</b></span><span>Seat <b>{r.label}</b></span></div></div>)}</div>;
