"use client";
import { AlertTriangle, Download, Pencil, Plus, Stethoscope } from "lucide-react";
import Link from "next/link";
import { useParams } from "next/navigation";
import { type ReactNode, useCallback, useEffect, useState } from "react";
import { EntryDialog, type EntryKind, FORMS } from "@/components/history-entry";
import { HistorySummaryCard } from "@/components/history-summary";
import { LabReview } from "@/components/lab-review";
import { PatientForm } from "@/components/patient-form";
import { useStartConsultation } from "@/components/patient-search";
import { useMe } from "@/components/session";
import { Trends } from "@/components/trends";
import { Button, Dialog, Loading, Notice, StatusTag, Unverified, useToast } from "@/components/ui";
import { api, download, errorText } from "@/lib/api";
import { CHANNELS, dateTime, day, person, shortDate, words } from "@/lib/format";
import type { Allergy, Condition, LabResult, Medication, Patient, ReportFile, Status } from "@/lib/types";

interface Profile {
  patient: Patient; conditions: Condition[]; allergies: Allergy[]; medications: Medication[]; documents: ReportFile[]; labs: LabResult[];
  encounters: { id: string; status: Status; complaint: string; assessment: string; created_at: string; follow_up_date: string | null; doctor_name: string }[];
  privacy: { id: string; kind: string; status: string; detail: string; notice_version: string; created_at: string }[];
  timeline: { at: string; kind: string; title: string; detail: string; status?: string; encounter_id?: string }[];
}
const TABS = [["overview", "Overview"], ["timeline", "Timeline"], ["reports", "Reports and trends"], ["details", "Details and privacy"]] as const;

export default function PatientProfile() {
  const { id } = useParams<{ id: string }>();
  const { me } = useMe();
  const toast = useToast();
  const { start, busy } = useStartConsultation();
  const [data, setData] = useState<Profile | null>(null);
  const [error, setError] = useState("");
  const [tab, setTab] = useState<string>("overview");
  const [entry, setEntry] = useState<{ kind: EntryKind; item?: { id: string } } | null>(null);
  const [editing, setEditing] = useState(false);
  const load = useCallback(() => api<Profile>(`/patients/${id}`).then(setData).catch((e) => setError(errorText(e))), [id]);
  useEffect(() => { load(); const h = window.location.hash.slice(1); if (TABS.some(([k]) => k === h)) setTab(h); }, [load]);
  const open = (t: string) => { setTab(t); history.replaceState(null, "", `#${t}`); };

  if (error) return <div className="page"><Notice tone="red">{error}</Notice><Link href="/patients">Back to patients</Link></div>;
  if (!data) return <Loading />;
  const p = data.patient;
  const allergies = data.allergies.filter((a) => a.status === "active");
  const meds = data.medications.filter((m) => m.status !== "entered_in_error");
  const notice = data.privacy.filter((r) => r.kind === "clinic_notice").at(-1);

  const list = (kind: EntryKind, title: string, items: { id: string; verification: string; status: string; source: string; updated_at: string }[], line: (x: never) => ReactNode, empty: string) => (
    <section className="sheet">
      <header><h2>{title}</h2><Button small kind="quiet" icon={<Plus size={16} aria-hidden />} onClick={() => setEntry({ kind })}>Add {FORMS[kind].one}</Button></header>
      {items.length === 0 ? <p className="empty">{empty}</p> : <ul className="lines">{items.map((x) => (
        <li key={x.id} className="row between top">
          <div>{line(x as never)}<p className="muted small">{x.source}, {shortDate(x.updated_at)}</p></div>
          <div className="row">{x.verification === "unverified" || x.status === "unverified" ? <Unverified>Unverified</Unverified> : <span className={`tag ${x.status === "active" || x.status === "current" ? "pen" : ""}`}>{words(x.status)}</span>}
            <button className="icon-btn" aria-label={`Update ${FORMS[kind].one}`} onClick={() => setEntry({ kind, item: x })}><Pencil size={17} /></button></div>
        </li>))}</ul>}
    </section>
  );

  return (
    <div className="page">
      <title>{`${p.name} | GP-AI`}</title>
      <div className="row between top">
        <div><h1>{p.name}</h1><p className="muted">{person(p)}{p.age !== null && p.age_estimated && " (approximate)"}, {p.local_id}</p></div>
        <div className="row">
          <Button onClick={() => setEditing(true)} icon={<Pencil size={17} aria-hidden />}>Edit details</Button>
          {me.subscription_status === "active" && <Button kind="primary" busy={!!busy} icon={<Stethoscope size={18} aria-hidden />} onClick={() => start(p.id)}>Start consultation</Button>}
        </div>
      </div>
      {allergies.length > 0 ? <div className="alert critical row"><AlertTriangle size={20} aria-hidden /><strong>Allergies:</strong> {allergies.map((a) => a.substance + (a.reaction ? ` (${a.reaction.toLowerCase()})` : "")).join(", ")}</div>
        : <Notice tone={p.allergy_status === "none_known" ? undefined : "amber"}>{p.allergy_status === "none_known" ? "No known allergies" : p.allergy_status === "recorded" ? "Allergies were reported but none are listed. Add them below." : "Allergies have not been asked about yet."}</Notice>}
      <div className="tabs" role="tablist" aria-label="Patient record">{TABS.map(([k, t]) => <button key={k} role="tab" aria-selected={tab === k} onClick={() => open(k)}>{t}</button>)}</div>

      {tab === "overview" && <div className="columns">
        <div className="stack loose">
          {data.encounters.length > 0 && <HistorySummaryCard patientId={p.id} />}
          <section className="sheet"><header><h2>Consultations</h2></header>
            {data.encounters.length === 0 ? <p className="empty">No consultations yet.</p> : <ul className="lines">{data.encounters.map((e) => (
              <li key={e.id}><Link className="person" href={`/encounters/${e.id}`}><span><strong>{e.complaint || "No complaint entered"}</strong><br /><span className="small">{e.assessment || "No diagnosis recorded yet"}</span><br /><span className="muted small">{dateTime(e.created_at)}, {e.doctor_name}{e.follow_up_date && `, follow-up ${day(e.follow_up_date)}`}</span></span><StatusTag status={e.status} /></Link></li>))}</ul>}
          </section>
          {list("medications", "Medicines", meds, (m: Medication) => <><strong>{m.drug} {m.strength}</strong><p className="small">{[m.dose, m.route, m.frequency].filter(Boolean).join(", ") || "Dose not recorded"}</p></>, "No medicines recorded. This does not mean the patient takes none.")}
        </div>
        <div className="stack loose">
          {list("allergies", "Allergies", data.allergies.filter((a) => a.status !== "entered_in_error"), (a: Allergy) => <><strong>{a.substance}</strong><p className="small">{a.reaction || "Reaction not recorded"}{a.severity !== "unknown" && `, ${a.severity}`}</p></>, p.allergy_status === "none_known" ? "No known allergies." : "None recorded.")}
          {list("conditions", "Long-term conditions", data.conditions.filter((c) => c.status !== "entered_in_error"), (c: Condition) => <><strong>{c.name}</strong><p className="small">{c.onset ? `Since ${c.onset}` : "Start not recorded"}{c.notes && `. ${c.notes}`}</p></>, "None recorded.")}
        </div>
      </div>}

      {tab === "timeline" && <section className="sheet"><ol className="timeline">{data.timeline.map((t, i) => (
        <li key={i} className={t.kind}><p className="muted small">{dateTime(t.at)}</p><p>{t.encounter_id ? <Link href={`/encounters/${t.encounter_id}`}><strong>{t.title}</strong></Link> : <strong>{t.title}</strong>} {t.status && <StatusTag status={t.status} />}</p><p className="small">{words(t.detail)}</p></li>))}</ol></section>}

      {tab === "reports" && <div className="stack loose">
        <section className="sheet"><header><h2>Trends</h2></header><Trends labs={data.labs} /></section>
        <LabReview patientId={p.id} documents={data.documents} labs={data.labs} uploadPath={`/patients/${p.id}/documents`} run={async (task) => { await task(); await load(); }} />
      </div>}

      {tab === "details" && <div className="columns">
        <section className="sheet"><header><h2>Details</h2></header><dl className="lines">
          {([["Date of birth", p.birth_date ? day(p.birth_date) : "Not recorded"], ["Phone", p.phone], ["Email", p.email], ["Address", p.address], ["Area", [p.locality, p.city, p.district, p.state, p.pin_code].filter(Boolean).join(", ")],
            ["ABHA", p.abha_id ? <>{p.abha_id} <Unverified>Not verified</Unverified></> : ""], ["Family history", p.family_history], ["Social history", p.social_history],
            ["Preferred contact", p.preferred_channel === "none" ? "No preference" : CHANNELS[p.preferred_channel]]] as [string, ReactNode][])
            .map(([k, v]) => <div key={k}><dt className="muted small">{k}</dt><dd className="pre">{v || "Not recorded"}</dd></div>)}
        </dl></section>
        <div className="stack loose">
          <section className="sheet stack"><h2>Privacy</h2>
            {notice?.status === "acknowledged" ? <p>Privacy notice version {notice.notice_version} was given on {shortDate(notice.created_at)}.</p> : <Notice tone="amber">The privacy notice has not been recorded as given.</Notice>}
            {(notice?.status !== "acknowledged" || notice.notice_version !== me.clinic.privacy_notice_version) && <Button onClick={async () => { try { await api(`/patients/${p.id}/privacy-notice`, { method: "POST" }); await load(); toast("Recorded."); } catch (e) { toast(errorText(e), true); } }}>Record that version {me.clinic.privacy_notice_version} was given</Button>}
            <ul className="small">{data.privacy.filter((r) => r.kind !== "clinic_notice").map((r) => <li key={r.id}>{r.kind === "recording_agreement" ? (r.status === "granted" ? "Agreed to a recording" : "Recording deleted") : `${CHANNELS[r.detail as keyof typeof CHANNELS]} reminders ${r.status}`} on {shortDate(r.created_at)}</li>)}</ul>
          </section>
          <section className="sheet stack"><h2>Export</h2><p className="small">Download this record in a structured health-data format (FHIR). The file is not encrypted, so store it safely.</p>
            <Button icon={<Download size={17} aria-hidden />} onClick={async () => { try { download(`${p.local_id}.json`, await api(`/patients/${p.id}/export`)); } catch (e) { toast(errorText(e), true); } }}>Download record</Button></section>
        </div>
      </div>}

      {entry && <EntryDialog kind={entry.kind} patientId={p.id} entry={entry.item} onClose={() => setEntry(null)} onSaved={() => { setEntry(null); load(); toast("Saved."); }} />}
      {editing && <Dialog large title="Edit patient details" onClose={() => setEditing(false)}><PatientForm patient={p} onCancel={() => setEditing(false)} onSaved={() => { setEditing(false); load(); toast("Saved."); }} /></Dialog>}
    </div>
  );
}
