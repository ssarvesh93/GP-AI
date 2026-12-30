"use client";
import { AlertTriangle, Ear, Info, MinusCircle, OctagonAlert, Pencil, Plus, ShieldQuestion, Trash2 } from "lucide-react";
import { useEffect, useState } from "react";
import { api } from "@/lib/api";
import type { Finding, HeardMedicine, Order, OrderFields, Workspace } from "@/lib/types";
import type { ListeningApi } from "@/lib/use-listening";
import { useMe } from "../session";
import { Button, Confirmed, Field, Notice, TextField } from "../ui";
import { type StepProps, useAction } from "./shared";

const EMPTY: OrderFields = { drug: "", strength: "", dose: "", route: "Oral", frequency: "", duration: "", instructions: "" };
const CHOICES = {
  route: ["Oral", "Inhaled", "Topical", "Eye drops", "Ear drops", "Nasal", "Sublingual", "Rectal", "Intramuscular", "Intravenous", "Subcutaneous"],
  frequency: ["Once daily", "Twice daily", "Three times daily", "Four times daily", "At bedtime", "When needed", "Once weekly", "Immediately, one dose"],
  duration: ["3 days", "5 days", "7 days", "10 days", "14 days", "1 month", "3 months"],
};

type OrderFormProps = { order?: OrderFields & { id: string }; w: StepProps["w"]; onDone?: () => void; save?: (f: OrderFields) => Promise<unknown>; label?: string };

function OrderForm({ order, w, onDone, save, label }: OrderFormProps) {
  const { busy, go } = useAction();
  const pick = (o: OrderFields): OrderFields => Object.fromEntries(Object.keys(EMPTY).map((k) => [k, o[k as keyof OrderFields]])) as unknown as OrderFields;
  const [f, setF] = useState<OrderFields>(order ? pick(order) : EMPTY);
  const [names, setNames] = useState<string[]>([]);
  useEffect(() => { api<{ names: string[] }>("/drugs").then((d) => setNames(d.names)).catch(() => {}); }, []);
  const set = (k: keyof OrderFields) => (v: string) => setF((old) => ({ ...old, [k]: v }));
  const combo = (k: keyof typeof CHOICES, label: string) => <Field label={label}>{(p) => <><input className="input" list={`${k}-list`} maxLength={k === "route" ? 40 : 60} {...p} value={f[k]} onChange={(e) => set(k)(e.target.value)} /><datalist id={`${k}-list`}>{CHOICES[k].map((c) => <option key={c} value={c} />)}</datalist></>}</Field>;
  return (
    <form className="stack" onSubmit={(e) => { e.preventDefault(); go("save", () => save ? save(f) : w.act(`/orders${order ? `/${order.id}` : ""}`, { method: order ? "PUT" : "POST", body: f })).then((ok) => { if (ok) { setF(EMPTY); onDone?.(); } }); }}>
      <div className="grid2">
        <Field label="Medicine" className="wide">{(p) => <><input className="input" list="drug-list" required maxLength={200} autoComplete="off" {...p} value={f.drug} onChange={(e) => set("drug")(e.target.value)} /><datalist id="drug-list">{names.map((n) => <option key={n} value={n.charAt(0).toUpperCase() + n.slice(1)} />)}</datalist></>}</Field>
        <TextField label="Strength" placeholder="500 mg" maxLength={60} value={f.strength} onValue={set("strength")} />
        <TextField label="Dose" placeholder="1 tablet" maxLength={60} value={f.dose} onValue={set("dose")} />
        {combo("route", "Route")}{combo("frequency", "How often")}{combo("duration", "For how long")}
        <TextField label="Instructions" placeholder="After food" maxLength={300} value={f.instructions} onValue={set("instructions")} />
      </div>
      <div className="row"><Button type="submit" busy={!!busy} icon={!order && <Plus size={17} aria-hidden />}>{label ?? (order ? "Save medicine" : "Add medicine")}</Button>{order && <Button kind="quiet" onClick={onDone}>Cancel</Button>}</div>
    </form>
  );
}

export const SAID: Record<keyof OrderFields, string> = { drug: "the name", strength: "strength", dose: "dose", route: "route", frequency: "how often", duration: "for how long", instructions: "instructions" };
export const fieldsOf = (m: OrderFields): OrderFields => ({ drug: m.drug, strength: m.strength, dose: m.dose, route: m.route, frequency: m.frequency, duration: m.duration, instructions: m.instructions });
export const details = (o: OrderFields) => [o.dose, o.route, o.frequency, o.duration && `for ${o.duration}`].filter(Boolean).join(", ") + (o.instructions && `. ${o.instructions}`);

export const missing = (m: HeardMedicine) => (["strength", "dose", "route", "frequency", "duration"] as const).filter((k) => !m[k]);

/** Medicines the doctor said. They fill in the prescription, and count only after the doctor adds them. */
export function HeardMedicines({ w, ws, locked, onOpen }: { w: StepProps["w"]; ws: Workspace; locked: boolean; onOpen?: () => void }) {
  const { busy, go } = useAction();
  const [editing, setEditing] = useState("");
  const all = ws.heard_medicines, n = all.length;
  if (!n || locked) return null;
  const add = (items: { m: HeardMedicine; order: OrderFields }[]) => w.act("/heard-medicines/save", { body: { items: items.map(({ m, order }) => ({ id: m.id, rev: m.rev, order })) } })
    .catch(async (e) => { await w.refresh(); throw e; }); // it may have changed while the doctor was looking
  return <section className="pencil-box stack" aria-label="Medicines heard, not in the prescription yet" aria-live="polite">
    <div className="row between"><div><h3>{n === 1 ? "1 medicine was" : `${n} medicines were`} heard and not added yet</h3><p className="small">Check the name and every amount. Speech can be misheard.</p></div>
      <div className="row">{onOpen ? <Button kind="primary" onClick={onOpen}>Check {n === 1 ? "it" : "them"}</Button>
        : n > 1 && !editing && <Button kind="primary" busy={busy === "all"} onClick={() => go("all", () => add(all.map((m) => ({ m, order: fieldsOf(m) }))), "Added to the prescription.")}>Add all {n}</Button>}</div></div>
    {onOpen ? <p>{all.map((m) => `${m.drug} ${m.strength}`.trim()).join(", ")}</p> : <ul className="lines">{all.map((m) => <li key={m.id} className="stack tight">{editing === m.id
      ? <OrderForm key={m.rev} order={m} w={w} label={m.changes ? "Change the prescription" : "Add to the prescription"} save={(order) => add([{ m, order }])} onDone={() => setEditing("")} />
      : <><div><strong className="note-text">{m.drug} {m.strength}</strong> <span className="tag pencil"><Ear size={13} aria-hidden />{m.changes ? "Changes a medicine already added" : "Heard, not added"}</span><p className="small">{details(m)}</p></div>
        {m.check.includes("drug") && <p className="small"><strong>Check the name.</strong> It was hard to hear.</p>}
        {missing(m).length > 0 && !m.changes && <p className="small"><strong>Not clearly said:</strong> {missing(m).map((k) => SAID[k]).join(", ")}</p>}
        <p className="muted small">“{m.quote}”</p>
        <div className="row"><Button small kind={n === 1 ? "primary" : undefined} busy={busy === m.id} aria-label={`Add ${m.drug} to the prescription`} onClick={() => go(m.id, () => add([{ m, order: fieldsOf(m) }]), "Added to the prescription.")}>{m.changes ? "Change it" : "Add"}</Button>
          <Button small icon={<Pencil size={15} aria-hidden />} aria-label={`Correct ${m.drug}`} onClick={() => setEditing(m.id)}>Correct</Button>
          <Button small kind="quiet" busy={busy === `no${m.id}`} aria-label={`Dismiss ${m.drug}`} onClick={() => go(`no${m.id}`, () => w.act("/heard-medicines/dismiss", { body: { ids: [m.id] } }))}>Dismiss</Button></div></>}</li>)}</ul>}
  </section>;
}

function Result({ f }: { f: Finding }) {
  const [tone, Icon, tag] = f.status === "warning" ? (f.severity === "critical" ? ["red", OctagonAlert, "Critical warning"] as const : ["amber", AlertTriangle, "Warning"] as const)
    : f.status === "not_checked" ? ["", ShieldQuestion, "Not checked"] as const : f.status === "advisory" ? ["", Info, "Advice"] as const : ["", MinusCircle, "No match found"] as const;
  return <li className={`notice ${tone}`}><Icon size={18} aria-hidden /><div><p><strong>{f.title}</strong></p><p className="small">{f.detail}</p></div><span className="small nowrap"><strong>{tag}</strong></span></li>;
}

export function MedicineStep({ w, ws, locked, listen }: StepProps & { listen: ListeningApi }) {
  const { me } = useMe();
  const words = listen.data?.recordings.some((r) => r.status !== "deleted" && r.parts.some((p) => p.text));
  const { busy, go } = useAction();
  const [editing, setEditing] = useState("");
  const [note, setNote] = useState("");
  const check = ws.medication_check;
  const critical = check?.findings.some((f) => f.status === "warning" && f.severity === "critical");
  return (
    <div className="stack loose">
      <HeardMedicines w={w} ws={ws} locked={locked} />
      <section className="sheet stack">
        <div className="row between"><div><h2>Prescription</h2><p className="muted small">You decide on every medicine.{me.features.spoken_medicines && !locked && " While the microphone is on, say it aloud, such as “take paracetamol 500 mg, one tablet, three times a day, for five days”. It is filled in above for you to check and add."}</p></div>
          {me.features.spoken_medicines && !locked && words && <Button small icon={<Ear size={16} aria-hidden />} busy={listen.looking} onClick={() => listen.findMedicines(true)}>Look in the conversation again</Button>}</div>
        {listen.medicineError && !locked && <Notice tone="amber" role="status">Medicines could not be filled in from the conversation. {listen.medicineError}</Notice>}
        {(ws.medications.length > 0 || ws.allergies.length > 0) && <Notice><strong>Already taking:</strong> {ws.medications.map((m) => `${m.drug} ${m.strength}`.trim() + (m.status === "unverified" ? " (unverified)" : "")).join(", ") || "none recorded"}<br /><strong>Allergies:</strong> {ws.allergies.map((a) => a.substance).join(", ") || "none listed"}</Notice>}
        {ws.orders.length > 0 && <ul className="lines">{ws.orders.map((o) => <li key={o.id}>{editing === o.id ? <OrderForm order={o} w={w} onDone={() => setEditing("")} /> : <div className="row between top">
          <div><strong className="note-text">{o.drug} {o.strength}</strong><p className="small">{[o.dose, o.route, o.frequency, o.duration && `for ${o.duration}`].filter(Boolean).join(", ")}{o.instructions && `. ${o.instructions}`}</p></div>
          {!locked && <div className="row" style={{ gap: 0 }}><button className="icon-btn" aria-label={`Change ${o.drug}`} onClick={() => setEditing(o.id)}><Pencil size={17} /></button><button className="icon-btn" aria-label={`Remove ${o.drug}`} disabled={!!busy} onClick={() => go(o.id, () => w.act(`/orders/${o.id}`, { method: "DELETE" }))}><Trash2 size={17} /></button></div>}
        </div>}</li>)}</ul>}
        {!locked && !editing && <OrderForm w={w} />}
        {locked && !ws.orders.length && <p className="empty">No medicines were prescribed.</p>}
      </section>
      {ws.orders.length > 0 && <section className="sheet stack">
        <div className="row between"><h2>Medication check</h2>{!locked && <Button kind={!check || check.outdated ? "primary" : undefined} busy={busy === "check"} onClick={() => go("check", () => w.act("/medication-check", { method: "POST" }))}>{check ? "Check again" : "Check this plan"}</Button>}</div>
        {check?.outdated && !locked && <Notice tone="amber">The plan, allergies or current medicines changed after this check. Check again.</Notice>}
        {check && <>
          <ul className="stack tight" style={{ opacity: check.outdated ? 0.55 : 1 }}>{check.findings.map((f, i) => <Result key={i} f={f} />)}</ul>
          <p className="muted small">Source: {check.source}, version {check.source_version}. “No match found” does not mean a medicine is safe.</p>
          {check.reviewed_at ? <p className="row"><Confirmed>Reviewed by you</Confirmed>{check.decision_note}</p> : !check.outdated && !locked && <form className="stack tight" onSubmit={(e) => { e.preventDefault(); go("review", () => w.act(`/medication-check/${check.id}/review`, { body: { decision_note: note } }), "Review recorded."); }}>
            <TextField label={critical ? "Your decision and reason" : "Note (optional)"} required={critical} minLength={critical ? 3 : undefined} maxLength={1000} value={note} onValue={setNote} /><div><Button type="submit" busy={busy === "review"}>I have reviewed this check</Button></div></form>}
        </>}
      </section>}
    </div>
  );
}
