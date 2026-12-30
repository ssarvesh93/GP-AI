"use client";
import { Check, HelpCircle, MonitorSmartphone, Pencil, Plus, Sparkles, X } from "lucide-react";
import { useState } from "react";
import type { AnswerStatus, Question } from "@/lib/types";
import { Button, Confirmed, Field, Notice, SelectField, Suggested, TextArea, TextField, Unverified } from "../ui";
import { DeviceVoiceNotice } from "../voice-samples";
import { AskUntilComplete, InterviewResult } from "./interview";
import { type StepProps, useAction } from "./shared";

export const ANSWER: Record<AnswerStatus, string> = { unanswered: "Not answered yet", answered: "Answered", negative: "No", unknown: "Patient does not know", declined: "Patient declined" };

function Proposed({ q, w }: { q: Question; w: StepProps["w"] }) {
  const { busy, go } = useAction();
  const [text, setText] = useState<string | null>(null);
  const patch = (body: object) => go(q.id, () => w.act(`/questions/${q.id}`, { method: "PATCH", body }));
  return (
    <li className="pencil-box stack tight">
      {text === null ? <p><strong>{q.text}</strong></p> : <input className="input" aria-label="Edit question" value={text} maxLength={500} autoFocus onChange={(e) => setText(e.target.value)} />}
      {q.reason && <p className="small">{q.reason}</p>}
      <div className="row">
        <Button small busy={!!busy} icon={<Check size={16} aria-hidden />} onClick={() => patch({ status: "authorized", ...(text?.trim() ? { text } : {}) })}>Use this question</Button>
        {text === null && <Button small kind="quiet" icon={<Pencil size={15} aria-hidden />} onClick={() => setText(q.text)}>Edit</Button>}
        <Button small kind="quiet" icon={<X size={16} aria-hidden />} disabled={!!busy} onClick={() => patch({ status: "rejected" })}>Skip</Button>
      </div>
    </li>
  );
}

function Authorized({ q, w, locked }: { q: Question; w: StepProps["w"]; locked: boolean }) {
  const { busy, go } = useAction();
  const [answer, setAnswer] = useState(q.answer);
  const [open, setOpen] = useState(false);
  const patch = (body: object) => go(q.id, () => w.act(`/questions/${q.id}`, { method: "PATCH", body })).then((ok) => { if (ok) setOpen(false); });
  const answered = q.answer_status !== "unanswered";
  return (
    <li className="stack tight">
      <p><strong>{q.text}</strong></p>
      {answered && !open && <div className="row between">
        <p className="note-text">{q.answer_status === "answered" ? q.answer : ANSWER[q.answer_status]}</p>
        {q.answer_original && <p className="muted small">Translated into English. Typed as: {q.answer_original}</p>}
        <div className="row">{q.verified ? <Confirmed>Reviewed</Confirmed> : <Unverified>Patient’s answer, not reviewed</Unverified>}
          {!locked && !q.verified && <Button small busy={!!busy} icon={<Check size={16} aria-hidden />} onClick={() => patch({ verified: true })}>Confirm</Button>}
          {!locked && <Button small kind="quiet" onClick={() => { setAnswer(q.answer); setOpen(true); }}>Change</Button>}</div>
      </div>}
      {!locked && (!answered || open) && (
        <form className="stack tight" onSubmit={(e) => { e.preventDefault(); if (answer.trim()) patch({ answer_status: "answered", answer }); }}>
          <div className="row"><input className="input grow" style={{ minWidth: 180 }} aria-label={`Answer to: ${q.text}`} placeholder="Type the answer" value={answer} maxLength={2000} onChange={(e) => setAnswer(e.target.value)} /><Button type="submit" busy={!!busy} disabled={!answer.trim()}>Save answer</Button></div>
          <div className="row"><span className="muted small">or</span>
            {(["negative", "unknown", "declined"] as const).map((s) => <Button key={s} small disabled={!!busy} onClick={() => patch({ answer_status: s, answer: "" })}>{ANSWER[s]}</Button>)}
            {open && <Button small kind="quiet" disabled={!!busy} onClick={() => patch({ answer_status: "unanswered" })}>Clear answer</Button>}
            {!answered && <Button small kind="quiet" disabled={!!busy} onClick={() => patch({ status: "rejected" })}>Remove</Button>}
          </div>
        </form>
      )}
      {locked && !answered && <p className="muted small">{ANSWER.unanswered}</p>}
    </li>
  );
}

export function HistoryStep({ w, ws, values, locked }: StepProps) {
  const { busy, go } = useAction();
  const [own, setOwn] = useState("");
  const proposed = ws.questions.filter((q) => q.status === "proposed");
  const authorized = ws.questions.filter((q) => q.status === "authorized");
  const waiting = authorized.filter((q) => q.answer_status === "unanswered");
  const unread = authorized.filter((q) => q.answer_status !== "unanswered" && !q.verified);
  const ai = ws.ai.history;
  return (
    <div className="stack loose">
      <section className="sheet"><header><h2>Complaint and history</h2></header>
        <div className="grid2">
          <TextField wide label="Chief complaint" placeholder="For example: fever and cough" maxLength={500} disabled={locked} value={values.complaint} onValue={(v) => w.setField("complaint", v)} />
          <Field label="For how long">{(p) => <input className="input" type="number" min={0} max={999} inputMode="numeric" disabled={locked} {...p} value={values.duration_value ?? ""} onChange={(e) => w.setField("duration_value", e.target.value === "" ? null : Math.min(999, Math.max(0, Math.trunc(Number(e.target.value)))))} />}</Field>
          <SelectField label="Unit" disabled={locked} value={values.duration_unit} onValue={(v) => w.setField("duration_unit", v)} options={["hours", "days", "weeks", "months", "years"].map((u) => [u, u] as const)} />
          <TextArea label="History" hint="Write what the patient reports, including important negatives." maxLength={20000} disabled={locked} value={values.history} onValue={(v) => w.setField("history", v)} />
        </div>
      </section>
      <section className="sheet stack">
        <div className="row between"><div><h2>Questions to ask</h2><p className="muted small">Nothing is asked until you allow it.</p></div>
          {!locked && <div className="row"><AskUntilComplete w={w} ws={ws} /><Button icon={<Sparkles size={17} aria-hidden />} busy={busy === "suggest"} disabled={!values.complaint.trim()} onClick={() => go("suggest", () => w.act("/questions/suggest", { method: "POST" }))}>Suggest missing questions</Button></div>}</div>
        <InterviewResult ws={ws} />
        {busy === "suggest" && <p role="status" className="muted">Looking for gaps in the history. This can take up to a minute.</p>}
        {ai?.status === "failed" && !busy && <Notice tone="amber" role="status">No suggestions this time. {ai.error} You can keep working and add your own questions.</Notice>}
        {ai?.status === "ok" && !proposed.length && !busy && !locked && <p className="muted small">No more suggestions for what is recorded so far.</p>}
        {!locked && proposed.length > 0 && <><div><Suggested>{ai?.provider === "builtin" ? "Suggested by the demonstration pack" : "Suggested by AI"}</Suggested></div><ul className="stack">{proposed.map((q) => <Proposed key={q.id} q={q} w={w} />)}</ul></>}
        {authorized.length > 0 && <>
          <div className="row between"><h3>{ws.interview ? "Questions and answers" : "Questions you chose"}</h3>{!locked && unread.length > 1 && <Button small icon={<Check size={16} aria-hidden />} busy={busy === "all"} onClick={() => go("all", async () => { for (const q of unread) await w.act(`/questions/${q.id}`, { method: "PATCH", body: { verified: true } }); }, "Answers confirmed.")}>I have read these {unread.length} answers, confirm all</Button>}{!locked && waiting.length > 0 && <Button small icon={<MonitorSmartphone size={16} aria-hidden />} busy={busy === "mode"} onClick={() => go("mode", () => w.act("/question-mode", { body: { on: true } }))}>Let the patient answer on this screen</Button>}</div>
          {!locked && waiting.length > 0 && <DeviceVoiceNotice />}
          <ul className="lines">{authorized.map((q) => <Authorized key={q.id + q.answer_status + q.answer} q={q} w={w} locked={locked} />)}</ul></>}
        {!locked && <form className="row" onSubmit={(e) => { e.preventDefault(); if (own.trim().length > 2) go("own", () => w.act("/questions", { body: { text: own } })).then((ok) => { if (ok) setOwn(""); }); }}>
          <input className="input grow" style={{ minWidth: 200 }} aria-label="Add your own question" placeholder="Add your own question" maxLength={500} value={own} onChange={(e) => setOwn(e.target.value)} />
          <Button type="submit" busy={busy === "own"} icon={<Plus size={17} aria-hidden />}>Add</Button>
        </form>}
        {locked && !authorized.length && <p className="empty"><HelpCircle size={15} aria-hidden /> No extra questions were asked.</p>}
      </section>
    </div>
  );
}
