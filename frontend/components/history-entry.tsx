"use client";
import { useState } from "react";
import { api, errorText } from "@/lib/api";
import { words } from "@/lib/format";
import { Button, Dialog, Notice, SelectField, TextField } from "./ui";

type FieldDef = { key: string; label: string; required?: boolean; type?: "date"; options?: readonly string[] };
export type EntryKind = "conditions" | "allergies" | "medications";

const VERIFICATION: FieldDef = { key: "verification", label: "How sure is this?", options: ["confirmed", "unverified"] };
const SOURCE: FieldDef = { key: "source", label: "Source" };
export const FORMS: Record<EntryKind, { one: string; defaults: Record<string, string>; fields: FieldDef[] }> = {
  conditions: { one: "condition", defaults: { status: "active", verification: "confirmed", source: "Doctor entry" }, fields: [
    { key: "name", label: "Condition", required: true }, { key: "onset", label: "Since (year or date)" },
    { key: "status", label: "Status", options: ["active", "historical", "entered_in_error"] }, VERIFICATION, SOURCE, { key: "notes", label: "Notes" }] },
  allergies: { one: "allergy", defaults: { severity: "unknown", status: "active", verification: "confirmed", source: "Doctor entry" }, fields: [
    { key: "substance", label: "Allergic to", required: true }, { key: "reaction", label: "Reaction" },
    { key: "severity", label: "Severity", options: ["unknown", "mild", "moderate", "severe"] }, { key: "status", label: "Status", options: ["active", "inactive", "entered_in_error"] }, VERIFICATION, SOURCE] },
  medications: { one: "medicine", defaults: { status: "unverified", verification: "confirmed", source: "Doctor entry" }, fields: [
    { key: "drug", label: "Medicine", required: true }, { key: "strength", label: "Strength" }, { key: "dose", label: "Dose" }, { key: "route", label: "Route" },
    { key: "frequency", label: "How often" }, { key: "status", label: "Is the patient taking it?", options: ["current", "historical", "discontinued", "unverified", "entered_in_error"] },
    { key: "started_on", label: "Started", type: "date" }, { key: "ended_on", label: "Stopped", type: "date" }, SOURCE] },
};

export function EntryDialog({ kind, patientId, entry, onClose, onSaved }: { kind: EntryKind; patientId: string; entry?: { id: string }; onClose: () => void; onSaved: () => void }) {
  const form = FORMS[kind];
  const [v, setV] = useState<Record<string, string>>(() => {
    const from = entry as Record<string, unknown> | undefined;
    return Object.fromEntries(form.fields.map((f) => [f.key, String(from?.[f.key] ?? form.defaults[f.key] ?? "")]));
  });
  const [error, setError] = useState("");
  const [busy, setBusy] = useState(false);
  async function save(e: React.FormEvent) {
    e.preventDefault();
    setBusy(true); setError("");
    const body = Object.fromEntries(form.fields.map((f) => [f.key, f.type === "date" ? v[f.key] || null : v[f.key]]));
    try { await api(`/patients/${patientId}/${kind}${entry ? `/${entry.id}` : ""}`, { method: entry ? "PUT" : "POST", body }); onSaved(); } catch (err) { setError(errorText(err)); setBusy(false); }
  }
  return (
    <Dialog title={`${entry ? "Update" : "Add"} ${form.one}`} onClose={onClose}>
      <form className="stack" onSubmit={save}>
        <div className="grid2">{form.fields.map((f) => {
          const props = { label: f.label, value: v[f.key], onValue: (x: string) => setV({ ...v, [f.key]: x }) };
          return f.options ? <SelectField key={f.key} {...props} options={f.options.map((o) => [o, words(o)] as const)} /> : <TextField key={f.key} {...props} required={f.required} type={f.type} />;
        })}</div>
        {entry && <p className="muted small">The first recorded version is kept in the history.</p>}
        {error && <Notice tone="red" role="alert">{error}</Notice>}
        <Button type="submit" kind="primary" busy={busy}>Save {form.one}</Button>
      </form>
    </Dialog>
  );
}
