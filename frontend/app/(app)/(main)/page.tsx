"use client";
import { ClipboardPlus, OctagonAlert, UserPlus } from "lucide-react";
import Link from "next/link";
import { useRouter } from "next/navigation";
import { type ReactNode, useCallback, useEffect, useState } from "react";
import { AreaMonitor } from "@/components/area-monitor";
import { PatientSearch } from "@/components/patient-search";
import { useMe } from "@/components/session";
import { Loading, Notice, StatusTag } from "@/components/ui";
import { api, errorText } from "@/lib/api";
import { day, person, shortDate, time } from "@/lib/format";
import type { Status } from "@/lib/types";

interface Who { patient_id: string; patient_name: string; local_id: string; age: number | null; sex: string; id: string }
interface Visit extends Who { complaint: string; status: Status; created_at: string }
interface Dashboard {
  today: Visit[]; unfinished: Visit[]; follow_ups: (Who & { date: string; complaint: string; overdue: boolean })[];
  reports: (Who & { filename: string; encounter_id: string | null })[]; alerts: (Who & { encounter_id: string; title: string; trigger: string })[];
}

function Row({ href, who, detail, end }: { href: string; who: Who; detail: ReactNode; end?: ReactNode }) {
  return <li><Link href={href} className="person"><span><strong>{who.patient_name}</strong> <span className="muted small nowrap">{person(who)}</span><br /><span className="small">{detail}</span></span>{end}</Link></li>;
}

function Panel({ title, empty, children }: { title: string; empty: string; children: ReactNode[] }) {
  return <section className="sheet"><header><h2>{title}</h2>{children.length > 0 && <span className="muted small">{children.length}</span>}</header>{children.length ? <ul className="lines">{children}</ul> : <p className="empty">{empty}</p>}</section>;
}

export default function Today() {
  const { me } = useMe();
  const router = useRouter();
  const [data, setData] = useState<Dashboard | null>(null);
  const [error, setError] = useState("");
  const doctor = me.roles.includes("doctor");
  const load = useCallback(() => api<Dashboard>("/dashboard").then((d) => { setData(d); setError(""); }).catch((e) => setError(errorText(e))), []);
  useEffect(() => {
    if (!doctor) { router.replace("/admin"); return; }
    load();
    const refresh = () => { if (document.visibilityState === "visible") load(); };
    document.addEventListener("visibilitychange", refresh);
    return () => document.removeEventListener("visibilitychange", refresh);
  }, [doctor, load, router]);

  if (!doctor) return <Loading />;
  return (
    <div className="page">
      <div className="row between">
        <div><h1>Today’s clinic</h1><p className="muted">{shortDate(new Date().toISOString())}, {me.user.name}</p></div>
        <Link href="/patients/new" className="btn"><UserPlus size={18} aria-hidden />Register a patient</Link>
      </div>
      <PatientSearch label="Find a patient to start a consultation" />
      {error && <Notice tone="red">{error}</Notice>}
      {!data && !error && <Loading />}
      {data && data.alerts.length > 0 && (
        <section className="alert critical stack tight" aria-label="Critical alerts waiting for you">
          <h2 className="row"><OctagonAlert size={20} aria-hidden />{data.alerts.length === 1 ? "1 critical alert needs your response" : `${data.alerts.length} critical alerts need your response`}</h2>
          <ul className="stack tight">{data.alerts.map((a) => <li key={a.id} className="row between"><span><strong>{a.patient_name}</strong>: {a.title}. {a.trigger}</span><Link className="btn small" href={`/encounters/${a.encounter_id}`}>Open</Link></li>)}</ul>
        </section>
      )}
      {data && (
        <div className="columns">
          <div className="stack loose">
            <Panel title="Seen today" empty="No consultations yet today. Find a patient above to start one.">
              {data.today.map((v) => <Row key={v.id} href={`/encounters/${v.id}`} who={v} detail={<>{v.complaint || "No complaint entered yet"}<span className="muted">, started {time(v.created_at)}</span></>} end={<StatusTag status={v.status} />} />)}
            </Panel>
            {data.unfinished.length > 0 && <Panel title="Unfinished from earlier days" empty="">
              {data.unfinished.map((v) => <Row key={v.id} href={`/encounters/${v.id}`} who={v} detail={<>{v.complaint || "No complaint entered"}<span className="muted">, {shortDate(v.created_at)}</span></>} end={<StatusTag status={v.status} />} />)}
            </Panel>}
          </div>
          <div className="stack loose">
            <Panel title="Follow-ups this week" empty="No follow-ups due within a week.">
              {data.follow_ups.map((f) => <Row key={f.id} href={`/patients/${f.patient_id}`} who={f} detail={f.complaint} end={<span className={`tag ${f.overdue ? "amber" : ""}`}>{f.overdue ? "Overdue, " : ""}{day(f.date)}</span>} />)}
            </Panel>
            <Panel title="Reports to review" empty="No reports are waiting for review.">
              {data.reports.map((r) => <Row key={r.id} href={r.encounter_id ? `/encounters/${r.encounter_id}#tests` : `/patients/${r.patient_id}#reports`} who={r} detail={r.filename} end={<ClipboardPlus size={18} className="muted" aria-hidden />} />)}
            </Panel>
          </div>
        </div>
      )}
      {data && me.features.area_monitor && <AreaMonitor />}
    </div>
  );
}
