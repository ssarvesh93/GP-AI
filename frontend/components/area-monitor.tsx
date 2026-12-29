"use client";
import { TrendingUp } from "lucide-react";
import { useEffect, useState } from "react";
import { api, errorText } from "@/lib/api";
import { day } from "@/lib/format";
import { Notice } from "./ui";

interface Line { code: string; label: string; weeks: number[]; recent: number; rising: boolean; areas: { name: string; count: number }[] }
interface Areas { weeks: string[]; cases: number; illnesses: Line[]; symptoms: Line[]; not_in_list: number; without_place: number }

/** One bar for each week. All bars in a table share one scale, so rows can be compared. */
function Bars({ line, weeks, max }: { line: Line; weeks: string[]; max: number }) {
  return <svg className="bars" viewBox="0 0 98 30" role="img" aria-label={weeks.map((w, i) => `Week of ${day(w)}: ${line.weeks[i]}`).join("; ")}>
    <line x1={0} x2={98} y1={29.5} y2={29.5} stroke="#cfd8e1" />
    {line.weeks.map((n, i) => { const h = n ? Math.max(3, (n / max) * 27) : 0; return <g key={i}>
      <title>{`Week of ${day(weeks[i])}: ${n}`}</title>
      <rect x={i * 20} width={18} height={30} fill="transparent" />
      {h > 0 && <path d={`M${i * 20} 29V${29 - h + 2}q0-2 2-2h14q2 0 2 2V29z`} fill="#1d3fa6" />}
    </g>; })}
  </svg>;
}

function Table({ title, lines, weeks, empty }: { title: string; lines: Line[]; weeks: string[]; empty: string }) {
  const max = Math.max(1, ...lines.flatMap((l) => l.weeks));
  return <div className="stack tight"><h3>{title}</h3>{!lines.length ? <p className="empty">{empty}</p> : <ul className="lines">{lines.map((l) => <li key={l.code} className="monitor-line">
    <div><strong>{l.label}</strong>{l.rising && <> <span className="tag amber"><TrendingUp size={13} aria-hidden />More than usual</span></>}
      <p className="muted small">{l.recent === 0 ? "None in the last two weeks" : `${l.recent} in the last two weeks${l.areas.length ? `. ${l.areas.map((a) => `${a.name} ${a.count}`).join(", ")}` : ""}`}</p></div>
    <Bars line={l} weeks={weeks} max={max} />
  </li>)}</ul>}</div>;
}

export function AreaMonitor() {
  const [data, setData] = useState<Areas | null>(null);
  const [error, setError] = useState("");
  useEffect(() => { api<Areas | null>("/dashboard/areas").then(setData).catch((e) => setError(errorText(e))); }, []);
  if (error) return <Notice tone="amber">The area monitor could not be loaded. {error}</Notice>;
  if (!data) return null;
  const notes = [data.not_in_list > 0 && `${data.not_in_list} had a diagnosis that is not in the list of illnesses.`, data.without_place > 0 && `${data.without_place} had no area recorded for the patient, so the clinic’s own area was used where it is known.`].filter(Boolean);
  return <section className="sheet stack" aria-label="Area monitor">
    <div><h2>Area monitor</h2><p className="muted small">Finished consultations in this clinic, by week, from the week of {day(data.weeks[0])} to this week. Counted without names.</p></div>
    {data.cases === 0 ? <p className="empty">Nothing to count yet. Each consultation is added when you finalize it.</p> : <>
      <div className="grid2 wide-gap"><Table title="Illnesses" lines={data.illnesses} weeks={data.weeks} empty="No listed illness has been diagnosed in these weeks." /><Table title="Symptoms" lines={data.symptoms} weeks={data.weeks} empty="No listed symptom has been recorded in these weeks." /></div>
      <p className="muted small">Based on {data.cases} {data.cases === 1 ? "consultation" : "consultations"}. {notes.join(" ")} “More than usual” means at least twice as many as in the weeks before. It is a reason to look closer, not proof of an outbreak.</p></>}
  </section>;
}
