"use client";
import { Printer } from "lucide-react";
import { useParams, useSearchParams } from "next/navigation";
import { Suspense, useEffect, useState } from "react";
import { useMe } from "@/components/session";
import { Button, Loading, Notice } from "@/components/ui";
import { SECTIONS } from "@/components/workspace/sign-off-step";
import { api, errorText } from "@/lib/api";
import { dateTime, person, shortDate } from "@/lib/format";
import type { Workspace } from "@/lib/types";

function Sheet() {
  const { id } = useParams<{ id: string }>();
  const forPatient = useSearchParams().get("doc") !== "case";
  const { me } = useMe();
  const [ws, setWs] = useState<Workspace | null>(null);
  const [error, setError] = useState("");
  useEffect(() => { api<Workspace>(`/encounters/${id}`).then(setWs).catch((e) => setError(errorText(e))); }, [id]);
  if (error) return <Notice tone="red">{error}</Notice>;
  if (!ws) return <Loading />;
  const kind = forPatient ? "instructions" : "soap";
  const note = ws.notes[kind];
  // Nothing leaves the clinic before the doctor has approved and finalized it.
  if (ws.encounter.status !== "finalized" || !note) return <main className="entry"><div className="sheet stack"><h1>Not ready to print</h1><p>This consultation must be approved and finalized first.</p><a className="btn" href={`/encounters/${id}`}>Back to the consultation</a></div></main>;
  const { title, labels } = SECTIONS[kind];
  return (
    <main className="print-page">
      <title>{`${title}, ${ws.patient.local_id}`}</title>
      <div className="no-print row between"><a href={`/encounters/${id}`}>Back to the consultation</a><Button kind="primary" icon={<Printer size={17} aria-hidden />} onClick={() => window.print()}>Print or save as PDF</Button></div>
      {me.environment !== "production" && <p className="not-final">DEMONSTRATION. Fictional data. Not for clinical use.</p>}
      <header className="letterhead row between top"><div><h1>{me.clinic.name}</h1><p className="small">{me.clinic.address}{me.clinic.phone && <><br />{me.clinic.phone}</>}</p></div><div className="small"><strong>{forPatient ? "Your visit summary" : "OPD case sheet"}</strong><br />{shortDate(ws.encounter.created_at)}</div></header>
      <p><strong>{ws.patient.name}</strong>, {person(ws.patient)}, {ws.patient.local_id}{ws.allergies.length > 0 && <><br /><strong>Allergies:</strong> {ws.allergies.map((a) => a.substance).join(", ")}</>}</p>
      {Object.entries(labels).filter(([k]) => note.content[k]?.trim()).map(([k, label]) => <section key={k}><h2>{label}</h2><p className="note-text">{note.content[k]}</p></section>)}
      <footer className="small" style={{ borderTop: "1px solid var(--rule-strong)", paddingTop: 12 }}>Approved by {note.approved_by_name}{me.user.id === ws.encounter.doctor_id && me.registration.number && `, registration ${me.registration.number}`} on {dateTime(note.approved_at!)}.<br /><br /><br />Signature: ______________________</footer>
    </main>
  );
}
export default function Print() { return <Suspense fallback={<Loading />}><Sheet /></Suspense>; }
