"use client";
import Link from "next/link";
import { type FormEvent, useState } from "react";
import { api, ApiError, errorText } from "@/lib/api";
import { CHANNELS, person, today } from "@/lib/format";
import type { Channel, Patient, PatientSummary } from "@/lib/types";
import { StateField } from "./place";
import { useMe } from "./session";
import { Button, Checkbox, Notice, SelectField, TextArea, TextField } from "./ui";

export function PatientForm({ patient, onSaved, onCancel }: { patient?: Patient; onSaved: (p: Patient) => void; onCancel?: () => void }) {
  const { me } = useMe();
  const [f, setF] = useState({
    name: patient?.name ?? "", birth_date: patient?.birth_date ?? "", age_years: patient?.age_years?.toString() ?? "", sex: patient?.sex ?? "unknown",
    phone: patient?.phone ?? "", email: patient?.email ?? "", address: patient?.address ?? "", abha_id: patient?.abha_id ?? "",
    allergy_status: patient?.allergy_status ?? "unknown", family_history: patient?.family_history ?? "", social_history: patient?.social_history ?? "",
    preferred_channel: patient?.preferred_channel ?? "none", locality: patient?.locality ?? "", pin_code: patient?.pin_code ?? "",
    // A new patient usually lives near the clinic. For one registered before, an empty place stays empty until someone asks.
    city: (patient ?? me.clinic).city, district: (patient ?? me.clinic).district, state: (patient ?? me.clinic).state, country: (patient ?? me.clinic).country,
  });
  const [allowed, setAllowed] = useState<Partial<Record<Channel, boolean>>>(patient?.contact_permissions ?? {});
  const [notice, setNotice] = useState(false);
  const [similar, setSimilar] = useState<PatientSummary[]>([]);
  const [error, setError] = useState<{ text: string; field?: string } | null>(null);
  const [busy, setBusy] = useState(false);
  const set = (k: keyof typeof f) => (v: string) => { setF((old) => ({ ...old, [k]: v })); if (k === "name" || k === "phone") setSimilar([]); };
  const fieldError = (k: string) => (error?.field === k ? error.text : undefined);

  async function save(e: FormEvent) {
    e.preventDefault();
    setBusy(true); setError(null);
    const body = { ...f, birth_date: f.birth_date || null, age_years: f.birth_date || !f.age_years ? null : Number(f.age_years), contact_permissions: allowed };
    try {
      if (!patient && !similar.length) {
        const matches = await api<PatientSummary[]>("/patients/similar", { body });
        if (matches.length) { setSimilar(matches); setBusy(false); return; }
      }
      onSaved(patient ? await api<Patient>(`/patients/${patient.id}`, { method: "PUT", body }) : await api<Patient>("/patients", { body: { ...body, notice_acknowledged: notice } }));
    } catch (err) { setError({ text: errorText(err), field: err instanceof ApiError ? err.field : undefined }); setBusy(false); }
  }

  return (
    <form className="stack loose" onSubmit={save}>
      <section className="sheet"><header><h2>Patient details</h2></header>
        <div className="grid2">
          <TextField wide label="Full name" required maxLength={200} value={f.name} onValue={set("name")} error={fieldError("name")} />
          <TextField label="Date of birth" type="date" min="1900-01-01" max={today()} value={f.birth_date} onValue={set("birth_date")} error={fieldError("birth_date")} />
          <TextField label="Age in years" hint={f.birth_date ? "Worked out from the date of birth." : "Use this if the date of birth is not known."} type="number" min={0} max={125} inputMode="numeric" disabled={!!f.birth_date} value={f.birth_date ? "" : f.age_years} onValue={set("age_years")} error={fieldError("age_years")} />
          <SelectField label="Sex" value={f.sex} onValue={set("sex")} options={[["unknown", "Not recorded"], ["female", "Female"], ["male", "Male"], ["other", "Other"]]} />
          <TextField label="Phone" type="tel" inputMode="tel" value={f.phone} onValue={set("phone")} error={fieldError("phone")} />
          <TextField label="Email" type="email" value={f.email} onValue={set("email")} error={fieldError("email")} />
          <TextField wide label="Address" value={f.address} onValue={set("address")} />
          <TextField label="Locality or village" maxLength={80} value={f.locality} onValue={set("locality")} error={fieldError("locality")} />
          <TextField label="PIN code" inputMode="numeric" maxLength={10} value={f.pin_code} onValue={set("pin_code")} error={fieldError("pin_code")} />
          <TextField label="Town or city" maxLength={80} value={f.city} onValue={set("city")} error={fieldError("city")} />
          <TextField label="District" maxLength={80} value={f.district} onValue={set("district")} error={fieldError("district")} />
          <StateField value={f.state} onValue={set("state")} />
          <TextField label="Country" maxLength={80} value={f.country} onValue={set("country")} error={fieldError("country")} />
          <p className="wide muted small">The area monitor counts illnesses by area. It uses the area, age group and sex, never the name, phone or address.</p>
          <TextField wide label="ABHA number or address (optional)" hint="Recorded as entered, not verified. Verification needs the ABDM connection, which comes in a later version." value={f.abha_id} onValue={set("abha_id")} error={fieldError("abha_id")} />
        </div>
      </section>
      <section className="sheet"><header><h2>Background</h2></header>
        <div className="grid2">
          <SelectField label="Allergies" value={f.allergy_status} onValue={set("allergy_status")} options={[["unknown", "Not asked yet"], ["none_known", "Asked, none known"], ["recorded", "Has allergies (add them on the profile)"]]} />
          <span />
          <TextArea label="Family history" value={f.family_history} onValue={set("family_history")} />
          <TextArea label="Social history" hint="Work, tobacco, alcohol and living situation, where relevant." value={f.social_history} onValue={set("social_history")} />
        </div>
      </section>
      <section className="sheet"><header><h2>Privacy and reminders</h2></header>
        <div className="stack">
          {!patient && <Checkbox checked={notice} onChange={setNotice}>The patient has been given the clinic privacy notice (version {me.clinic.privacy_notice_version})</Checkbox>}
          <fieldset style={{ border: 0, padding: 0, margin: 0 }} className="stack tight">
            <legend className="label" style={{ marginBottom: 6 }}>The patient agrees to appointment reminders by</legend>
            <div className="row" style={{ gap: "10px 26px" }}>{(Object.keys(CHANNELS) as Channel[]).map((c) => <Checkbox key={c} checked={!!allowed[c]} onChange={(v) => setAllowed({ ...allowed, [c]: v })}>{CHANNELS[c]}</Checkbox>)}</div>
          </fieldset>
          <div className="grid2"><SelectField label="Preferred way to be contacted" value={f.preferred_channel} onValue={set("preferred_channel")} options={[["none", "No preference"], ...Object.entries(CHANNELS)] as [string, string][]} /></div>
        </div>
      </section>
      {similar.length > 0 && <Notice tone="amber" role="alert">
        <strong>Is this someone already registered?</strong>
        <ul>{similar.map((p) => <li key={p.id}><Link href={`/patients/${p.id}`}>{p.name}, {person(p)}, {p.local_id}</Link></li>)}</ul>
        <p>Open the existing record, or register a separate patient if this is a different person.</p>
      </Notice>}
      {error && <Notice tone="red" role="alert">{error.text}</Notice>}
      <div className="row"><Button type="submit" kind="primary" busy={busy}>{patient ? "Save changes" : similar.length ? "Register as a different person" : "Register patient"}</Button>{onCancel && <Button onClick={onCancel}>Cancel</Button>}</div>
    </form>
  );
}
