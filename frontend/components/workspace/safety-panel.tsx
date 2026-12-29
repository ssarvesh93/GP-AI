"use client";
import { AlertTriangle, Check, Info, OctagonAlert } from "lucide-react";
import Link from "next/link";
import { useState } from "react";
import { dateTime } from "@/lib/format";
import type { Alert } from "@/lib/types";
import { Button } from "../ui";
import { type StepProps, useAction } from "./shared";

const LEVEL = { critical: ["Critical", OctagonAlert], important: ["Important", AlertTriangle], info: ["For information", Info] } as const;

function Item({ alert, w }: { alert: Alert; w: StepProps["w"] }) {
  const { busy, go } = useAction();
  const [text, setText] = useState("");
  const [open, setOpen] = useState(alert.severity === "critical");
  const [label, Icon] = LEVEL[alert.severity];
  const active = alert.status === "active";
  const cleared = alert.status === "no_longer_triggered";
  return (
    <li className={`alert ${active ? alert.severity : "done"} stack tight`}>
      <h3 className="row" style={{ gap: 7 }}>{active ? <Icon size={18} aria-hidden /> : <Check size={18} aria-hidden />}<span>{active ? `${label}: ` : ""}{alert.title}</span></h3>
      <p>{alert.trigger}</p>
      {active && <p><strong>{alert.action}</strong></p>}
      {!active && <p className="small">{cleared ? "No longer triggered by the current record." : <>Response: {alert.disposition}<br /><span className="muted">{alert.acknowledged_by_name}, {dateTime(alert.acknowledged_at!)}</span></>}</p>}
      <details className="small"><summary>Rule details</summary>Rule {alert.rule_id}, version {alert.rule_version}. Raised {dateTime(alert.created_at)}. {alert.rule_status}.</details>
      {active && (open ? (
        <form className="stack tight" onSubmit={(e) => { e.preventDefault(); go(alert.id, () => w.act(`/alerts/${alert.id}/acknowledge`, { body: { disposition: text } }), "Response recorded."); }}>
          <label htmlFor={alert.id} className="small"><strong>What did you do?</strong></label>
          <input id={alert.id} className="input" required minLength={3} maxLength={1000} placeholder="For example: repeated, now 97%" value={text} onChange={(e) => setText(e.target.value)} />
          <div><Button small type="submit" busy={!!busy}>Record response</Button></div>
        </form>
      ) : <div><Button small onClick={() => setOpen(true)}>Respond</Button></div>)}
    </li>
  );
}

export function SafetyPanel({ ws, w }: Pick<StepProps, "ws" | "w">) {
  const active = ws.alerts.filter((a) => a.status === "active");
  const answered = ws.alerts.some((a) => a.status === "acknowledged");
  const past = ws.alerts.filter((a) => a.status !== "active");
  return (
    <section className="stack" aria-label="Safety checks">
      <div className="sr" aria-live="assertive">{active.filter((a) => a.severity === "critical").map((a) => `Critical alert: ${a.title}. ${a.trigger}`).join(" ")}</div>
      {active.length > 0 && <ul className="stack">{active.map((a) => <Item key={a.id} alert={a} w={w} />)}</ul>}
      <div className="sheet stack">
        <div><h2>Safety checks</h2><p className="small">{active.length === 0 && answered ? "You have responded to every alert. The findings that raised them are still recorded." : active.length === 0 ? "No rule is triggered by what is recorded. This does not rule out a serious problem." : "These rules run on every save, with or without AI."}</p></div>
        {ws.encounter.status === "draft" && ws.missing.length > 0 && <div><h3>Not recorded yet</h3><p className="small">{ws.missing.join(", ")}</p></div>}
        {past.length > 0 && <details><summary className="small"><strong>{answered ? "Alerts you responded to" : "Earlier alerts"} ({past.length})</strong></summary><ul className="stack" style={{ marginTop: 10 }}>{past.map((a) => <Item key={a.id} alert={a} w={w} />)}</ul></details>}
        <p className="muted small">Thresholds are for demonstration and are not clinically validated. <Link href="/limits">See or change the alert limits</Link></p>
      </div>
    </section>
  );
}
