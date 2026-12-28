"use client";
import { Check, Flag, Pencil, RotateCcw, Sparkles, X } from "lucide-react";
import { useState } from "react";
import { dateTime } from "@/lib/format";
import type { Evidence, Suggestion, SuggestionState } from "@/lib/types";
import { Button, Confirmed, Dialog, Notice, Suggested, TextArea } from "../ui";
import { type StepProps, useAction } from "./shared";

const STRENGTH = { stronger: "Several recorded findings fit", partial: "Some recorded findings fit", limited: "Little recorded evidence yet" } as const;
const DECISION: Record<SuggestionState, string> = { pending: "", accepted: "Accepted by you", modified: "Changed by you", rejected: "Rejected", incorrect: "Marked incorrect" };

function Bits({ label, items }: { label: string; items?: string[] }) {
  return items?.length ? <p className="small"><strong>{label}:</strong> {items.join(", ")}</p> : null;
}

function Card({ s, w, evidence, locked }: { s: Suggestion; w: StepProps["w"]; evidence: Evidence[]; locked: boolean }) {
  const { busy, go } = useAction();
  const [edit, setEdit] = useState<string | null>(null);
  const [wrong, setWrong] = useState<string | null>(null);
  const [why, setWhy] = useState(false);
  const c = s.content;
  const title = c.condition ?? c.text ?? "";
  const refs = evidence.filter((e) => c.evidence_refs.includes(e.ref));
  const decide = (action: SuggestionState, extra: object = {}) => go(s.id, () => w.act(`/suggestions/${s.id}`, { body: { action, ...extra } })).then((ok) => { if (ok) { setEdit(null); setWrong(null); } });
  const kept = s.action === "accepted" || s.action === "modified", off = s.action === "rejected" || s.action === "incorrect";
  return (
    <li className={`pencil-box stack tight ${kept ? "accepted" : ""} ${off ? "off" : ""}`}>
      <div className="row between top"><h3>{s.modified_text || title}</h3>{kept ? <Confirmed>{DECISION[s.action]}</Confirmed> : off ? <span className="tag">{DECISION[s.action]}</span> : c.evidence_strength && <span className="muted small">{STRENGTH[c.evidence_strength]}</span>}</div>
      {s.action === "modified" && <p className="muted small">Suggested as: {title}</p>}
      <p className="small">{c.rationale ?? c.reason}</p>
      <Bits label="Fits" items={c.supporting} /><Bits label="Does not fit" items={c.against} /><Bits label="Still missing" items={c.missing} />
      <div><button className="btn quiet small" style={{ paddingLeft: 0 }} aria-expanded={why} onClick={() => setWhy(!why)}>{why ? "Hide source" : refs.length ? `Why? See ${refs.length === 1 ? "the source" : `${refs.length} sources`}` : "Why? No source found"}</button>
        {why && (refs.length ? <ul className="stack tight">{refs.map((e) => <li key={e.ref} className="notice"><div className="small"><strong>{e.title}</strong><br />{e.content}<br /><span className="muted">{e.publisher}, version {e.version}. {e.approved ? "Approved by a doctor in this clinic." : "Not yet approved by a doctor."}{e.review_overdue && " Review is overdue."}</span></div></li>)}</ul>
          : <p className="small">No passage in the clinic’s knowledge library supports this item. Rely on your own judgment and references.</p>)}</div>
      {!locked && edit === null && wrong === null && (s.action === "pending" ? <div className="row">
        <Button small busy={!!busy} icon={<Check size={16} aria-hidden />} onClick={() => decide("accepted")}>Accept</Button>
        <Button small kind="quiet" disabled={!!busy} icon={<Pencil size={15} aria-hidden />} onClick={() => setEdit(title)}>Change</Button>
        <Button small kind="quiet" disabled={!!busy} icon={<X size={16} aria-hidden />} onClick={() => decide("rejected")}>Reject</Button>
        <Button small kind="quiet" disabled={!!busy} icon={<Flag size={15} aria-hidden />} onClick={() => setWrong("")}>Incorrect</Button>
      </div> : <div><Button small kind="quiet" busy={!!busy} icon={<RotateCcw size={15} aria-hidden />} onClick={() => decide("pending")}>Undo</Button></div>)}
      {edit !== null && <form className="row" onSubmit={(e) => { e.preventDefault(); decide("modified", { modified_text: edit }); }}><input className="input grow" style={{ minWidth: 180 }} aria-label="Your wording" required maxLength={2000} autoFocus value={edit} onChange={(e) => setEdit(e.target.value)} /><Button small type="submit" busy={!!busy}>Save</Button><Button small kind="quiet" onClick={() => setEdit(null)}>Cancel</Button></form>}
      {wrong !== null && <form className="row" onSubmit={(e) => { e.preventDefault(); decide("incorrect", { note: wrong }); }}><input className="input grow" style={{ minWidth: 180 }} aria-label="What is wrong with it?" placeholder="What is wrong with it?" maxLength={1000} autoFocus value={wrong} onChange={(e) => setWrong(e.target.value)} /><Button small type="submit" busy={!!busy}>Mark incorrect</Button><Button small kind="quiet" onClick={() => setWrong(null)}>Cancel</Button></form>}
    </li>
  );
}

const GROUPS = [["red_flag", "Warning features"], ["differential", "Conditions to consider"], ["investigation", "Tests to consider"], ["management", "Management to consider"]] as const;

export function AssessmentStep({ w, ws, values, locked }: StepProps) {
  const { busy, go } = useAction();
  const [copy, setCopy] = useState(false);
  const r = ws.reasoning, last = ws.ai.reasoning;
  const accepted = r?.suggestions.filter((s) => s.kind === "differential" && (s.action === "accepted" || s.action === "modified")).map((s) => s.modified_text || s.content.condition!) ?? [];
  const run = () => go("run", () => w.act("/reasoning", { method: "POST" }));
  return (
    <div className="stack loose">
      <section className="sheet stack">
        <TextArea label="Your working diagnosis" hint="Only you can fill this in. Suggestions never change it." rows={3} maxLength={20000} disabled={locked} value={values.assessment} onValue={(v) => w.setField("assessment", v)} />
        {!locked && accepted.length > 0 && !values.assessment.trim() && <div><Button small onClick={() => setCopy(true)}>Start from the conditions you accepted</Button></div>}
      </section>
      <section className="sheet stack">
        <div className="row between"><div><h2>Clinical reasoning</h2><p className="muted small">Possibilities for you to weigh, not diagnoses.</p></div>
          {!locked && <Button icon={<Sparkles size={17} aria-hidden />} busy={busy === "run"} disabled={!values.complaint.trim()} onClick={run}>{r ? "Review again" : "Review this case"}</Button>}</div>
        {busy === "run" && <p role="status" className="muted">Reviewing the recorded findings. This can take up to a minute.</p>}
        {last?.status === "failed" && !busy && <Notice tone="amber" role="status">The review did not finish. {last.error} {r ? "The previous review is shown below." : "Safety checks are still running, and you can continue without it."}</Notice>}
        {!r && !busy && last?.status !== "failed" && <p className="empty">{locked ? "Clinical reasoning was not used for this consultation." : values.complaint.trim() ? "Enter the history, vital signs and examination first for a more useful review." : "Enter the chief complaint first."}</p>}
        {r && <div className="stack" style={{ opacity: busy === "run" ? 0.5 : 1 }}>
          {r.outdated && !locked && <Notice tone="amber">The record has changed since this review. Review again before you rely on it.</Notice>}
          <div className="row"><Suggested>{r.provider === "builtin" ? "Demonstration pack, not an AI model" : "AI suggestions"}</Suggested><span className="muted small">{dateTime(r.at)}</span></div>
          <p>{r.output.problem_representation}</p>
          {!r.output.sufficient_information && <Notice>There is not enough recorded information to suggest conditions.</Notice>}
          {r.output.missing_information.length > 0 && <Notice tone="amber"><strong>Missing information:</strong> {r.output.missing_information.join(", ")}</Notice>}
          {GROUPS.map(([kind, title]) => { const items = r.suggestions.filter((s) => s.kind === kind); return items.length > 0 && <div key={kind} className="stack"><h3>{title}</h3><ul className="stack">{items.map((s) => <Card key={s.id + s.action} s={s} w={w} evidence={r.output.evidence} locked={locked} />)}</ul></div>; })}
          <p className="small"><strong>Uncertainty:</strong> {r.output.uncertainty}</p>
          <p className="muted small">{r.output.limitations} Source: {r.provider}, {r.model}.</p>
        </div>}
      </section>
      {copy && <Dialog title="Use as your working diagnosis?" onClose={() => setCopy(false)}><p className="note-text">{accepted.join("; ")}</p><p className="muted small">You can edit it afterwards.</p><div className="row"><Button kind="primary" onClick={() => { w.setField("assessment", accepted.join("; ")); setCopy(false); }}>Use this text</Button><Button onClick={() => setCopy(false)}>Cancel</Button></div></Dialog>}
    </div>
  );
}
