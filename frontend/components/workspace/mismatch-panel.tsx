"use client";
import { AlertTriangle, RotateCcw, Sparkles } from "lucide-react";
import { useCallback, useEffect, useRef, useState } from "react";
import { api, errorText } from "@/lib/api";
import { time } from "@/lib/format";
import type { Mismatch, Mismatches, Workspace } from "@/lib/types";
import { useMe } from "../session";
import { Button, Notice, Spinner, Suggested } from "../ui";
import { type StepProps, useAction } from "./shared";

const QUIET_FOR = 8_000;

function Body({ m }: { m: Mismatch }) {
  return <><p className="small">{m.detail}</p>{m.based_on.length > 0 && <p className="small"><strong>Based on:</strong> {m.based_on.join("; ")}</p>}<p className="small"><strong>{m.consider}</strong></p></>;
}

function AiItem({ m, w, locked }: { m: NonNullable<Mismatches["ai"]>["items"][number]; w: StepProps["w"]; locked: boolean }) {
  const { busy, go } = useAction();
  const answer = (action: string) => go(action, () => w.act(`/suggestions/${m.id}`, { body: { action } }));
  if (m.action !== "pending") return <li className="pencil-box off row between small"><span>{m.title}. {m.action === "accepted" ? "You agreed." : "You dismissed this."}</span>{!locked && <Button small kind="quiet" busy={!!busy} icon={<RotateCcw size={15} aria-hidden />} onClick={() => answer("pending")}>Undo</Button>}</li>;
  return <li className="pencil-box stack tight"><h3 className="row" style={{ gap: 7 }}>{m.severity === "important" && <AlertTriangle size={17} aria-hidden />}<span>{m.title}</span></h3><Body m={m} />
    {!locked && <div className="row"><Button small busy={busy === "accepted"} onClick={() => answer("accepted")}>I agree</Button><Button small kind="quiet" busy={busy === "rejected"} onClick={() => answer("rejected")}>Dismiss</Button></div>}</li>;
}

/** Points out medicines, diagnoses, findings and reports that do not fit together. It never changes the plan. */
export function MismatchPanel({ ws, w, locked }: { ws: Workspace; w: StepProps["w"]; locked: boolean }) {
  const { me, creditOut } = useMe();
  const { fixed, ai, worth_checking, ai_error } = ws.mismatches;
  const [busy, setBusy] = useState(false);
  const [error, setError] = useState("");
  const id = ws.encounter.id, { refresh } = w;
  const canAsk = !locked && worth_checking && me.features.mismatch_check && creditOut !== "all" && creditOut !== "text";

  const check = useCallback(async () => {
    setBusy(true); setError("");
    // Not through the saving queue, because typing must go on being saved while the AI thinks.
    try { await api(`/encounters/${id}/mismatches`, { method: "POST" }); } catch (e) { setError(errorText(e)); }
    await refresh().catch(() => {});
    setBusy(false);
  }, [id, refresh]);

  // The AI looks again by itself when the diagnosis, a medicine or a report changes, once for each change and only after the typing has stopped.
  const plan = JSON.stringify([ws.encounter.assessment.trim(), ws.orders.map((o) => [o.drug, o.strength, o.dose, o.frequency]), ws.documents.map((d) => d.analysis?.at), ws.labs.filter((l) => l.status === "confirmed").map((l) => [l.analyte_key, l.value_text])]);
  const looked = useRef(ai || locked ? plan : "");
  useEffect(() => {
    if (!canAsk || busy || me.ai_provider === "builtin" || w.state !== "saved" || looked.current === plan) return;
    const timer = setTimeout(() => { looked.current = plan; check(); }, QUIET_FOR);
    return () => clearTimeout(timer);
  }, [busy, canAsk, check, me.ai_provider, plan, w.state]);

  const open = ai?.items.filter((m) => m.action === "pending") ?? [];
  if (locked && !fixed.length && !ai?.items.length) return null;
  return <section className="sheet stack" aria-label="Does it fit together">
    <div><h2>Does it fit together?</h2><p className="muted small">Compares the medicines, the diagnosis, the findings and the reports.</p></div>
    <div aria-live="polite" className="stack">
      {fixed.length > 0 && <ul className="stack">{fixed.map((m) => <li key={m.title} className="alert important stack tight"><h3>{m.title}</h3><Body m={m} /></li>)}</ul>}
      {ai && ai.items.length > 0 && <div className="stack tight"><div className="row between"><Suggested>Noticed by AI</Suggested><span className="muted small">{time(ai.at)}</span></div><ul className="stack">{ai.items.map((m) => <AiItem key={m.id} m={m} w={w} locked={locked} />)}</ul></div>}
      {busy && <p className="row muted small"><Spinner size={15} /> AI is checking the plan.</p>}
      {!busy && !fixed.length && !open.length && <p className="small">{!worth_checking ? "Enter a diagnosis or a medicine, and the check starts by itself." : ai && !ai.outdated ? "Nothing stands out. This does not prove that the plan is right." : "The fixed checks found nothing."}</p>}
    </div>
    {(error || ai_error) && !busy && !creditOut && <Notice tone="amber">The AI check did not finish. {error || ai_error}</Notice>}
    {canAsk && !busy && <div className="row"><Button small icon={<Sparkles size={15} aria-hidden />} onClick={() => { looked.current = plan; check(); }}>{ai ? "Check again with AI" : "Check with AI"}</Button>{ai?.outdated && <span className="muted small">The record changed after the last AI check.</span>}</div>}
  </section>;
}
