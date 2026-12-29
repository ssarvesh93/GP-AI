"use client";
import { Ear } from "lucide-react";
import { useEffect, useRef, useState } from "react";
import { useMe } from "@/components/session";
import { ApiError, errorText } from "@/lib/api";
import { dateTime, time, VITALS } from "@/lib/format";
import type { VitalKey } from "@/lib/types";
import { Button, Confirmed, Field, TextArea } from "../ui";
import { type StepProps, useAction } from "./shared";

const toF = (c: number) => Math.round((c * 9 / 5 + 32) * 10) / 10;
const toC = (f: number) => Math.round((f - 32) * 5 / 9 * 10) / 10;

/** Heard values that are already saved with a different reading are asked about below the box, and the box keeps the saved one. */
function VitalInput({ k, w, ws, locked, fahrenheit }: StepProps & { k: VitalKey; fahrenheit: boolean }) {
  const saved = ws.vitals[k], heard = ws.heard_waiting[k];
  const convert = k === "temperature" && fahrenheit;
  const write = (v: number) => String(convert ? toF(v) : v);
  const shown = saved ? write(saved.value) : heard ? write(heard.value) : "";
  const [text, setText] = useState(shown);
  const [error, setError] = useState("");
  const [busy, setBusy] = useState(false);
  const typing = useRef(false);
  // A value heard while the doctor is typing here must not replace what they type.
  useEffect(() => { if (!typing.current) { setText(shown); setError(""); } }, [shown]);

  async function put(value: number | null) {
    setBusy(true); typing.current = false;
    try {
      const now = (await w.act("/vitals", { method: "PUT", body: { values: { [k]: value }, heard: heard ? [heard.id] : [] } })).vitals[k];
      if (!typing.current) setText(now ? write(now.value) : "");
      setError("");
    }
    catch (e) { typing.current = true; setError(errorText(e) + (e instanceof ApiError && e.status === 422 ? "" : " This value is not saved.")); }
    setBusy(false);
  }
  function leave() {
    if (!typing.current) return;
    if (text === shown && (saved || !heard)) { typing.current = false; return setError(""); }
    const n = text.trim() === "" ? null : Number(text);
    if (n !== null && !Number.isFinite(n)) return setError("Enter a number.");
    put(n !== null && convert ? toC(n) : n);
  }
  const unit = convert ? "°F" : VITALS[k].unit;
  const filled = !!heard && !saved && text === shown;
  return (
    <div className={`vital stack tight${filled ? " unsaved" : ""}`}><Field label={VITALS[k].label} error={error}>
      {(p) => <div className="with-unit"><input className="input" type="number" step="any" inputMode="decimal" disabled={locked} aria-busy={busy} {...p} value={text}
        onChange={(e) => { typing.current = true; setText(e.target.value); }} onBlur={leave} onKeyDown={(e) => { if (e.key !== "Enter") return; if (filled && !typing.current) put(heard.value); else e.currentTarget.blur(); }} onWheel={(e) => e.currentTarget.blur()} /><span>{unit}</span></div>}
    </Field>
      {heard && <div className="small stack tight">
        <span><span className="tag pencil"><Ear size={13} aria-hidden />{filled ? "Heard, not saved" : `Heard ${write(heard.value)} ${unit}`}</span></span>
        {heard.quote && <p className="muted">“{heard.quote}”</p>}
        {/* The mouse must not leave the box first: that would save what is typed there instead. */}
        {!locked && <div className="row" style={{ gap: 6 }} onMouseDown={(e) => e.preventDefault()}><Button small busy={busy} aria-label={`Save ${VITALS[k].label} ${write(heard.value)}`} onClick={() => put(heard.value)}>Save {write(heard.value)}</Button><Button small kind="quiet" disabled={busy} aria-label={`Dismiss the heard ${VITALS[k].label}`} onClick={() => put(saved?.value ?? null)}>Dismiss</Button></div>}</div>}
      {!heard && saved?.source === "Heard in conversation" && <details className="small"><summary>Heard at {time(saved.measured_at)}, saved by you</summary><p className="muted">“{saved.quote}”</p></details>}
    </div>
  );
}

/** On every step while values wait, so that they are neither forgotten nor taken for saved ones. */
export function HeardValues({ w, ws, onOpen }: { w: StepProps["w"]; ws: StepProps["ws"]; onOpen?: () => void }) {
  const action = useAction();
  const waiting = (Object.keys(VITALS) as VitalKey[]).flatMap((k) => { const v = ws.heard_waiting[k]; return v ? [{ k, ...v }] : []; });
  if (!waiting.length || ws.encounter.status !== "draft") return null;
  const urgent = ws.heard_alerts.some((a) => a.severity === "critical");
  const n = waiting.length;
  return <section className="pencil-box stack tight" aria-label="Values heard, not saved" aria-live="polite">
    <div className="row between"><div><h3>{n === 1 ? "1 value was" : `${n} values were`} heard and not saved yet</h3>
      <p className="row small" style={{ gap: 6, marginTop: 6 }}>{waiting.map((v) => <span key={v.k} className="tag pencil">{VITALS[v.k].label} {v.value} {VITALS[v.k].unit}{v.k === "temperature" && ` (${toF(v.value)} °F)`}</span>)}</p></div>
      <div className="row"><Button kind="primary" busy={action.busy === "all"} onClick={() => action.go("all", () => w.act("/vitals", { method: "PUT", body: { values: Object.fromEntries(waiting.map((v) => [v.k, v.value])), heard: waiting.map((v) => v.id) } }), "Saved in the record.")}>{n === 1 ? "Save it" : n === 2 ? "Save both" : `Save all ${n}`}</Button>
        {onOpen && <Button onClick={onOpen}>Check them</Button>}</div></div>
    {ws.heard_alerts.length > 0 && <div className={`alert ${urgent ? "critical" : "important"} stack tight`} role="alert"><strong>Check this now if it was heard correctly</strong><ul className="dots">{ws.heard_alerts.map((a, i) => <li key={i}><strong>{a.title}.</strong> {a.trigger}. {a.action}</li>)}</ul></div>}
  </section>;
}

export function ExamStep(props: StepProps) {
  const { w, ws, values, locked } = props;
  const [fahrenheit, setFahrenheit] = useState(false);
  useEffect(() => { setFahrenheit(localStorage.getItem("gpai-temp") === "F"); }, []);
  const { me } = useMe();
  const times = Object.values(ws.vitals).map((v) => v.measured_at).sort();
  const choose = (f: boolean) => { setFahrenheit(f); localStorage.setItem("gpai-temp", f ? "F" : "C"); };
  return (
    <div className="stack loose">
      <section className="sheet stack">
        <div className="row between"><div><h2>Vital signs</h2><p className="muted small">Enter only what was measured. Each value saves and is checked when you leave the box.{me.features.spoken_values && !locked && " While the microphone is on, values you say aloud, such as “oxygen is 97”, are filled in here for you to check and save."}</p></div>
          <div className="row" role="group" aria-label="Temperature unit" style={{ gap: 4 }}><button className="btn small" aria-pressed={!fahrenheit} onClick={() => choose(false)}>°C</button><button className="btn small" aria-pressed={fahrenheit} onClick={() => choose(true)}>°F</button></div></div>
        <div className="vitals">{(Object.keys(VITALS) as VitalKey[]).map((k) => <VitalInput key={k} k={k} {...props} fahrenheit={fahrenheit} />)}</div>
        {times.length > 0 && <p className="row small"><Confirmed>Saved by the doctor</Confirmed><span className="muted">Last measured {dateTime(times[times.length - 1])}</span></p>}
      </section>
      <section className="sheet"><TextArea label="Examination findings" placeholder="For example: crackles at the right base" rows={5} maxLength={20000} disabled={locked} value={values.examination} onValue={(v) => w.setField("examination", v)} /></section>
    </div>
  );
}
