"use client";
import { Check, CircleAlert, History, Lock, Printer, RotateCcw, Send } from "lucide-react";
import { useEffect, useState } from "react";
import { api, errorText } from "@/lib/api";
import { CHANNELS, dateTime, day, words } from "@/lib/format";
import type { Channel, Note, Workspace } from "@/lib/types";
import { Button, Confirmed, Dialog, Loading, Notice, TextArea, Unverified } from "../ui";
import { type StepProps, useAction } from "./shared";

export const SECTIONS = {
  soap: { title: "SOAP note", labels: { subjective: "Subjective", objective: "Objective", assessment: "Assessment", plan: "Plan" } },
  instructions: { title: "Patient instructions", labels: { summary: "Your visit", what_to_do: "What to do", tests: "Tests", medicines: "Medicines", when_to_seek_help: "When to get help quickly", follow_up: "Follow-up" } },
} as const;
type Kind = keyof typeof SECTIONS;

function NoteEditor({ kind, note, w, locked, onDirty }: { kind: Kind; note: Note; w: StepProps["w"]; locked: boolean; onDirty: (dirty: boolean) => void }) {
  const { busy, go } = useAction();
  const [content, setContent] = useState(note.content);
  const { title, labels } = SECTIONS[kind];
  const dirty = Object.keys(content).some((k) => content[k] !== note.content[k]);
  useEffect(() => { onDirty(dirty); return () => onDirty(false); }, [dirty, onDirty]);
  const save = () => w.act(`/notes/${kind}`, { method: "PUT", body: { content } });
  return (
    <section className="sheet stack">
      <div className="row between"><h2>{title}</h2>{note.status === "approved" && !dirty ? <Confirmed>Approved by {note.approved_by_name}</Confirmed> : <Unverified>Draft, needs your approval</Unverified>}</div>
      {kind === "instructions" && !content.when_to_seek_help.trim() && <Notice tone="amber">Add the warning signs that should bring this patient back quickly. GP-AI leaves this for you to write.</Notice>}
      {Object.entries(labels).map(([k, label]) => locked ? <div key={k}><h3>{label}</h3><p className="note-text">{content[k] || "Not recorded"}</p></div>
        : <TextArea key={k} label={label} value={content[k] ?? ""} maxLength={20000} onValue={(v) => setContent({ ...content, [k]: v })} />)}
      {!locked && <div className="row">
        {(note.status !== "approved" || dirty) && <Button kind="primary" icon={<Check size={17} aria-hidden />} busy={busy === "approve"} onClick={() => go("approve", async () => { if (dirty) await save(); await w.act(`/notes/${kind}/approve`, { method: "POST" }); }, `${title} approved.`)}>Approve {kind === "soap" ? title : "patient instructions"}</Button>}
        {dirty && <Button busy={busy === "save"} onClick={() => go("save", save, "Saved.")}>Save without approving</Button>}
      </div>}
    </section>
  );
}

function Reminders({ ws, w }: { ws: Workspace; w: StepProps["w"] }) {
  const { busy, go } = useAction();
  const e = ws.encounter;
  const allowed = (Object.keys(CHANNELS) as Channel[]).filter((c) => ws.patient.contact_permissions[c]);
  const label: Record<string, string> = { simulated: "Simulated, not really sent", sending: "Sending" };
  return (
    <section className="sheet stack">
      <h2>Follow-up reminder</h2>
      {!e.follow_up_date ? <p className="empty">No follow-up date was set.</p> : <>
        <p>Follow-up on {day(e.follow_up_date)}. The reminder goes out at 10 am the day before and contains no medical details.</p>
        {allowed.length === 0 ? <Notice>This patient has not agreed to reminders on any channel. You can change this on their profile.</Notice>
          : <div className="row">{allowed.map((c) => <Button key={c} busy={busy === c} icon={<Send size={16} aria-hidden />} onClick={() => go(c, () => w.act("/reminders", { body: { channel: c } }), "Reminder scheduled.")}>Schedule by {CHANNELS[c]}{ws.patient.preferred_channel === c && " (preferred)"}</Button>)}</div>}
      </>}
      {e.follow_up_date && ws.reminder_options.filter((o) => allowed.includes(o.channel) && o.problem).map((o) => <p key={o.channel} className="small muted">{CHANNELS[o.channel]}: {o.problem}</p>)}
      {ws.messages.length > 0 && <ul className="lines">{ws.messages.map((m) => <li key={m.id} className="row between top">
        <div><strong>{CHANNELS[m.channel]}</strong>, {dateTime(m.sent_at ?? m.send_at)}<p className="small muted">{m.body}</p>{m.error && <p className="small">{m.error}</p>}</div>
        <div className="row"><span className={`tag ${m.status === "sent" ? "green" : m.status === "failed" ? "red" : ""}`}>{label[m.status] ?? words(m.status)}</span>
          {m.status === "scheduled" && <Button small kind="quiet" onClick={() => go(m.id, () => w.act(`/reminders/${m.id}/cancel`, { method: "POST" }))}>Cancel</Button>}
          {m.status === "failed" && <Button small busy={busy === m.id} onClick={() => go(m.id, () => w.act(`/reminders/${m.id}/retry`, { method: "POST" }))}>Try again</Button>}</div>
      </li>)}</ul>}
    </section>
  );
}

function Versions({ id, onClose }: { id: string; onClose: () => void }) {
  const [rows, setRows] = useState<{ id: string; number: number; created_at: string; author_name: string; reason: string; snapshot: { notes: { soap: Note } } }[] | null>(null);
  const [error, setError] = useState("");
  useEffect(() => { api<NonNullable<typeof rows>>(`/encounters/${id}/versions`).then(setRows).catch((e) => setError(errorText(e))); }, [id]);
  return <Dialog large title="Finalized versions" onClose={onClose}>{error && <Notice tone="red">{error}</Notice>}{!rows && !error && <Loading />}{rows?.slice().reverse().map((v) => (
    <details key={v.id} open={v.number === rows.length}><summary><strong>Version {v.number}</strong>, {dateTime(v.created_at)}, {v.author_name}{v.reason && `. Reason for change: ${v.reason}`}</summary>
      {Object.entries(SECTIONS.soap.labels).map(([k, label]) => <div key={k} style={{ marginTop: 10 }}><h3>{label}</h3><p className="note-text">{v.snapshot.notes.soap.content[k]}</p></div>)}</details>))}</Dialog>;
}

export function SignOffStep({ w, ws }: StepProps) {
  const { busy, go } = useAction();
  const [dirty, setDirty] = useState<Record<string, boolean>>({});
  const [amending, setAmending] = useState(false);
  const [reason, setReason] = useState("");
  const [versions, setVersions] = useState(false);
  const [onSoap] = useState(() => (d: boolean) => setDirty((x) => ({ ...x, soap: d })));
  const [onInstructions] = useState(() => (d: boolean) => setDirty((x) => ({ ...x, instructions: d })));
  const { status, id } = ws.encounter;
  const todo = status === "draft" ? ws.blockers : ws.note_blockers;
  const unreviewed = ws.questions.filter((q) => q.status === "authorized" && q.answer_status !== "unanswered" && !q.verified).length;
  const labs = ws.labs.filter((l) => l.status === "proposed").length;
  const editing = Object.values(dirty).some(Boolean);
  return (
    <div className="stack loose">
      <section className="sheet stack">
        {status === "draft" && <>
          <div><h2>{ws.encounter.amendment_reason ? "Amend and sign off" : "Review and sign off"}</h2><p className="muted small">GP-AI drafts the note and patient instructions from what you recorded. You edit and approve both.</p></div>
          {ws.encounter.amendment_reason && <Notice tone="pen">Reason for amendment: {ws.encounter.amendment_reason}. The earlier version is kept.</Notice>}
          {todo.length > 0 && <div><h3>Before you continue</h3><ul>{todo.map((t) => <li key={t} className="row" style={{ gap: 8 }}><CircleAlert size={16} color="var(--amber)" aria-hidden />{t}</li>)}</ul></div>}
          {(unreviewed > 0 || labs > 0) && <Notice tone="amber">{[unreviewed && `${unreviewed} patient answer${unreviewed > 1 ? "s" : ""}`, labs && `${labs} report value${labs > 1 ? "s" : ""}`].filter(Boolean).join(" and ")} not reviewed yet. Unreviewed items stay out of the note.</Notice>}
          <div><Button kind="primary" disabled={todo.length > 0} busy={busy === "review"} onClick={() => go("review", () => w.act("/review", { method: "POST" }))}>Prepare the note</Button></div>
        </>}
        {status === "under_review" && <>
          <h2>Check, approve, finalize</h2>
          {todo.length > 0 ? <ul>{todo.map((t) => <li key={t} className="row" style={{ gap: 8 }}><CircleAlert size={16} color="var(--amber)" aria-hidden />{t}</li>)}</ul> : <p>Both documents are approved. Finalizing locks this record.</p>}
          <div className="row"><Button kind="primary" icon={<Lock size={17} aria-hidden />} disabled={todo.length > 0 || editing} busy={busy === "final"} onClick={() => go("final", () => w.act("/finalize", { method: "POST" }), "Consultation finalized.")}>Finalize consultation</Button>
            <Button icon={<RotateCcw size={17} aria-hidden />} disabled={editing} busy={busy === "back"} onClick={() => go("back", () => w.act("/reopen", { method: "POST" }))}>Return to draft</Button></div>
          {editing && <p className="muted small">Approve or save your edits below first.</p>}
        </>}
        {status === "finalized" && <>
          <Notice tone="green"><strong>Finalized</strong> by {ws.encounter.finalized_by_name} on {dateTime(ws.encounter.finalized_at!)}. This record is locked.</Notice>
          <div className="row"><a className="btn primary" href={`/print/${id}?doc=instructions`} target="_blank"><Printer size={17} aria-hidden />Print for patient</a><a className="btn" href={`/print/${id}?doc=case`} target="_blank"><Printer size={17} aria-hidden />Print case sheet</a>
            <Button icon={<History size={17} aria-hidden />} onClick={() => setVersions(true)}>Versions</Button><Button onClick={() => setAmending(true)}>Amend</Button></div>
        </>}
      </section>
      {status === "finalized" && <Reminders ws={ws} w={w} />}
      {status !== "draft" && (["soap", "instructions"] as const).map((k) => ws.notes[k] && <NoteEditor key={ws.notes[k].id + JSON.stringify(ws.notes[k].content)} kind={k} note={ws.notes[k]} w={w} locked={status === "finalized"} onDirty={k === "soap" ? onSoap : onInstructions} />)}
      {versions && <Versions id={id} onClose={() => setVersions(false)} />}
      {amending && <Dialog title="Amend this consultation" onClose={() => setAmending(false)}><form className="stack" onSubmit={(e) => { e.preventDefault(); go("amend", () => w.act("/amend", { body: { reason } })).then((ok) => { if (ok) { setAmending(false); setReason(""); } }); }}>
        <p>The finalized version is kept. Scheduled reminders are cancelled. You will approve and finalize again.</p><TextArea label="Reason for the change" required minLength={3} maxLength={500} value={reason} onValue={setReason} /><Button type="submit" kind="primary" busy={busy === "amend"}>Start amendment</Button></form></Dialog>}
    </div>
  );
}
