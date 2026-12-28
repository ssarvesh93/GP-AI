"use client";
import { useEffect, useState } from "react";
import { ApiError, errorText } from "@/lib/api";
import { dateTime, VITALS } from "@/lib/format";
import type { VitalKey } from "@/lib/types";
import { Confirmed, Field, TextArea } from "../ui";
import type { StepProps } from "./shared";

const toF = (c: number) => Math.round((c * 9 / 5 + 32) * 10) / 10;
const toC = (f: number) => Math.round((f - 32) * 5 / 9 * 10) / 10;

function VitalInput({ k, w, ws, locked, fahrenheit }: StepProps & { k: VitalKey; fahrenheit: boolean }) {
  const saved = ws.vitals[k];
  const convert = k === "temperature" && fahrenheit;
  const shown = saved ? String(convert ? toF(saved.value) : saved.value) : "";
  const [text, setText] = useState(shown);
  const [error, setError] = useState("");
  const [busy, setBusy] = useState(false);
  useEffect(() => { setText(shown); setError(""); }, [shown]);

  async function save() {
    if (text === shown) return setError("");
    const n = text.trim() === "" ? null : Number(text);
    if (n !== null && !Number.isFinite(n)) return setError("Enter a number.");
    setBusy(true);
    try { await w.act("/vitals", { method: "PUT", body: { values: { [k]: n !== null && convert ? toC(n) : n } } }); setError(""); }
    catch (e) { setError(errorText(e) + (e instanceof ApiError && e.status === 422 ? "" : " This value is not saved.")); }
    setBusy(false);
  }
  return (
    <div className="vital"><Field label={VITALS[k].label} error={error}>
      {(p) => <div className="with-unit"><input className="input" type="number" step="any" inputMode="decimal" disabled={locked} aria-busy={busy} {...p} value={text}
        onChange={(e) => setText(e.target.value)} onBlur={save} onKeyDown={(e) => { if (e.key === "Enter") e.currentTarget.blur(); }} onWheel={(e) => e.currentTarget.blur()} /><span>{convert ? "°F" : VITALS[k].unit}</span></div>}
    </Field></div>
  );
}

export function ExamStep(props: StepProps) {
  const { w, ws, values, locked } = props;
  const [fahrenheit, setFahrenheit] = useState(false);
  useEffect(() => { setFahrenheit(localStorage.getItem("gpai-temp") === "F"); }, []);
  const times = Object.values(ws.vitals).map((v) => v.measured_at).sort();
  const choose = (f: boolean) => { setFahrenheit(f); localStorage.setItem("gpai-temp", f ? "F" : "C"); };
  return (
    <div className="stack loose">
      <section className="sheet stack">
        <div className="row between"><div><h2>Vital signs</h2><p className="muted small">Enter only what was measured. Each value saves and is checked when you leave the box.</p></div>
          <div className="row" role="group" aria-label="Temperature unit" style={{ gap: 4 }}><button className="btn small" aria-pressed={!fahrenheit} onClick={() => choose(false)}>°C</button><button className="btn small" aria-pressed={fahrenheit} onClick={() => choose(true)}>°F</button></div></div>
        <div className="vitals">{(Object.keys(VITALS) as VitalKey[]).map((k) => <VitalInput key={k} k={k} {...props} fahrenheit={fahrenheit} />)}</div>
        {times.length > 0 && <p className="row small"><Confirmed>Doctor entry</Confirmed><span className="muted">Last measured {dateTime(times[times.length - 1])}</span></p>}
      </section>
      <section className="sheet"><TextArea label="Examination findings" placeholder="For example: crackles at the right base" rows={5} maxLength={20000} disabled={locked} value={values.examination} onValue={(v) => w.setField("examination", v)} /></section>
    </div>
  );
}
