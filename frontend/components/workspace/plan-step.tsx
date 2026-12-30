"use client";
import { CHANNELS, today } from "@/lib/format";
import { Confirmed, TextArea, TextField } from "../ui";
import { type StepProps, useAction } from "./shared";

export function PlanStep({ w, ws, values, locked }: StepProps) {
  const { go } = useAction();
  const tests = ws.reasoning?.suggestions.filter((s) => s.kind === "investigation" && (s.action === "accepted" || s.action === "modified")).map((s) => s.modified_text || s.content.text!) ?? [];
  const missing = tests.filter((t) => !values.investigations_ordered.toLowerCase().includes(t.toLowerCase()));
  return (
    <section className="sheet"><header><h2>Plan and follow-up</h2></header>
      <div className="grid2">
        <TextArea label="Management plan" hint="Write this so the patient can follow it. It goes into their instructions." rows={4} maxLength={20000} disabled={locked} value={values.plan} onValue={(v) => w.setField("plan", v)} />
        <div className="wide stack tight">
          <TextArea label="Tests ordered" rows={2} maxLength={20000} disabled={locked} value={values.investigations_ordered} onValue={(v) => w.setField("investigations_ordered", v)} />
          {!locked && missing.length > 0 && <div className="row"><span className="small muted">You accepted:</span>{missing.map((t) => <button key={t} className="btn small" onClick={() => w.setField("investigations_ordered", [values.investigations_ordered.trim(), t].filter(Boolean).join(", "))}>Add {t}</button>)}</div>}
        </div>
        <div className="stack tight">
          <TextField label="Follow-up date" type="date" min={today()} disabled={locked} value={values.follow_up_date ?? ""} onValue={(v) => w.setField("follow_up_date", v || null)} />
          {!locked && <div className="row" style={{ gap: 6 }}>{([[3, "3 days"], [7, "1 week"], [14, "2 weeks"], [30, "1 month"]] as const).map(([n, t]) => <button key={n} className="btn small" onClick={() => w.setField("follow_up_date", today(n))}>{t}</button>)}</div>}
        </div>
        {ws.encounter.reminder_channel && <p className="wide row small"><Confirmed>Reminder by {CHANNELS[ws.encounter.reminder_channel]}</Confirmed>It is scheduled when you finalize.{!locked && <button className="btn quiet small" onClick={() => go("r", () => w.act("/reminder-plan", { method: "PUT", body: { channel: null } }))}>Cancel the reminder</button>}</p>}
        <TextField label="Follow-up note" placeholder="Bring your test results" disabled={locked} value={values.follow_up_note} onValue={(v) => w.setField("follow_up_note", v)} />
      </div>
    </section>
  );
}
