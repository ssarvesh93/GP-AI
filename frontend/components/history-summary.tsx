"use client";
import { Check, FileText, RefreshCw } from "lucide-react";
import { useCallback, useEffect, useState } from "react";
import { api, errorText } from "@/lib/api";
import { onAsk } from "@/lib/connection";
import { dateTime, day } from "@/lib/format";
import type { HistorySummary } from "@/lib/types";
import { Button, Confirmed, Dialog, Notice, Spinner, Suggested } from "./ui";
import { useAction } from "./workspace/shared";

type Answer = { summary: HistorySummary | null };
const PARTS = [["problems", "Problems"], ["medicines_and_allergies", "Medicines and allergies"], ["results", "Results"], ["to_check", "Check with the patient"]] as const;

/** Asks for the stored summary. The server writes a new one only when the record has changed since. */
function Summary({ patientId }: { patientId: string }) {
  const { busy, go } = useAction();
  const [s, setS] = useState<HistorySummary | null>(null);
  const [error, setError] = useState("");
  const load = useCallback((refresh = false) => api<Answer>(`/patients/${patientId}/summary`, { body: { refresh } }).then((r) => { setS(r.summary); setError(""); }), [patientId]);
  useEffect(() => { load().catch((e) => setError(errorText(e))); }, [load]);
  if (error) return <Notice tone="amber" role="alert">{error}</Notice>;
  if (!s) return <p role="status" className="row muted"><Spinner /> Reading the whole record. This can take up to a minute.</p>;
  const c = s.content;
  return <div className="stack">
    <div className="row"><Suggested>{s.provider === "builtin" ? "Demonstration summary, not AI" : "Written by AI"}</Suggested>{s.reviewed_at && <Confirmed>Read by {s.reviewed_by_name}</Confirmed>}<span className="muted small">{dateTime(s.created_at)}</span></div>
    <p>{c.overview}</p>
    {PARTS.map(([k, title]) => c[k].length > 0 && <section key={k}><h3>{title}</h3><ul className="dots">{c[k].map((t, i) => <li key={i}>{t}</li>)}</ul></section>)}
    {c.visits.length > 0 && <section><h3>Visits</h3><ul className="lines">{c.visits.map((v, i) => <li key={i}><span className="muted small">{/^\d{4}-\d\d-\d\d$/.test(v.date) ? day(v.date) : v.date}</span><br />{v.text}</li>)}</ul></section>}
    <p className="muted small">Made from everything recorded for this patient. It can contain mistakes, so check the record before you rely on it.</p>
    <div className="row">
      {!s.reviewed_at && <Button small icon={<Check size={16} aria-hidden />} busy={busy === "r"} onClick={() => go("r", async () => setS((await api<Answer>(`/patients/${patientId}/summary/${s.id}/review`, { method: "POST" })).summary))}>I have read this</Button>}
      <Button small kind="quiet" icon={<RefreshCw size={15} aria-hidden />} busy={busy === "a"} onClick={() => go("a", () => load(true))}>Write it again</Button>
    </div>
  </div>;
}

export function HistorySummaryCard({ patientId }: { patientId: string }) {
  const [open, setOpen] = useState(false);
  return <section className="sheet stack"><div className="row between"><div><h2>Summary of the whole history</h2>{!open && <p className="muted small">All visits, medicines and results in one short read.</p>}</div>
    <Button icon={<FileText size={17} aria-hidden />} aria-expanded={open} onClick={() => setOpen(!open)}>{open ? "Hide" : "Show summary"}</Button></div>{open && <Summary patientId={patientId} />}</section>;
}

export function HistorySummaryButton({ patientId }: { patientId: string }) {
  const [open, setOpen] = useState(false);
  useEffect(() => onAsk((what) => { if (what === "summary") setOpen(true); if (what === "close-summary") setOpen(false); }), []);
  return <><Button small kind="quiet" icon={<FileText size={15} aria-hidden />} onClick={() => setOpen(true)}>Patient summary</Button>{open && <Dialog large title="Summary of the whole history" onClose={() => setOpen(false)}><Summary patientId={patientId} /></Dialog>}</>;
}
