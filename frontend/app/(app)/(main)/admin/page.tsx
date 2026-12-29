"use client";
import { Copy, Download, Plus, ShieldCheck } from "lucide-react";
import { type FormEvent, type ReactNode, useCallback, useEffect, useState } from "react";
import { StateField } from "@/components/place";
import { useMe } from "@/components/session";
import { Button, Checkbox, Confirmed, Dialog, Loading, Notice, SelectField, TextArea, TextField, Unverified, useToast } from "@/components/ui";
import { useAction } from "@/components/workspace/shared";
import { api, download, errorText } from "@/lib/api";
import { dateTime, day, today, words } from "@/lib/format";

function useLoad<T>(path: string) {
  const [data, setData] = useState<T | null>(null);
  const [error, setError] = useState("");
  const load = useCallback(() => api<T>(path).then((d) => { setData(d); setError(""); }).catch((e) => setError(errorText(e))), [path]);
  useEffect(() => { load(); }, [load]);
  return { data, load, wait: error ? <Notice tone="red">{error}</Notice> : !data ? <Loading /> : null };
}

// --- People ---
interface Person { id: string; name: string; email: string; roles: string[]; active: boolean; mfa_enabled: boolean; registration_no: string; council: string; qualification: string; specialty: string; registration_verified: boolean; invited: boolean }
const ROLES = [["doctor", "Doctor: patient records and consultations"], ["admin", "Administrator: users, audit and settings"], ["technical", "Technical: system status only"]] as const;

function LinkBox({ link, onClose }: { link: string; onClose: () => void }) {
  const toast = useToast();
  return <Dialog title="Share this link" onClose={onClose}><p>Give this link to the person yourself. It works once. Anyone who has it can set the password.</p><input className="input" readOnly aria-label="Link" value={link} onFocus={(e) => e.target.select()} /><Button kind="primary" icon={<Copy size={17} aria-hidden />} onClick={() => navigator.clipboard.writeText(link).then(() => toast("Copied."), () => toast("Select the link and copy it.", true))}>Copy link</Button></Dialog>;
}

function PersonDialog({ person, onClose, onDone }: { person?: Person; onClose: () => void; onDone: (link?: string | null) => void }) {
  const { me } = useMe();
  const { busy, go } = useAction();
  const [f, setF] = useState({ email: person?.email ?? "", name: person?.name ?? "", registration_no: person?.registration_no ?? "", council: person?.council ?? "", qualification: person?.qualification ?? "", specialty: person?.specialty ?? "" });
  const [roles, setRoles] = useState<string[]>(person?.roles ?? ["doctor"]);
  const [verified, setVerified] = useState(person?.registration_verified ?? false);
  const save = (e: FormEvent) => { e.preventDefault(); go("save", async () => {
    if (!person) return onDone((await api<{ link: string | null }>("/admin/users", { body: { ...f, roles } })).link);
    const numberChanged = f.registration_no !== person.registration_no;
    await api(`/admin/users/${person.id}`, { method: "PATCH", body: { roles, registration_no: f.registration_no, council: f.council, qualification: f.qualification, specialty: f.specialty } });
    if (verified !== (numberChanged ? false : person.registration_verified)) await api(`/admin/users/${person.id}`, { method: "PATCH", body: { registration_verified: verified } });
    onDone();
  }); };
  return <Dialog title={person ? person.name : "Register a doctor or staff member"} onClose={onClose}><form className="stack" onSubmit={save}>
    {!person && <><TextField label="Full name" required value={f.name} onValue={(v) => setF({ ...f, name: v })} /><TextField label="Email" type="email" required value={f.email} onValue={(v) => setF({ ...f, email: v })} /></>}
    <fieldset className="stack tight" style={{ border: 0, padding: 0, margin: 0 }}><legend className="label">Access</legend>{ROLES.map(([r, t]) => <Checkbox key={r} checked={roles.includes(r)} onChange={(on) => setRoles(on ? [...roles, r] : roles.filter((x) => x !== r))}>{t}</Checkbox>)}</fieldset>
    {roles.includes("doctor") && <div className="grid2"><TextField label="Medical registration number" value={f.registration_no} onValue={(v) => setF({ ...f, registration_no: v })} /><TextField label="Medical council" value={f.council} onValue={(v) => setF({ ...f, council: v })} /><TextField label="Qualification" value={f.qualification} onValue={(v) => setF({ ...f, qualification: v })} /><TextField label="Specialty" value={f.specialty} onValue={(v) => setF({ ...f, specialty: v })} /></div>}
    {person && f.registration_no && (person.id === me.user.id ? <p className="small muted">Another administrator, or whoever runs this installation, must confirm your own registration.</p>
      : <Checkbox checked={verified} onChange={setVerified}>I have checked this registration with the medical council</Checkbox>)}
    <Button type="submit" kind="primary" busy={!!busy} disabled={!roles.length}>{person ? "Save" : "Create invitation"}</Button>
  </form></Dialog>;
}

function People() {
  const { data, load, wait } = useLoad<Person[]>("/admin/users");
  const { me } = useMe();
  const { busy, go } = useAction();
  const [edit, setEdit] = useState<Person | "new" | null>(null);
  const [link, setLink] = useState("");
  if (wait) return wait;
  return <section className="sheet"><header><h2>People</h2><Button icon={<Plus size={17} aria-hidden />} onClick={() => setEdit("new")}>Register a person</Button></header>
    <ul className="lines">{data!.map((u) => <li key={u.id} className="row between top"><div><strong>{u.name}</strong> {!u.active && <span className="tag">Disabled</span>} {u.invited && <Unverified>Invited</Unverified>}<p className="small muted">{u.email}, {u.roles.join(" and ")}{[u.qualification, u.specialty].filter(Boolean).map((t) => `, ${t}`)}</p><p className="small">Two-step sign-in {u.mfa_enabled ? "on" : "off"}{u.registration_no && `, registration ${u.registration_no} (${u.registration_verified ? "checked" : "not checked"})`}</p></div>
      <div className="row"><Button small onClick={() => setEdit(u)}>Edit</Button><Button small busy={busy === `l${u.id}`} onClick={() => go(`l${u.id}`, async () => setLink((await api<{ link: string }>(`/admin/users/${u.id}/reset-link`, { method: "POST" })).link))}>{u.invited ? "New invite link" : "Reset password"}</Button>
        {u.id !== me.user.id && <Button small kind={u.active ? "danger" : undefined} busy={busy === u.id} onClick={() => go(u.id, async () => { await api(`/admin/users/${u.id}`, { method: "PATCH", body: { active: !u.active } }); await load(); }, u.active ? "Access removed and signed out." : "Access restored.")}>{u.active ? "Disable" : "Enable"}</Button>}</div></li>)}</ul>
    {edit && <PersonDialog person={edit === "new" ? undefined : edit} onClose={() => setEdit(null)} onDone={(l) => { setEdit(null); load(); if (l) setLink(l); }} />}{link && <LinkBox link={link} onClose={() => setLink("")} />}
  </section>;
}

// --- Audit ---
interface Event { seq: number; at: string; actor: string; action: string; entity: string; outcome: string; detail: Record<string, unknown> }
const FILTERS = [["", "Everything"], ["auth", "Sign-in"], ["patient", "Patient records"], ["encounter", "Consultations"], ["prescription", "Prescriptions"], ["safety", "Safety alerts and limits"], ["ai", "AI requests"], ["suggestion", "Decisions on AI suggestions"], ["recording", "Recordings"], ["summary", "Summaries"], ["document", "Reports"], ["message", "Messages"], ["user", "User changes"]] as const;
function Audit() {
  const [filter, setFilter] = useState("");
  const [rows, setRows] = useState<Event[] | null>(null);
  const [more, setMore] = useState(false);
  const [check, setCheck] = useState<{ intact: boolean; events: number; first_problem: number | null } | null>(null);
  const { busy, go } = useAction();
  const fetchRows = useCallback(async (before?: number) => {
    const next = await api<Event[]>(`/admin/audit?action=${filter}${before ? `&before=${before}` : ""}`);
    setRows((old) => (before ? [...(old ?? []), ...next] : next)); setMore(next.length === 50);
  }, [filter]);
  const toast = useToast();
  useEffect(() => { fetchRows().catch((e) => toast(errorText(e), true)); }, [fetchRows, toast]);
  return <section className="sheet stack"><div className="row between"><h2>Activity record</h2><div className="row"><Button small icon={<ShieldCheck size={16} aria-hidden />} busy={busy === "v"} onClick={() => go("v", async () => setCheck(await api("/admin/audit/verify")))}>Check for tampering</Button><a className="btn small" href="/api/admin/audit.csv"><Download size={16} aria-hidden />CSV</a></div></div>
    {check && <Notice tone={check.intact ? "green" : "red"} role="status">{check.intact ? `All ${check.events} events are intact and in order.` : `A problem was found at event ${check.first_problem}. Tell your technical lead.`}</Notice>}
    <div className="grid2"><SelectField label="Show" value={filter} onValue={setFilter} options={FILTERS} /></div>
    {!rows ? <Loading /> : <div className="table-wrap"><table className="stackable"><thead><tr><th>Time</th><th>Who</th><th>What</th><th>Details</th></tr></thead><tbody>{rows.map((e) => <tr key={e.seq}><td className="nowrap small">{dateTime(e.at)}</td><td>{e.actor || "System"}</td><td>{words(e.action.replace(".", ": ")).replace(/^Ai:/, "AI:").replace(/^Auth:/, "Sign-in:")}{e.outcome !== "ok" && <> <span className="tag amber">{e.outcome}</span></>}</td><td className="small muted">{Object.entries(e.detail).filter(([, v]) => v !== "" && v !== null && !(Array.isArray(v) && !v.length)).map(([k, v]) => `${k.replaceAll("_", " ")}: ${Array.isArray(v) ? v.join(", ") : v}`).join("; ")}</td></tr>)}</tbody></table></div>}
    {more && <div><Button busy={busy === "more"} onClick={() => go("more", () => fetchRows(rows!.at(-1)!.seq))}>Show older</Button></div>}
  </section>;
}

// --- Knowledge and rules ---
interface Source { id: string; title: string; publisher: string; version: string; scope: string; owner: string; review_date: string | null; status: string; approved: boolean; content: string }
const BLANK = { title: "", publisher: "", version: "", scope: "", keywords: "", review_date: "", content: "" };
function Knowledge() {
  const { data, load, wait } = useLoad<Source[]>("/admin/knowledge");
  const { me } = useMe();
  const { busy, go } = useAction();
  const [adding, setAdding] = useState(false);
  const [f, setF] = useState(BLANK);
  if (wait) return wait;
  const admin = me.roles.includes("admin");
  const set = (k: keyof typeof BLANK) => (v: string) => setF({ ...f, [k]: v });
  return <section className="sheet"><header><div><h2>Knowledge library</h2><p className="muted small">Clinical reasoning may cite only active sources listed here.</p></div>{admin && <Button icon={<Plus size={17} aria-hidden />} onClick={() => setAdding(true)}>Add a source</Button>}</header>
    <ul className="lines">{data!.map((k) => <li key={k.id} className="stack tight"><div className="row between top"><div><strong>{k.title}</strong><p className="small muted">{k.publisher}, version {k.version}. Owner: {k.owner}{k.review_date && `. Review by ${day(k.review_date)}`}</p></div><div className="row">{k.approved ? <Confirmed>Approved</Confirmed> : <Unverified>Not approved</Unverified>}{k.status !== "active" && <span className="tag">{words(k.status)}</span>}</div></div>
      <details className="small"><summary>Read the text</summary><p className="pre">{k.content}</p></details>
      <div className="row">{!k.approved && me.roles.includes("doctor") && <Button small busy={busy === k.id} onClick={() => go(k.id, async () => { await api(`/admin/knowledge/${k.id}/approve`, { method: "POST" }); await load(); }, "Approved.")}>Approve as a doctor</Button>}
        {admin && (k.status === "active" ? (["disabled", "superseded"] as const) : (["active"] as const)).map((s) => <Button key={s} small kind="quiet" disabled={!!busy} onClick={() => go(k.id, async () => { await api(`/admin/knowledge/${k.id}`, { method: "PATCH", body: { status: s } }); await load(); })}>{s === "active" ? "Use again" : s === "disabled" ? "Stop using" : "Mark as replaced"}</Button>)}</div></li>)}</ul>
    {adding && <Dialog title="Add a source" onClose={() => setAdding(false)}><form className="stack" onSubmit={(e) => { e.preventDefault(); go("add", async () => { await api("/admin/knowledge", { body: { ...f, review_date: f.review_date || null } }); setAdding(false); setF(BLANK); await load(); }, "Added. A doctor should approve it."); }}>
      <TextField label="Title" required value={f.title} onValue={set("title")} /><div className="grid2"><TextField label="Publisher" required value={f.publisher} onValue={set("publisher")} /><TextField label="Version or year" required value={f.version} onValue={set("version")} /><TextField label="Applies to" value={f.scope} onValue={set("scope")} /><TextField label="Review by" type="date" min={today()} value={f.review_date} onValue={set("review_date")} /></div>
      <TextField label="Search words" hint="Complaints and conditions that should bring this up, such as: fever dengue rash" value={f.keywords} onValue={set("keywords")} /><TextArea label="Text" hint="Add only text you have the right to use." required minLength={20} rows={6} value={f.content} onValue={set("content")} /><Button type="submit" kind="primary" busy={busy === "add"}>Add source</Button></form></Dialog>}
  </section>;
}

interface Rules { status: string; drug_source: { name: string; version: string }; rules: { id: string; severity: string; title: string; condition: string; action: string; source: string; version: string; effective_from: string; owner: string; active: boolean }[] }
function SafetyRules() {
  const { data, wait } = useLoad<Rules>("/admin/rules");
  if (wait) return wait;
  return <section className="sheet stack"><h2>Safety rules</h2><Notice tone="amber">{data!.status}. The clinical lead must approve each limit, owner and review date before real patients are seen. The limits below are the ones in force now. Doctors change them on the Alert limits page, and every change is in the activity record.</Notice>
    <p className="small">Medication data: {data!.drug_source.name}, version {data!.drug_source.version}.</p>
    <div className="table-wrap"><table className="stackable"><thead><tr><th>Rule</th><th>Triggers when</th><th>Doctor is told to</th><th>Source</th></tr></thead><tbody>{data!.rules.map((r) => <tr key={r.id}><td><strong>{r.title}</strong><br /><span className="small muted">{words(r.severity)}, {r.id}, version {r.version}</span></td><td data-label="When">{r.condition}</td><td data-label="Action">{r.action}</td><td className="small muted" data-label="Source">{r.source}</td></tr>)}</tbody></table></div></section>;
}

// --- Problems, clinic, system ---
interface Problem { id: string; created_at: string; feature: string; severity: string; description: string; status: string; resolution: string; reported_by_name: string }
function Problems() {
  const { data, load, wait } = useLoad<Problem[]>("/admin/incidents");
  const { busy, go } = useAction();
  const [closing, setClosing] = useState<Problem | null>(null);
  const [text, setText] = useState("");
  if (wait) return wait;
  return <section className="sheet"><header><h2>Reported problems</h2></header>{!data!.length ? <p className="empty">Nothing has been reported.</p> : <ul className="lines">{data!.map((i) => <li key={i.id} className="row between top"><div><strong>{words(i.feature)}</strong> <span className={`tag ${i.severity === "critical" || i.severity === "high" ? "amber" : ""}`}>{words(i.severity)}</span><p>{i.description}</p><p className="small muted">{i.reported_by_name}, {dateTime(i.created_at)}{i.resolution && `. Closed: ${i.resolution}`}</p></div>{i.status === "open" ? <Button small onClick={() => setClosing(i)}>Close</Button> : <span className="tag">Closed</span>}</li>)}</ul>}
    {closing && <Dialog title="Close this report" onClose={() => setClosing(null)}><form className="stack" onSubmit={(e) => { e.preventDefault(); go("c", async () => { await api(`/admin/incidents/${closing.id}/close`, { body: { resolution: text } }); setClosing(null); setText(""); await load(); }); }}><TextArea label="What was done" required minLength={5} value={text} onValue={setText} /><Button type="submit" kind="primary" busy={!!busy}>Close report</Button></form></Dialog>}</section>;
}

interface ClinicData { clinic: Record<"name" | "city" | "district" | "state" | "country" | "address" | "phone" | "timezone" | "hfr_id" | "privacy_notice_version", string>; subscription: { plan: string; status: string; payment_state: string; period_end: string | null } }
function ClinicSettings() {
  const { data, wait } = useLoad<ClinicData>("/admin/clinic");
  return wait ?? <ClinicForm data={data!} />;
}
function ClinicForm({ data }: { data: ClinicData }) {
  const { me, reload } = useMe();
  const { busy, go } = useAction();
  const [c, setC] = useState(data.clinic);
  const [s, setS] = useState(data.subscription);
  const [reason, setReason] = useState("");
  const field = (k: keyof typeof c, label: string, hint?: string): ReactNode => <TextField key={k} label={label} hint={hint} value={c[k]} onValue={(v) => setC({ ...c, [k]: v })} />;
  return <div className="columns">
    <section className="sheet"><header><h2>Clinic</h2></header><form className="stack" onSubmit={(e) => { e.preventDefault(); go("c", async () => { await api("/admin/clinic", { method: "PATCH", body: c }); await reload(); }, "Saved."); }}>{field("name", "Clinic name")}{field("address", "Address")}<div className="grid2">{field("city", "Town or city", "New patients start with this place.")}{field("district", "District")}<StateField value={c.state} onValue={(v) => setC({ ...c, state: v })} />{field("country", "Country")}</div>{field("phone", "Phone", "Shown on printouts and reminders.")}{field("timezone", "Time zone")}{field("hfr_id", "Health Facility Registry ID", "Optional.")}{field("privacy_notice_version", "Privacy notice version", "Change this when you issue a new notice. Patients are then shown as needing it.")}<div><Button type="submit" kind="primary" busy={busy === "c"}>Save clinic</Button></div></form></section>
    <div className="stack loose">
      <section className="sheet"><header><h2>Subscription</h2></header><form className="stack" onSubmit={(e) => { e.preventDefault(); go("s", async () => { await api("/admin/subscription", { method: "PATCH", body: { status: s.status, payment_state: s.payment_state, period_end: s.period_end || null } }); await reload(); }, "Saved."); }}>
        <p className="small">Plan: {s.plan}. Billing is kept apart from patient records. Suspending never deletes or hides them.</p>
        <SelectField label="Status" value={s.status} onValue={(v) => setS({ ...s, status: v })} options={[["active", "Active"], ["suspended", "Suspended"]]} /><SelectField label="Payment" value={s.payment_state} onValue={(v) => setS({ ...s, payment_state: v })} options={[["not_required", "Not required"], ["paid", "Paid"], ["due", "Due"], ["overdue", "Overdue"]]} /><TextField label="Paid until" type="date" value={s.period_end ?? ""} onValue={(v) => setS({ ...s, period_end: v })} /><div><Button type="submit" busy={busy === "s"}>Save subscription</Button></div></form></section>
      {me.roles.includes("doctor") && <section className="sheet"><header><h2>Export all records</h2></header><form className="stack" onSubmit={(e) => { e.preventDefault(); go("x", async () => { download(`clinic-export-${today()}.json`, await api("/admin/export", { body: { reason } })); setReason(""); }); }}><p className="small">Downloads every patient record in one file that is not encrypted. The export is recorded in the activity record.</p><TextField label="Reason" required minLength={3} value={reason} onValue={setReason} /><div><Button type="submit" icon={<Download size={17} aria-hidden />} busy={busy === "x"}>Export</Button></div></form></section>}
    </div></div>;
}

interface SystemData { environment: string; database: string; database_ms: number; storage_mb: number; last_backup: string | null; mfa_required: boolean; ai: { provider: string; calls: number; failed: number; average_ms: number }; messages: { mode: string; by_status: Record<string, number> }; quality: { suggestions: Record<string, number>; lab_values: Record<string, number>; lab_corrected: number } }
function System() {
  const { data: d, wait } = useLoad<SystemData>("/admin/system");
  if (wait) return wait;
  const counts = (o: Record<string, number>) => Object.entries(o).map(([k, n]) => `${words(k)} ${n}`).join(", ") || "None yet";
  const table = (rows: [string, ReactNode][]) => <dl className="lines">{rows.map(([k, v]) => <div key={k} className="row between"><dt className="muted">{k}</dt><dd>{v}</dd></div>)}</dl>;
  return <div className="columns"><section className="sheet"><header><h2>System status</h2></header>{table([["Mode", words(d!.environment)], ["Database", `${d!.database}, ${d!.database_ms} ms`], ["Stored reports", `${d!.storage_mb} MB`], ["Last backup", d!.last_backup ?? <Unverified key="b">None yet</Unverified>], ["Two-step sign-in", d!.mfa_required ? "Required" : "Optional in development"], ["AI provider", d!.ai.provider === "builtin" ? "Demonstration pack (no AI model)" : d!.ai.provider], ["AI requests", `${d!.ai.calls}, ${d!.ai.failed} failed`], ["Average AI time", `${(d!.ai.average_ms / 1000).toFixed(1)} s`], ["Messages", d!.messages.mode === "simulate" ? "Simulated, nothing is sent" : "Live"], ["Message status", counts(d!.messages.by_status)]])}</section>
    <section className="sheet"><header><h2>Quality measures</h2></header>{table([["Decisions on suggestions", counts(d!.quality.suggestions)], ["Report values", counts(d!.quality.lab_values)], ["Report values corrected", d!.quality.lab_corrected]])}<p className="muted small" style={{ marginTop: 12 }}>These numbers show how the software is used. They do not prove that it is clinically safe.</p></section></div>;
}

const TABS = [["people", "People", People], ["audit", "Activity", Audit], ["knowledge", "Knowledge", Knowledge], ["rules", "Safety rules", SafetyRules], ["problems", "Problems", Problems], ["clinic", "Clinic", ClinicSettings], ["system", "System", System]] as const;
export default function Admin() {
  const { me } = useMe();
  const tabs = me.roles.includes("admin") ? TABS : TABS.filter(([k]) => k === "system" || k === "rules");
  const [tab, setTab] = useState<string>(tabs[0][0]);
  const Panel = tabs.find(([k]) => k === tab)![2];
  return <div className="page"><title>Administration | GP-AI</title><h1>Administration</h1><div className="tabs" role="tablist" aria-label="Administration">{tabs.map(([k, t]) => <button key={k} role="tab" aria-selected={tab === k} onClick={() => setTab(k)}>{t}</button>)}</div><Panel /></div>;
}
