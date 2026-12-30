"use client";
import { Search } from "lucide-react";
import Link from "next/link";
import { useRouter } from "next/navigation";
import { useEffect, useId, useState } from "react";
import { api, errorText } from "@/lib/api";
import { person } from "@/lib/format";
import type { PatientSummary } from "@/lib/types";
import { useMe } from "./session";
import { Button, Notice, Spinner, useToast } from "./ui";

export function useStartConsultation() {
  const router = useRouter();
  const toast = useToast();
  const [busy, setBusy] = useState("");
  async function start(patient_id: string) {
    setBusy(patient_id);
    try {
      const { id } = await api<{ id: string }>("/encounters", { body: { patient_id } });
      sessionStorage.setItem("gpai:begin", id); // the consultation then offers to turn on the microphone and Drishti
      router.push(`/encounters/${id}`);
    } catch (e) { toast(errorText(e), true); setBusy(""); }
  }
  return { start, busy };
}

/** With `browse`, the newest patients are listed before anything is typed. */
export function PatientSearch({ label, browse }: { label: string; browse?: boolean }) {
  const { me } = useMe();
  const id = useId();
  const [q, setQ] = useState("");
  const [found, setFound] = useState<PatientSummary[] | null>(null);
  const [error, setError] = useState("");
  const [waiting, setWaiting] = useState(false);
  const { start, busy } = useStartConsultation();
  const show = q.trim().length >= 2 || (browse && !q.trim());

  useEffect(() => {
    if (!show) { setFound(null); return; }
    let live = true;
    setWaiting(true);
    const t = setTimeout(() => {
      api<PatientSummary[]>(`/patients?q=${encodeURIComponent(q.trim())}`)
        .then((r) => { if (live) { setFound(r); setError(""); } }).catch((e) => { if (live) setError(errorText(e)); }).finally(() => { if (live) setWaiting(false); });
    }, q ? 250 : 0);
    return () => { live = false; clearTimeout(t); };
  }, [q, show]);

  return (
    <section className="stack" role="search">
      <div className="field">
        <label htmlFor={id}>{label}</label>
        <div className="search"><Search size={19} aria-hidden /><input id={id} className="input" type="search" autoComplete="off" placeholder="Name, phone, GP-AI ID or ABHA" value={q} onChange={(e) => setQ(e.target.value)} /></div>
      </div>
      {error && <Notice tone="red">{error}</Notice>}
      {show && (
        <div className="sheet" aria-live="polite">
          {!found ? <div className="row muted"><Spinner /> Searching</div> : found.length === 0 ? (
            <div className="row between"><p>{q ? `No patient matches “${q.trim()}”.` : "No patients registered yet."}</p><Link className="btn small" href="/patients/new">Register a patient</Link></div>
          ) : (
            <ul className="lines" style={{ opacity: waiting ? 0.6 : 1 }}>
              {found.map((p) => (
                <li key={p.id} className="row between">
                  <Link href={`/patients/${p.id}`} className="person grow"><span><strong>{p.name}</strong><br /><span className="small muted">{person(p)}, {p.local_id}{p.phone && `, ${p.phone}`}</span></span></Link>
                  {me.subscription_status === "active" && <Button small busy={busy === p.id} disabled={!!busy} onClick={() => start(p.id)}>Start consultation</Button>}
                </li>
              ))}
            </ul>
          )}
        </div>
      )}
    </section>
  );
}
