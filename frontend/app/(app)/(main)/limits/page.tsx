"use client";
import { RotateCcw } from "lucide-react";
import { useCallback, useEffect, useState } from "react";
import { useMe } from "@/components/session";
import { Button, Dialog, Loading, Notice, TextField } from "@/components/ui";
import { useAction } from "@/components/workspace/shared";
import { api, errorText } from "@/lib/api";
import { dateTime, VITALS } from "@/lib/format";
import type { Severity, VitalKey } from "@/lib/types";

interface Limit { key: string; vital: VitalKey; label: string; unit: string; default: number; min: number; max: number; above: boolean; severity: Severity; step: number; value: number; changed: { by: string; at: string; reason: string } | null }
interface Limits { status: string; limits: Limit[]; history: { id: string; label: string; unit: string; value: number; reason: string; by: string; at: string; ended_by: string; ended_at: string | null }[] }
type Change = { limit: Limit; to: number };

/** Later or fewer alerts than the default. */
const looser = (l: Limit, v: number) => (l.above ? v > l.default : v < l.default);

export default function AlertLimits() {
  const { me } = useMe();
  const { busy, go } = useAction();
  const [data, setData] = useState<Limits | null>(null);
  const [text, setText] = useState<Record<string, string>>({});
  const [error, setError] = useState("");
  const [saving, setSaving] = useState<Change[] | null>(null);
  const [reason, setReason] = useState("");
  const show = useCallback((d: Limits) => { setData(d); setText(Object.fromEntries(d.limits.map((l) => [l.key, String(l.value)]))); }, []);
  useEffect(() => { api<Limits>("/safety-limits").then(show).catch((e) => setError(errorText(e))); }, [show]);

  if (error) return <div className="page narrow"><Notice tone="red">{error}</Notice></div>;
  if (!data) return <Loading />;
  const problem = (l: Limit) => { const n = Number(text[l.key]); return text[l.key].trim() === "" || !Number.isFinite(n) || n < l.min || n > l.max ? `Choose from ${l.min} to ${l.max}.` : undefined; };
  const changes = data.limits.filter((l) => !problem(l) && Number(text[l.key]) !== l.value).map((l) => ({ limit: l, to: Number(text[l.key]) }));
  const wrong = data.limits.some(problem);
  const custom = data.limits.filter((l) => l.value !== l.default);
  const vitals = [...new Set(data.limits.map((l) => l.vital))];
  const save = () => go("save", async () => {
    show(await api<Limits>("/safety-limits", { method: "PUT", body: { reason, values: Object.fromEntries(saving!.map(({ limit, to }) => [limit.key, to === limit.default ? null : to])) } }));
    setSaving(null); setReason("");
  }, "Saved. Open consultations were checked again.");

  return <div className="page narrow"><title>Alert limits | GP-AI</title>
    <div><h1>Alert limits</h1><p className="muted">The numbers that decide when a vital sign raises an alert. A change applies to every doctor in {me.clinic.name}.</p></div>
    <Notice tone="amber">{data.status}. The clinical lead must approve these limits before real patients are seen. They are for patients aged 16 and over.</Notice>
    <form className="stack loose" onSubmit={(e) => { e.preventDefault(); if (!wrong && changes.length) setSaving(changes); }}>
      {vitals.map((v) => <section key={v} className="sheet"><header><h2>{VITALS[v].label}</h2></header><ul className="lines">{data.limits.filter((l) => l.vital === v).map((l) => <li key={l.key} className="limit">
        <div><strong>{l.label}</strong> <span className={`tag ${l.severity === "critical" ? "red" : "amber"}`}>{l.severity === "critical" ? "Critical" : "Important"}</span>
          <p className="muted small">Default: {l.default} {l.unit} or {l.above ? "above" : "below"}.{l.changed && ` Changed by ${l.changed.by}, ${dateTime(l.changed.at)}. Reason: ${l.changed.reason}`}</p></div>
        <div className="stack tight"><label className="row small" style={{ flexWrap: "nowrap" }}><span className="nowrap">Alert at</span><input className="input num" type="number" step={l.step} min={l.min} max={l.max} inputMode="decimal" style={{ width: 96 }} aria-label={`${l.label}, alert at`} aria-invalid={!!problem(l)}
          value={text[l.key]} onChange={(e) => setText({ ...text, [l.key]: e.target.value })} onWheel={(e) => e.currentTarget.blur()} /><span className="nowrap">{l.unit} or {l.above ? "above" : "below"}</span></label>
          {problem(l) && <span className="small limit-error" role="alert">{problem(l)}</span>}
          {text[l.key] !== String(l.default) && <div><Button small kind="quiet" icon={<RotateCcw size={15} aria-hidden />} onClick={() => setText({ ...text, [l.key]: String(l.default) })}>Reset to {l.default}</Button></div>}</div>
      </li>)}</ul></section>)}
      <div className="row"><Button type="submit" kind="primary" disabled={!changes.length || wrong}>{changes.length ? `Save ${changes.length === 1 ? "1 change" : `${changes.length} changes`}` : "No changes to save"}</Button>
        {custom.length > 0 && <Button icon={<RotateCcw size={17} aria-hidden />} onClick={() => setSaving(custom.map((l) => ({ limit: l, to: l.default })))}>Reset all to default</Button>}
        {(changes.length > 0 || wrong) && <Button kind="quiet" onClick={() => show(data)}>Cancel</Button>}</div>
    </form>
    <section className="sheet"><header><h2>Earlier and present changes</h2></header>{!data.history.length ? <p className="empty">Every limit has its default value.</p> : <ul className="lines">{data.history.map((h) => <li key={h.id}><strong>{h.label}: {h.value} {h.unit}</strong><p className="small">{h.reason}</p><p className="muted small">{h.by}, {dateTime(h.at)}{h.ended_at ? `. In force until ${dateTime(h.ended_at)}, ended by ${h.ended_by}` : ". In force now"}</p></li>)}</ul>}</section>
    {saving && <Dialog title={saving.every((c) => c.to === c.limit.default) ? "Reset to default" : "Change the alert limits"} onClose={() => setSaving(null)}><form className="stack" onSubmit={(e) => { e.preventDefault(); save(); }}>
      <ul className="lines">{saving.map(({ limit: l, to }) => <li key={l.key}><strong>{l.label}</strong><p>From {l.value} to {to} {l.unit}{to === l.default && ", the default"}</p></li>)}</ul>
      {saving.some(({ limit, to }) => looser(limit, to)) && <Notice tone="amber">With these limits, an alert appears later than with the default. A patient who is getting worse may be noticed later.</Notice>}
      <TextField label="Reason" hint="Kept with the change, so that others understand it." required minLength={3} maxLength={300} autoFocus value={reason} onValue={setReason} />
      <div className="row"><Button type="submit" kind="primary" busy={!!busy}>Save</Button><Button kind="quiet" onClick={() => setSaving(null)}>Cancel</Button></div>
    </form></Dialog>}
  </div>;
}
