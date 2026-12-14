import React, { useEffect, useMemo, useState, useCallback, useContext, createContext } from "react";
import { LuSearch, LuX, LuChevronUp, LuChevronDown, LuFileSpreadsheet, LuFileText, LuInbox, LuTriangleAlert, LuCircleCheck, LuLoaderCircle, LuChevronRight } from "react-icons/lu";

export const App = createContext(null);
export const useApp = () => useContext(App);

export async function api(url, { method = "GET", body, form } = {}) {
  const headers = { "X-UEMS": "1" };
  if (body) headers["Content-Type"] = "application/json";
  let res;
  try { res = await fetch("/api" + url, { method, headers, body: form || (body ? JSON.stringify(body) : undefined) }); }
  catch { throw new Error("Cannot reach the server. Check your connection."); }
  const data = await res.json().catch(() => ({}));
  if (!res.ok) { const e = new Error(data.error || "Request failed"); e.status = res.status; throw e; }
  return data;
}

export async function download(url, toast) {
  try {
    const res = await fetch("/api" + url);
    if (!res.ok) throw new Error((await res.json().catch(() => ({}))).error || "Download failed");
    const blob = await res.blob();
    const name = /filename="?([^";]+)"?/.exec(res.headers.get("Content-Disposition") || "")?.[1] || "download";
    const a = document.createElement("a");
    a.href = URL.createObjectURL(blob); a.download = name; document.body.appendChild(a); a.click(); a.remove();
    setTimeout(() => URL.revokeObjectURL(a.href), 2000);
    toast?.("Downloaded " + name);
  } catch (e) { toast?.(e.message, "bad"); }
}

export const qs = (o) => { const p = new URLSearchParams(Object.entries(o).filter(([, v]) => v !== "" && v != null)); const s = p.toString(); return s ? "?" + s : ""; };
export const go = (path) => { location.hash = path; };

/** Load data from the API with loading / error state and a reload function. */
export function useApi(url) {
  const [state, set] = useState({ data: null, error: null, loading: !!url });
  const [tick, setTick] = useState(0);
  useEffect(() => {
    if (!url) { set({ data: null, error: null, loading: false }); return; }
    let live = true;
    set((s) => ({ data: s.url === url ? s.data : null, url, error: null, loading: true }));
    api(url).then((data) => live && set({ data, url, error: null, loading: false }), (e) => live && set({ data: null, url, error: e.message, loading: false }));
    return () => { live = false; };
  }, [url, tick]);
  return { ...state, data: state.url === url ? state.data : null, reload: useCallback(() => setTick((t) => t + 1), []) };
}

export const Spinner = () => <div className="state"><LuLoaderCircle className="spin" size={22} /> Loading…</div>;
export const ErrorBox = ({ error }) => <div className="alert bad"><LuTriangleAlert /> <span>{error}</span></div>;
export const Empty = ({ text = "No records found." }) => <div className="state"><LuInbox size={26} /> {text}</div>;
export const Load = ({ q, children }) => q.error ? <ErrorBox error={q.error} /> : !q.data ? <Spinner /> : children(q.data);

const TONES = {
  ok: ["eligible", "passed", "pass", "paid", "published", "complete", "completed", "valid", "allocated", "issued", "satisfactory", "registered", "present", "active", "cleared", "available", "revised"],
  warn: ["conditional", "pending", "partially paid", "submitted", "draft", "scheduled", "under review", "requested", "late entry", "needs regeneration", "not allocated", "not marked", "shortage", "has arrears"],
  bad: ["ineligible", "failed", "fail", "overdue", "conflict", "absent", "malpractice", "revoked", "stale", "error", "unavailable"],
  info: ["approved", "superseded"],
};
export function Badge({ value }) {
  if (value === null || value === undefined || value === "") return <span className="muted">–</span>;
  const v = String(value).toLowerCase();
  const tone = Object.keys(TONES).find((t) => TONES[t].includes(v)) || (v.includes("below") ? "warn" : "");
  return <span className={"badge " + tone}>{value}</span>;
}

const BADGE_KEYS = ["status", "eligibility", "fee_status", "internal_status", "attendance_state", "academic", "fee", "registration"];

export function DataTable({ columns, rows, exportUrl, onRow, actions, pageSize = 15, filterKey, empty, tools }) {
  const { toast } = useApp();
  const [term, setTerm] = useState(""), [sort, setSort] = useState(null), [page, setPage] = useState(0), [size, setSize] = useState(pageSize), [filter, setFilter] = useState("");
  const cols = columns.map((c) => Array.isArray(c) ? { key: c[0], label: c[1] } : c);
  const fkey = filterKey || ["status", "eligibility", "type"].find((k) => cols.some((c) => c.key === k));
  const options = useMemo(() => fkey ? [...new Set(rows.map((r) => r[fkey]).filter(Boolean))].sort() : [], [rows, fkey]);
  const shown = useMemo(() => {
    const t = term.trim().toLowerCase();
    let out = rows.filter((r) => (!filter || String(r[fkey]) === filter) && (!t || cols.some((c) => String(r[c.key] ?? "").toLowerCase().includes(t))));
    if (sort) out = [...out].sort((a, b) => {
      const x = a[sort.key], y = b[sort.key];
      const r = typeof x === "number" && typeof y === "number" ? x - y : String(x ?? "").localeCompare(String(y ?? ""), undefined, { numeric: true });
      return sort.desc ? -r : r;
    });
    return out;
  }, [rows, term, sort, filter]);
  const pages = Math.max(1, Math.ceil(shown.length / size)), at = Math.min(page, pages - 1);
  const slice = shown.slice(at * size, at * size + size);
  const sep = exportUrl?.includes("?") ? "&" : "?";
  return (
    <div className="card table-card">
      <div className="toolbar">
        <label className="search"><LuSearch /><input placeholder="Search this table…" value={term} onChange={(e) => { setTerm(e.target.value); setPage(0); }} /></label>
        {options.length > 1 && <select aria-label="Status filter" value={filter} onChange={(e) => { setFilter(e.target.value); setPage(0); }}><option value="">All {fkey === "type" ? "types" : "statuses"}</option>{options.map((o) => <option key={o}>{o}</option>)}</select>}
        {tools}
        <span className="grow" />
        {exportUrl && <>
          <button className="btn" onClick={() => download(exportUrl + sep + "format=xlsx", toast)}><LuFileSpreadsheet /> Excel</button>
          <button className="btn" onClick={() => download(exportUrl + sep + "format=pdf", toast)}><LuFileText /> PDF</button></>}
      </div>
      {!shown.length ? <Empty text={empty} /> :
        <div className="scroll"><table>
          <thead><tr>{cols.map((c) => <th key={c.key} onClick={() => setSort({ key: c.key, desc: sort?.key === c.key && !sort.desc })}>{c.label} {sort?.key === c.key && (sort.desc ? <LuChevronDown /> : <LuChevronUp />)}</th>)}{actions && <th>Actions</th>}</tr></thead>
          <tbody>{slice.map((r, i) => <tr key={r.id ?? i} className={onRow ? "click" : ""} onClick={() => onRow?.(r)}>
            {cols.map((c) => <td key={c.key} className={String(r[c.key] ?? "").length > 60 ? "wide" : ""}>{c.render ? c.render(r) : BADGE_KEYS.includes(c.key) ? <Badge value={r[c.key]} /> : typeof r[c.key] === "number" ? r[c.key].toLocaleString("en-IN") : r[c.key] ?? <span className="muted">–</span>}</td>)}
            {actions && <td className="actions" onClick={(e) => e.stopPropagation()}>{actions(r)}</td>}
          </tr>)}</tbody>
        </table></div>}
      <div className="pager"><span>{shown.length.toLocaleString("en-IN")} record(s)</span><span className="grow" />
        <select aria-label="Rows per page" value={size} onChange={(e) => { setSize(+e.target.value); setPage(0); }}>{[10, 15, 25, 50, 100].map((n) => <option key={n} value={n}>{n} / page</option>)}</select>
        <button className="btn" disabled={at === 0} onClick={() => setPage(at - 1)}>Previous</button><span>Page {at + 1} of {pages}</span><button className="btn" disabled={at >= pages - 1} onClick={() => setPage(at + 1)}>Next</button>
      </div>
    </div>
  );
}

export function Modal({ title, onClose, children, wide }) {
  useEffect(() => { const k = (e) => e.key === "Escape" && onClose(); addEventListener("keydown", k); return () => removeEventListener("keydown", k); }, []);
  return <div className="overlay" onMouseDown={(e) => e.target === e.currentTarget && onClose()}><div className={"modal" + (wide ? " wide" : "")} role="dialog" aria-label={title}>
    <header><h3>{title}</h3><button className="icon" aria-label="Close" onClick={onClose}><LuX /></button></header><div className="modal-body">{children}</div></div></div>;
}

/** Declarative form. fields: [name, label, type, options?, extra?] */
export function Form({ fields, initial = {}, onSubmit, submit = "Save", children }) {
  const [v, set] = useState(initial), [error, setError] = useState(null), [busy, setBusy] = useState(false);
  const send = async (e) => { e.preventDefault(); setBusy(true); setError(null); try { await onSubmit(v); } catch (err) { setError(err.message); } setBusy(false); };
  return <form onSubmit={send}>
    <div className="grid-form">{fields.map(([name, label, type = "text", options, extra = {}]) => {
      const list = typeof options === "function" ? options(v) : options;
      const up = (val) => set({ ...v, [name]: val });
      return <label key={name} className={type === "textarea" ? "span" : ""}><span>{label}</span>
        {type === "select" ? <select value={v[name] ?? ""} onChange={(e) => up(e.target.value)} {...extra}><option value="">Select…</option>{list.map(([val, text]) => <option key={val} value={val}>{text}</option>)}</select>
          : type === "textarea" ? <textarea value={v[name] ?? ""} onChange={(e) => up(e.target.value)} rows={3} {...extra} />
          : type === "check" ? <input type="checkbox" checked={!!v[name]} onChange={(e) => up(e.target.checked)} />
          : <input type={type} value={v[name] ?? ""} onChange={(e) => up(e.target.value)} {...extra} />}
      </label>;
    })}</div>
    {children?.(v, set)}
    {error && <ErrorBox error={error} />}
    <div className="form-actions"><button className="btn primary" disabled={busy}>{busy ? "Working…" : submit}</button></div>
  </form>;
}

export function PageHead({ title, sub, crumbs = [], children }) {
  return <div className="pagehead">
    <div>
      {crumbs.length > 0 && <nav className="crumbs">{crumbs.map(([t, to], i) => <React.Fragment key={i}>{to ? <a href={"#" + to}>{t}</a> : <span>{t}</span>}{i < crumbs.length - 1 && <LuChevronRight />}</React.Fragment>)}</nav>}
      <h1>{title}</h1>{sub && <p>{sub}</p>}
    </div>
    <div className="head-actions">{children}</div>
  </div>;
}

export function Stats({ items }) {
  return <div className="stats">{items.filter((x) => x && x[1] !== undefined).map(([label, value, tone, link]) =>
    <div key={label} className={"stat " + (tone || "") + (link ? " click" : "")} onClick={() => link && go(link)}><span>{label}</span><strong>{typeof value === "number" ? value.toLocaleString("en-IN") : value}</strong></div>)}</div>;
}

export function Tabs({ tabs, value, onChange }) {
  return <div className="tabs" role="tablist">{tabs.map(([k, label]) => <button key={k} role="tab" aria-selected={k === value} className={k === value ? "on" : ""} onClick={() => onChange(k)}>{label}</button>)}</div>;
}

export function Bars({ title, data }) {
  const max = Math.max(1, ...data.map((d) => d[1]));
  return <div className="card chart"><h3>{title}</h3>{!data.length ? <Empty text="No data for these filters." /> : data.map(([k, v]) =>
    <div className="bar" key={k} title={`${k}: ${v}`}><span>{k}</span><div><i style={{ width: (v * 100) / max + "%" }} /></div><b>{v.toLocaleString("en-IN")}</b></div>)}</div>;
}

export const Notice = ({ children, tone = "info" }) => <div className={"alert " + tone}>{tone === "ok" ? <LuCircleCheck /> : <LuTriangleAlert />}<span>{children}</span></div>;
