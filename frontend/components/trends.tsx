"use client";
import { day, range } from "@/lib/format";
import type { LabResult } from "@/lib/types";

/** Compares results only when the test and unit are the same, each value is reviewed, and each has a date. */
export function Trends({ labs }: { labs: LabResult[] }) {
  const groups = new Map<string, LabResult[]>();
  for (const r of labs) {
    if (r.status !== "confirmed" || r.value === null || !r.report_date) continue;
    const key = `${r.analyte_key}|${r.unit.toLowerCase()}`;
    groups.set(key, [...(groups.get(key) ?? []), r]);
  }
  const series = [...groups.values()].filter((g) => new Set(g.map((r) => r.report_date)).size > 1).map((g) => g.sort((a, b) => a.report_date!.localeCompare(b.report_date!)));
  if (!series.length) return <p className="empty">Trends appear when the same test, in the same unit, has been reviewed on two or more dates.</p>;
  return <ul className="lines">{series.map((s) => <li key={s[0].id}><Line points={s} /></li>)}</ul>;
}

function Line({ points }: { points: LabResult[] }) {
  const last = points[points.length - 1];
  const W = 320, H = 96, L = 8, R = 8, T = 10, B = 10;
  const sameRange = points.every((p) => p.ref_low === last.ref_low && p.ref_high === last.ref_high);
  const all = [...points.map((p) => p.value!), ...(sameRange ? [last.ref_low, last.ref_high].filter((v): v is number => v !== null) : [])];
  const min = Math.min(...all), max = Math.max(...all), pad = (max - min || Math.abs(max) || 1) * 0.12;
  const t = points.map((p) => Date.parse(p.report_date!)), span = t[t.length - 1] - t[0] || 1;
  const x = (i: number) => L + ((t[i] - t[0]) / span) * (W - L - R);
  const y = (v: number) => T + (1 - (v - min + pad) / (max - min + 2 * pad)) * (H - T - B);
  const top = last.ref_high === null ? T : y(last.ref_high), bottom = last.ref_low === null ? H - B : y(last.ref_low);
  return (
    <div className="row between">
      <div>
        <h3>{last.analyte}</h3>
        <p className="num"><strong>{last.value_text} {last.unit}</strong> <span className="muted small">on {day(last.report_date)}</span></p>
        <p className="muted small num">First: {points[0].value_text} on {day(points[0].report_date)}</p>
      </div>
      <svg viewBox={`0 0 ${W} ${H}`} style={{ width: "min(100%, 320px)", height: "auto" }} role="img" aria-label={points.map((p) => `${day(p.report_date)}: ${p.value_text} ${p.unit}`).join("; ")}>
        {sameRange && (last.ref_low !== null || last.ref_high !== null) && <rect x={0} width={W} y={top} height={Math.max(bottom - top, 1)} fill="#dfe6ec"><title>Report range {range(last.ref_low, last.ref_high)} {last.unit}</title></rect>}
        <polyline fill="none" stroke="#1d3fa6" strokeWidth={2} points={points.map((p, i) => `${x(i)},${y(p.value!)}`).join(" ")} />
        {points.map((p, i) => <circle key={p.id} cx={x(i)} cy={y(p.value!)} r={4.5} fill="#1d3fa6" stroke="#fff" strokeWidth={2}><title>{`${day(p.report_date)}: ${p.value_text} ${p.unit}`}</title></circle>)}
      </svg>
    </div>
  );
}
