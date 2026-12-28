"use client";
import { Check, FileText, Plus, Upload, X } from "lucide-react";
import { useRef, useState } from "react";
import { api, errorText } from "@/lib/api";
import { day, range } from "@/lib/format";
import type { LabResult, ReportFile } from "@/lib/types";
import { Button, Confirmed, Dialog, Notice, TextField, Unverified, useToast } from "./ui";

const FLAG = { high: "Above range", low: "Below range", within: "Within range", no_range: "No range on report" } as const;
export function Flag({ flag }: { flag: LabResult["flag"] }) {
  return <span className={`tag ${flag === "high" || flag === "low" ? "amber" : ""}`}>{FLAG[flag]}</span>;
}

type Draft = Record<"analyte" | "value_text" | "unit" | "ref_low" | "ref_high" | "report_date", string>;
const toDraft = (r?: LabResult, date?: string | null): Draft => ({
  analyte: r?.analyte ?? "", value_text: r?.value_text ?? "", unit: r?.unit ?? "", ref_low: r?.ref_low?.toString() ?? "", ref_high: r?.ref_high?.toString() ?? "",
  report_date: r?.report_date ?? date ?? "",
});
const toBody = (d: Draft) => ({ ...d, ref_low: d.ref_low === "" ? null : Number(d.ref_low), ref_high: d.ref_high === "" ? null : Number(d.ref_high), report_date: d.report_date || null });

function ResultForm({ initial, onSave, onClose, title }: { initial: Draft; onSave: (d: Draft) => Promise<void>; onClose: () => void; title: string }) {
  const [d, setD] = useState(initial);
  const [error, setError] = useState("");
  const [busy, setBusy] = useState(false);
  const set = (k: keyof Draft) => (v: string) => setD({ ...d, [k]: v });
  return (
    <Dialog title={title} onClose={onClose}>
      <form className="stack" onSubmit={async (e) => { e.preventDefault(); setBusy(true); try { await onSave(d); } catch (err) { setError(errorText(err)); setBusy(false); } }}>
        <div className="grid2">
          <TextField wide label="Test" required value={d.analyte} onValue={set("analyte")} />
          <TextField label="Value" required value={d.value_text} onValue={set("value_text")} />
          <TextField label="Unit" value={d.unit} onValue={set("unit")} />
          <TextField label="Range from" type="number" step="any" value={d.ref_low} onValue={set("ref_low")} />
          <TextField label="Range to" type="number" step="any" value={d.ref_high} onValue={set("ref_high")} />
          <TextField label="Report date" type="date" value={d.report_date} onValue={set("report_date")} />
        </div>
        <p className="muted small">Use the reference range printed on this report.</p>
        {error && <Notice tone="red" role="alert">{error}</Notice>}
        <Button type="submit" kind="primary" busy={busy}>Save as reviewed</Button>
      </form>
    </Dialog>
  );
}

/** Upload, compare with the original, then confirm, correct or reject each value. */
export function LabReview({ documents, labs, uploadPath, locked, run, onUploaded }: {
  documents: ReportFile[]; labs: LabResult[]; uploadPath: string; locked?: boolean;
  /** Performs one change, then refreshes the screen. */
  run: (task: () => Promise<unknown>) => Promise<void>; onUploaded?: () => void;
}) {
  const input = useRef<HTMLInputElement>(null);
  const toast = useToast();
  const [busy, setBusy] = useState("");
  const [view, setView] = useState<ReportFile | null>(null);
  const [edit, setEdit] = useState<{ doc: ReportFile; result?: LabResult } | null>(null);

  async function go(key: string, task: () => Promise<unknown>) {
    setBusy(key);
    try { await run(task); } catch (e) { toast(errorText(e), true); }
    setBusy("");
  }
  const review = (r: LabResult, status: "confirmed" | "rejected", d = toDraft(r)) => api(`/lab-results/${r.id}`, { method: "PUT", body: { ...toBody(d), status } });

  return (
    <div className="stack">
      {!locked && <div className="row between">
        <p className="muted small">PDF, JPG or PNG. Values are read from text PDFs. Photos and scans need typing in.</p>
        <Button icon={<Upload size={17} aria-hidden />} busy={busy === "upload"} onClick={() => input.current?.click()}>Add a report</Button>
        <input ref={input} type="file" accept="application/pdf,image/png,image/jpeg" hidden onChange={(e) => {
          const file = e.target.files?.[0];
          e.target.value = "";
          if (file) go("upload", () => api(uploadPath, { file })).then(onUploaded);
        }} />
      </div>}
      {documents.length === 0 && <p className="empty">No reports added yet.</p>}
      {documents.map((doc) => {
        const rows = labs.filter((l) => l.document_id === doc.id && l.status !== "rejected");
        const clear = rows.filter((r) => r.status === "proposed" && r.certainty === "clear");
        return (
          <section key={doc.id} className="sheet stack">
            <div className="row between">
              <div><h3 className="row"><FileText size={18} aria-hidden />{doc.filename}</h3><p className="muted small">{doc.report_date ? `Report dated ${day(doc.report_date)}` : "Report date not found"}</p></div>
              <div className="row"><Button small onClick={() => setView(doc)}>View original</Button>{!locked && <Button small icon={<Plus size={16} aria-hidden />} onClick={() => setEdit({ doc })}>Enter a value</Button>}</div>
            </div>
            {doc.extraction_note && <Notice tone="amber">{doc.extraction_note}</Notice>}
            {rows.length > 0 && <div className="table-wrap"><table className="stackable">
              <thead><tr><th>Test</th><th>Value</th><th>Report range</th><th>Compared with range</th><th>Status</th><th><span className="sr">Actions</span></th></tr></thead>
              <tbody>{rows.map((r) => (
                <tr key={r.id}>
                  <td><strong>{r.analyte}</strong></td>
                  <td data-label="Value" className="num">{r.value_text} {r.unit}{r.original && r.original.value_text !== r.value_text && <span className="muted small"> (report read as {r.original.value_text})</span>}</td>
                  <td data-label="Range" className="num">{range(r.ref_low, r.ref_high) || "Not given"}</td>
                  <td><Flag flag={r.flag} /></td>
                  <td>{r.status === "confirmed" ? <Confirmed>Reviewed</Confirmed> : <Unverified>{r.certainty === "uncertain" ? "Check carefully" : "Needs review"}</Unverified>}</td>
                  <td>{!locked && <div className="row" style={{ gap: 4 }}>
                    {r.status === "proposed" && r.certainty === "clear" && <button className="icon-btn" title="Confirm" aria-label={`Confirm ${r.analyte}`} disabled={!!busy} onClick={() => go(r.id, () => review(r, "confirmed"))}><Check size={19} /></button>}
                    <Button small kind="quiet" disabled={!!busy} onClick={() => setEdit({ doc, result: r })}>{r.status === "proposed" ? "Check and edit" : "Correct"}</Button>
                    {r.status === "proposed" && <button className="icon-btn" title="Reject" aria-label={`Reject ${r.analyte}`} disabled={!!busy} onClick={() => go(r.id, () => review(r, "rejected"))}><X size={19} /></button>}
                  </div>}</td>
                </tr>
              ))}</tbody></table></div>}
            {!locked && clear.length > 1 && <div className="row"><Button small icon={<Check size={16} aria-hidden />} busy={busy === doc.id} onClick={() => go(doc.id, async () => { for (const r of clear) await review(r, "confirmed"); })}>I compared these {clear.length} clear values with the original</Button></div>}
          </section>
        );
      })}
      {documents.length > 0 && <p className="muted small">Range comparison uses only the range printed on each report. It is not a diagnosis. Interpret every result with the patient’s clinical picture.</p>}
      {view && <Dialog large title={view.filename} onClose={() => setView(null)}>
        {view.mime === "application/pdf" ? <iframe className="preview" title={view.filename} src={`/api/documents/${view.id}/file`} /> : <img className="preview" alt={`Original report ${view.filename}`} src={`/api/documents/${view.id}/file`} />}
        <a href={`/api/documents/${view.id}/file`} target="_blank" rel="noreferrer">Open in a new tab</a>
      </Dialog>}
      {edit && <ResultForm title={edit.result ? "Check this value" : "Enter a value from the report"} initial={toDraft(edit.result, edit.doc.report_date)} onClose={() => setEdit(null)}
        onSave={async (d) => { const { doc, result } = edit; await run(() => (result ? review(result, "confirmed", d) : api(`/documents/${doc.id}/results`, { body: toBody(d) }))); setEdit(null); }} />}
    </div>
  );
}
