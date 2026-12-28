"use client";
import { useState } from "react";
import { api, errorText } from "@/lib/api";
import { Button, Dialog, Notice, SelectField, TextArea, useToast } from "./ui";

const FEATURES = [["clinical_reasoning", "Clinical reasoning"], ["history_assistant", "History questions"], ["safety_rules", "Safety alerts"], ["lab_extraction", "Report reading"], ["medication_check", "Medication check"], ["documentation", "Notes or instructions"], ["other", "Something else"]] as const;

export function IncidentButton({ encounterId }: { encounterId?: string }) {
  const toast = useToast();
  const [open, setOpen] = useState(false);
  const [f, setF] = useState({ feature: "clinical_reasoning", severity: "moderate", description: "" });
  const [error, setError] = useState("");
  const [busy, setBusy] = useState(false);
  return <>
    <Button small kind="quiet" onClick={() => setOpen(true)}>Report unsafe or wrong output</Button>
    {open && <Dialog title="Report a problem" onClose={() => setOpen(false)}><form className="stack" onSubmit={async (e) => {
      e.preventDefault(); setBusy(true); setError("");
      try { await api("/admin/incidents", { body: { ...f, encounter_id: encounterId } }); setOpen(false); setF({ ...f, description: "" }); toast("Reported to your clinic administrator."); } catch (err) { setError(errorText(err)); }
      setBusy(false);
    }}>
      <div className="grid2"><SelectField label="Where" value={f.feature} onValue={(v) => setF({ ...f, feature: v })} options={FEATURES} />
        <SelectField label="How serious" value={f.severity} onValue={(v) => setF({ ...f, severity: v })} options={[["low", "Low"], ["moderate", "Moderate"], ["high", "High"], ["critical", "Critical"]]} /></div>
      <TextArea label="What happened" hint="Leave out names and other identifying details." required minLength={10} maxLength={2000} value={f.description} onValue={(v) => setF({ ...f, description: v })} />
      {error && <Notice tone="red" role="alert">{error}</Notice>}<Button type="submit" kind="primary" busy={busy}>Send report</Button>
    </form></Dialog>}
  </>;
}
