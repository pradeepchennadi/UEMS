import React, { useState, useEffect, useRef, useCallback } from "react";
import { createRoot } from "react-dom/client";
import { LuLayoutDashboard, LuUsers, LuCalendarClock, LuArmchair, LuClipboardCheck, LuChartColumn, LuUserCog, LuBuilding2, LuHistory, LuSettings, LuBell, LuSearch, LuLogOut, LuPanelLeft, LuUser, LuCalendarDays, LuTicket, LuWallet, LuBookOpen, LuUpload, LuCircleCheck, LuTriangleAlert, LuMapPin } from "react-icons/lu";
import { App, api, useApi, go, Modal, Spinner, ErrorBox, Empty, PageHead } from "./ui.jsx";
import { Schools, SchoolView, Profile, ImportPage, Faculty, AddStudent } from "./students.jsx";
import { Scheduler, NewSession, SessionPage, Conflicts } from "./exams.jsx";
import { Halls, HallPage, Allocation, Lookup } from "./halls.jsx";
import { Operations, MyTimetable, MyTickets } from "./ops.jsx";
import { Dashboard, Analytics, Users, Config, EntityConfig, Audit, Settings } from "./admin.jsx";

const has = (u, ...p) => p.some((x) => u.perms.includes(x));
// [path, label, icon, visible]
const NAV = [
  ["/", "Dashboard", LuLayoutDashboard, () => true],
  ["/my/profile", "My Profile", LuUser, (u) => u.role === "student"],
  ["/my/timetable", "My Timetable & Seat", LuCalendarDays, (u) => u.role === "student"],
  ["/my/hallticket", "My Hall Ticket", LuTicket, (u) => u.role === "student"],
  ["/students", "Student Management", LuUsers, (u) => has(u, "students.view")],
  ["/faculty", "My Classes", LuBookOpen, (u) => has(u, "marks.edit", "attendance.edit")],
  ["/fees", "Fee Structures", LuWallet, (u) => u.role === "finance"],
  ["/import", "Bulk Import", LuUpload, (u) => u.role === "finance"],
  ["/scheduler", "Examination Scheduler", LuCalendarClock, (u) => has(u, "exams.view")],
  ["/halls", "Hall Plan Generator", LuArmchair, (u) => has(u, "halls.view")],
  ["/halls/lookup", "My Seat Lookup", LuMapPin, (u) => u.role === "invigilator"],
  ["/ops", "Examination Operations", LuClipboardCheck, (u) => has(u, "ops.manage", "invigilation.view")],
  ["/analytics", "Analytics & Reports", LuChartColumn, (u) => has(u, "reports.view")],
  ["/users", "User Management", LuUserCog, (u) => has(u, "users.manage")],
  ["/config", "University Configuration", LuBuilding2, (u) => has(u, "config.view", "config.manage")],
  ["/audit", "Audit Logs", LuHistory, (u) => has(u, "audit.view")],
  ["/settings", "Settings", LuSettings, () => true],
];

const parse = () => { const [path, query] = (location.hash.slice(1) || "/").split("?"); return { path, parts: path.split("/").filter(Boolean), params: Object.fromEntries(new URLSearchParams(query)) }; };

function Page({ route, user }) {
  const [a, b, c, d] = route.parts, p = route.params;
  const deny = <ErrorBox error="This page is not available to your role." />;
  const need = (ok, el) => (ok ? el : deny);
  if (!a) return <Dashboard />;
  if (a === "my") return need(user.role === "student", b === "timetable" ? <MyTimetable /> : b === "hallticket" ? <MyTickets /> : <Profile id={user.student_id} own />);
  if (a === "students") {
    if (b === "profile") return <Profile key={c} id={c} />;
    if (!has(user, "students.view")) return deny;
    if (b === "school") return <SchoolView key={c} schoolId={c} params={p} />;
    if (b === "all") return <>{has(user, "students.edit") && <div className="float-actions"><AddStudent /></div>}<SchoolView params={p} /></>;
    return <Schools />;
  }
  if (a === "faculty") return need(has(user, "marks.edit", "attendance.edit"), <Faculty />);
  if (a === "fees") return need(has(user, "fees.view"), <><PageHead title="Fee Structures" sub="Adding a structure creates obligations for matching students; existing records are never overwritten." /><EntityConfig entity="fee_structures" /></>);
  if (a === "import") return need(has(user, "imports.manage", "students.edit", "exams.manage"), <ImportPage key={location.hash} params={p} />);
  if (a === "scheduler") return need(has(user, "exams.view"), b === "new" ? <NewSession /> : c === "conflicts" ? <Conflicts id={b} vid={d} /> : b ? <SessionPage key={b} id={b} params={p} /> : <Scheduler />);
  if (a === "halls") {
    if (b === "lookup") return need(has(user, "halls.view", "invigilation.view"), <Lookup />);
    if (b === "allocation") return need(has(user, "halls.view"), <Allocation key={p.version} params={p} />);
    if (b) return need(has(user, "halls.view", "invigilation.view"), <HallPage key={location.hash} id={b} params={p} />);
    return need(has(user, "halls.view"), <Halls />);
  }
  if (a === "ops") return need(has(user, "ops.manage", "invigilation.view"), <Operations key={location.hash} tab={b} params={p} />);
  if (a === "analytics") return need(has(user, "reports.view"), <Analytics />);
  if (a === "users") return need(has(user, "users.manage"), <Users />);
  if (a === "config") return need(has(user, "config.view", "config.manage"), <Config tab={b} />);
  if (a === "audit") return need(has(user, "audit.view"), <Audit />);
  if (a === "settings") return <Settings />;
  return <Empty text="Page not found." />;
}

function GlobalSearch() {
  const [term, setTerm] = useState(""), [open, setOpen] = useState(false), [rows, setRows] = useState([]);
  useEffect(() => {
    if (term.trim().length < 2) { setRows([]); return; }
    const t = setTimeout(() => api("/search?q=" + encodeURIComponent(term)).then(setRows, () => setRows([])), 220);
    return () => clearTimeout(t);
  }, [term]);
  return <div className="global-search"><label className="search"><LuSearch /><input aria-label="Global search" placeholder="Search students, schools, exams, halls…" value={term} onChange={(e) => { setTerm(e.target.value); setOpen(true); }} onFocus={() => setOpen(true)} onBlur={() => setTimeout(() => setOpen(false), 200)} /></label>
    {open && term.trim().length >= 2 && <div className="dropdown">{rows.length ? rows.map((r) => <button key={r.type + r.link} onMouseDown={() => { go(r.link); setTerm(""); setOpen(false); }}><small>{r.type}</small>{r.label}</button>) : <p>No matches.</p>}</div>}</div>;
}

function Bell() {
  const [open, setOpen] = useState(false), [rows, setRows] = useState([]);
  const load = () => api("/notifications").then(setRows, () => {});
  useEffect(() => { load(); const t = setInterval(load, 30000); return () => clearInterval(t); }, []);
  const unread = rows.filter((r) => !r.is_read).length;
  return <div className="bell"><button className="icon" aria-label={`Notifications, ${unread} unread`} onClick={() => { setOpen(!open); load(); }}><LuBell size={19} />{unread > 0 && <i>{unread}</i>}</button>
    {open && <div className="dropdown right"><header><b>Notifications</b><button className="btn small" onClick={async () => { await api("/notifications/read", { method: "POST", body: {} }); load(); }}>Mark all read</button></header>
      {rows.length ? rows.map((n) => <button key={n.id} className={n.is_read ? "" : "unread"} onClick={async () => { await api("/notifications/read", { method: "POST", body: { id: n.id } }); load(); setOpen(false); if (n.link) go(n.link); }}><b>{n.title}</b><span>{n.body}</span><small>{n.created_at}</small></button>) : <p>No notifications.</p>}</div>}</div>;
}

function Login({ me, onLogin }) {
  const accounts = useApi(me.demo && !me.gate ? "/demo-accounts" : null);
  const [u, setU] = useState(""), [p, setP] = useState(""), [code, setCode] = useState(""), [error, setError] = useState(null);
  const sign = async (url, body) => { setError(null); try { await api(url, { method: "POST", body }); location.hash = "/"; onLogin(); } catch (e) { setError(e.message); } };
  return <div className="login">
    <section className="login-brand"><img src={me.university.logo} alt="University logo" /><h1>{me.university.name}</h1><p>University Examination Management System</p><span className="demo-tag">DEMONSTRATION BUILD · SAMPLE DATA ONLY</span></section>
    <section className="login-panel">
      {me.gate ? <form onSubmit={(e) => { e.preventDefault(); sign("/gate", { code }); }}><h2>Access code</h2><p className="muted">This demonstration is private. Enter the code shared by the presenter.</p><input aria-label="Access code" type="password" value={code} onChange={(e) => setCode(e.target.value)} /><button className="btn primary">Continue</button>{error && <ErrorBox error={error} />}</form> : <>
        {me.demo && <><h2>Demo accounts</h2><p className="muted">One click to sign in. These are sample accounts, not production authentication.</p>
          <div className="demo-accounts">{accounts.data?.map((a) => <button key={a.username} onClick={() => sign("/demo-login", { username: a.username })}><b>{a.role}</b><span>{a.username}</span></button>)}</div></>}
        <form onSubmit={(e) => { e.preventDefault(); sign("/login", { username: u, password: p }); }}><h3>Sign in with username</h3>
          <input aria-label="Username" placeholder="Username" value={u} onChange={(e) => setU(e.target.value)} autoComplete="off" /><input aria-label="Password" placeholder="Password" type="password" value={p} onChange={(e) => setP(e.target.value)} autoComplete="off" />
          <button className="btn primary">Sign in</button>{me.demo && <p className="muted">Demo password: Demo@123. Never enter a real password here.</p>}</form>
        {error && <ErrorBox error={error} />}</>}
    </section>
  </div>;
}

function Root() {
  const [me, setMe] = useState(null), [meta, setMeta] = useState(null), [route, setRoute] = useState(parse()), [toasts, setToasts] = useState([]), [ask, setAsk] = useState(null), [mini, setMini] = useState(false), [drawer, setDrawer] = useState(false), [fail, setFail] = useState(null), [switcher, setSwitcher] = useState([]);
  const refreshMe = useCallback(() => api("/me").then(setMe, (e) => setFail(e.message)), []);
  const refreshMeta = useCallback(() => api("/meta").then(setMeta, () => {}), []);
  useEffect(() => { refreshMe(); const h = () => { setRoute(parse()); setDrawer(false); scrollTo(0, 0); }; addEventListener("hashchange", h); return () => removeEventListener("hashchange", h); }, []);
  useEffect(() => { setMeta(null); if (me?.user) { refreshMeta(); if (me.demo) api("/demo-accounts").then(setSwitcher, () => {}); } }, [me?.user?.id]);
  const toast = useCallback((text, tone = "ok") => { const id = Math.random(); setToasts((t) => [...t, { id, text, tone }]); setTimeout(() => setToasts((t) => t.filter((x) => x.id !== id)), tone === "bad" ? 7000 : 4000); }, []);
  const confirmDo = (text, action) => setAsk({ text, action });
  if (fail) return <ErrorBox error={fail} />;
  if (!me) return <Spinner />;
  if (!me.user) return <Login me={me} onLogin={refreshMe} />;
  if (!meta) return <Spinner />;
  const user = me.user;
  const nav = NAV.filter((n) => n[3](user));
  const active = nav.filter((n) => n[0] === "/" ? route.path === "/" : route.path.startsWith(n[0])).sort((a, b) => b[0].length - a[0].length)[0]?.[0];
  const switchTo = async (username) => { try { await api("/demo-login", { method: "POST", body: { username } }); location.hash = "/"; refreshMe(); toast("Switched demo role"); } catch (e) { toast(e.message, "bad"); } };
  return <App.Provider value={{ user, meta, toast, confirmDo, refreshMeta, refreshMe, demo: me.demo }}>
    <div className={"shell" + (mini ? " mini" : "") + (drawer ? " drawer" : "")}>
      <aside><div className="side-brand"><img src={me.university.logo} alt="" /><span><b>UEMS</b><small>Examination Cell</small></span></div>
        <nav>{nav.map(([path, label, Icon]) => <a key={path} href={"#" + path} className={active === path ? "on" : ""} title={label}><Icon size={18} /><span>{label}</span></a>)}</nav></aside>
      <div className="scrim" onClick={() => setDrawer(false)} />
      <div className="main">
        <header className="top">
          <button className="icon" aria-label="Toggle menu" onClick={() => innerWidth < 900 ? setDrawer(!drawer) : setMini(!mini)}><LuPanelLeft size={19} /></button>
          <div className="uni"><img src={me.university.logo} alt="" /><b>{me.university.name}</b></div>
          <GlobalSearch />
          <span className="grow" />
          <span className="year" title="Current academic year">AY {me.academic_year}</span>
          <Bell />
          <div className="who"><b>{user.full_name}</b><span className="role">{user.role_name}</span></div>
          {me.demo && <select className="switch" aria-label="Switch demo role" value="" onChange={(e) => switchTo(e.target.value)}><option value="">Switch role</option>{switcher.map((s) => <option key={s.username} value={s.username}>{s.role}</option>)}</select>}
          <button className="icon" aria-label="Log out" title="Log out" onClick={async () => { await api("/logout", { method: "POST" }); location.hash = "/"; refreshMe(); }}><LuLogOut size={19} /></button>
        </header>
        <div className="demo-strip">DEMO DATA: all students, marks, fees and schedules are generated samples, not university records.</div>
        <main key={user.id}><Page route={route} user={user} /></main>
      </div>
    </div>
    <div className="toasts" aria-live="polite">{toasts.map((t) => <div key={t.id} className={"toast " + t.tone}>{t.tone === "bad" ? <LuTriangleAlert /> : <LuCircleCheck />} {t.text}</div>)}</div>
    {ask && <Modal title="Please confirm" onClose={() => setAsk(null)}><p>{ask.text}</p><div className="form-actions"><button className="btn" onClick={() => setAsk(null)}>Cancel</button><button className="btn primary" onClick={() => { const a = ask.action; setAsk(null); a(); }}>Confirm</button></div></Modal>}
  </App.Provider>;
}

createRoot(document.getElementById("root")).render(<Root />);
