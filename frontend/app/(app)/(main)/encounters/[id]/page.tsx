"use client";
import { AlertTriangle, Check, CloudOff } from "lucide-react";
import Link from "next/link";
import { useParams } from "next/navigation";
import { useEffect, useRef, useState } from "react";
import { IncidentButton } from "@/components/incident-button";
import { HistorySummaryButton } from "@/components/history-summary";
import { LabReview } from "@/components/lab-review";
import { CreditNotice } from "@/components/session";
import { Button, Loading, Notice, Spinner, StatusTag } from "@/components/ui";
import { AssessmentStep } from "@/components/workspace/assessment-step";
import { Drishti } from "@/components/workspace/drishti";
import { ExamStep, HeardValues } from "@/components/workspace/exam-step";
import { HistoryStep } from "@/components/workspace/history-step";
import { ListeningChip, ListeningPanel } from "@/components/workspace/listening-panel";
import { MismatchPanel } from "@/components/workspace/mismatch-panel";
import { HeardMedicines, MedicineStep } from "@/components/workspace/medicine-step";
import { PatientQuestions } from "@/components/workspace/patient-questions";
import { PlanStep } from "@/components/workspace/plan-step";
import { SafetyPanel } from "@/components/workspace/safety-panel";
import { SignOffStep } from "@/components/workspace/sign-off-step";
import { person, shortDate } from "@/lib/format";
import type { Workspace } from "@/lib/types";
import { useListening } from "@/lib/use-listening";
import { useWorkspace } from "@/lib/use-workspace";

const STEPS = [
  ["history", "History", (w: Workspace) => !!w.encounter.complaint.trim() && !!w.encounter.history.trim()],
  ["exam", "Examination", (w: Workspace) => !!w.encounter.examination.trim() && Object.keys(w.vitals).length > 0],
  ["assessment", "Assessment", (w: Workspace) => !!w.encounter.assessment.trim()],
  ["tests", "Reports", (w: Workspace) => w.documents.length > 0 && !w.labs.some((l) => l.status === "proposed")],
  ["medicines", "Medicines", (w: Workspace) => w.orders.length > 0 && !!w.medication_check?.reviewed_at && !w.medication_check.outdated],
  ["plan", "Plan", (w: Workspace) => !!w.encounter.plan.trim()],
  ["signoff", "Sign off", (w: Workspace) => w.encounter.status === "finalized"],
] as const;

function SaveState({ w }: { w: ReturnType<typeof useWorkspace> }) {
  if (w.state === "failed") return <span className="row small" role="alert"><CloudOff size={16} aria-hidden /><strong>Not saved.</strong> {w.error} <Button small onClick={w.retry}>Save again</Button></span>;
  return <span className="row small muted" style={{ gap: 5 }} role="status">{w.state === "saved" ? <><Check size={15} aria-hidden />Saved</> : <><Spinner size={14} />Saving</>}</span>;
}

export default function Consultation() {
  const { id } = useParams<{ id: string }>();
  const w = useWorkspace(id);
  const listen = useListening(id, w);
  const [step, setStep] = useState("history");
  const bar = useRef<HTMLDivElement>(null);
  const status = w.ws?.encounter.status;

  useEffect(() => {
    const h = window.location.hash.slice(1);
    if (STEPS.some(([k]) => k === h)) setStep(h);
    else if (status && status !== "draft") setStep("signoff");
  }, [status]);
  useEffect(() => { bar.current?.querySelector<HTMLElement>('[aria-selected="true"]')?.scrollIntoView({ inline: "center", block: "nearest" }); }, [step]);

  const { ws, values } = w;
  if (!ws || !values) return w.error ? <div className="page"><Notice tone="red">{w.error}</Notice><Link href="/">Back to today’s clinic</Link></div> : <Loading label="Opening consultation" />;
  const p = ws.patient;
  const locked = ws.encounter.status !== "draft";
  const go = (s: string) => { setStep(s); history.replaceState(null, "", `#${s}`); window.scrollTo({ top: 0 }); };
  const next = STEPS[STEPS.findIndex(([k]) => k === step) + 1];
  const props = { w, ws, values, locked };

  return (
    <>
      <title>{`${p.name}, consultation | GP-AI`}</title>
      <div className="strip"><div className="inner">
        <div className="row between">
          <div className="row"><h1><Link href={`/patients/${p.id}`} style={{ color: "inherit", textDecoration: "none" }}>{p.name}</Link></h1><span className="muted small">{person(p)}</span><HistorySummaryButton patientId={p.id} /><span className="muted small extra">{p.local_id}, {shortDate(ws.encounter.created_at)}, {ws.encounter.doctor_name}</span></div>
          <div className="row"><ListeningChip listen={listen} /><SaveState w={w} /><StatusTag status={ws.encounter.status} /></div>
        </div>
        <div className="row small" style={{ gap: 6 }}>
          {ws.allergies.length > 0 ? <span className="tag red" style={{ whiteSpace: "normal" }}><AlertTriangle size={13} aria-hidden />Allergies: {ws.allergies.map((a) => a.substance).join(", ")}</span>
            : p.allergy_status === "none_known" ? <span className="tag">No known allergies</span> : <span className="tag amber"><AlertTriangle size={13} aria-hidden />Allergies not recorded</span>}
          {ws.conditions.map((c) => <span key={c.id} className="tag extra">{c.name}</span>)}
        </div>
        <div className="steps" role="tablist" aria-label="Consultation steps" ref={bar}>{STEPS.map(([k, label, done], i) => (
          <button key={k} role="tab" id={`tab-${k}`} aria-selected={step === k} aria-controls="step" className={done(ws) ? "done" : ""} onClick={() => go(k)}><span className="n" aria-hidden>{done(ws) ? <Check size={13} /> : i + 1}</span>{label}{done(ws) && <span className="sr">, complete</span>}</button>))}</div>
      </div></div>
      <div className="page" style={{ marginTop: 20 }}>
        {w.state === "conflict" && <Notice tone="red" role="alert"><p><strong>Your latest typing is not saved.</strong> {w.error}</p><div className="row" style={{ marginTop: 8 }}><Button small onClick={() => w.resolveConflict(true)}>Keep my text and save it</Button><Button small onClick={() => w.resolveConflict(false)}>Discard my unsaved text</Button></div></Notice>}
        {ws.encounter.status === "under_review" && step !== "signoff" && <Notice>This consultation is in review, so these fields are locked. <button className="btn quiet small" onClick={() => go("signoff")}>Go to sign off</button></Notice>}
        <CreditNotice />
        <ListeningPanel listen={listen} w={w} ws={ws} locked={locked} />
        <HeardValues w={w} ws={ws} onOpen={step === "exam" ? undefined : () => go("exam")} />
        {step !== "medicines" && <HeardMedicines w={w} ws={ws} locked={locked} onOpen={() => go("medicines")} />}
        <div className="consult">
          <div className="stack loose" role="tabpanel" id="step" aria-labelledby={`tab-${step}`}>
            {step === "history" && <HistoryStep {...props} />}
            {step === "exam" && <ExamStep {...props} />}
            {step === "assessment" && <AssessmentStep {...props} />}
            {step === "tests" && <LabReview patientId={p.id} documents={ws.documents} labs={ws.labs} uploadPath={`/encounters/${id}/documents`} locked={locked} run={async (task) => { await task(); await w.refresh(); }} />}
            {step === "medicines" && <MedicineStep {...props} listen={listen} />}
            {step === "plan" && <PlanStep {...props} />}
            {step === "signoff" && <SignOffStep {...props} />}
            <div className="row between">{next ? <Button kind={locked ? undefined : "primary"} onClick={() => go(next[0])}>Next: {next[1]}</Button> : <span />}<IncidentButton encounterId={id} /></div>
          </div>
          <aside className="stack"><SafetyPanel ws={ws} w={w} /><MismatchPanel ws={ws} w={w} locked={locked} /></aside>
        </div>
      </div>
      <Drishti w={w} ws={ws} listen={listen} step={step} go={go} steps={STEPS.map(([k, label]) => [k, label] as const)} />
      {ws.encounter.question_mode && !locked && <PatientQuestions ws={ws} w={w} listen={listen} />}
    </>
  );
}
