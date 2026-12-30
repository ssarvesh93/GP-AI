"use client";
import { Camera, Check, FileText, Plus, Smartphone, Sparkles, Upload, X } from "lucide-react";
import { useEffect, useRef, useState } from "react";
import { api, errorText } from "@/lib/api";
import { onAsk } from "@/lib/connection";
import { dateTime, day, range } from "@/lib/format";
import type { LabResult, ReportFile } from "@/lib/types";
import { PhoneCamera, ReportCamera } from "./report-camera";
import { useMe } from "./session";
import { Button, Confirmed, Dialog, Notice, Spinner, Suggested, TextField, Unverified, useToast } from "./ui";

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

/** What the AI found in the report. It is pencil until the doctor has compared it with the original. */
function Reading({ doc, locked, busy, onReview }: { doc: ReportFile; locked?: boolean; busy: boolean; onReview: () => void }) {
  const a = doc.analysis!, checked = !!doc.analysis_reviewed_at;
  return <div className={`pencil-box stack tight ${checked ? "accepted" : ""}`}>
    <div className="row between">{checked ? <Confirmed>Compared with the original</Confirmed> : <Suggested>{a.provider === "builtin" ? "Demonstration, not AI" : "Read by AI, not checked"}</Suggested>}<span className="muted small">{dateTime(a.at)}</span></div>
    {!a.readable && <Notice tone="amber">The AI could not read this clearly, or it is not a medical report. Photograph it again in better light, or enter the values yourself.</Notice>}
    {a.summary && <p>{a.summary}</p>}
    {a.findings.length > 0 && <ul className="dots">{a.findings.map((f, i) => <li key={i}>{f.importance === "urgent" ? <strong>Urgent: {f.text}</strong> : f.importance === "important" ? <strong>{f.text}</strong> : f.text}</li>)}</ul>}
    {a.fits_case.length > 0 && <div><h3>With this patient’s findings</h3><ul className="dots small">{a.fits_case.map((t, i) => <li key={i}>{t}</li>)}</ul></div>}
    {a.to_check.length > 0 && <div><h3>Check yourself</h3><ul className="dots small">{a.to_check.map((t, i) => <li key={i}>{t}</li>)}</ul></div>}
    {a.read_as === "pictures" && !checked && <p className="small muted">AI can misread photos and scans, X-rays above all. Rely on the original and the radiologist’s report.</p>}
    {!locked && !checked && <div><Button small busy={busy} icon={<Check size={16} aria-hidden />} onClick={onReview}>I compared this with the original</Button></div>}
  </div>;
}

/** Upload, compare with the original, then confirm, correct or reject each value. */
export function LabReview({ documents, labs, patientId, uploadPath, locked, run, onUploaded }: {
  documents: ReportFile[]; labs: LabResult[]; patientId: string; uploadPath: string; locked?: boolean;
  /** Performs one change, then refreshes the screen. */
  run: (task: () => Promise<unknown>) => Promise<void>; onUploaded?: () => void;
}) {
  const input = useRef<HTMLInputElement>(null);
  const toast = useToast();
  const { me, creditOut } = useMe();
  const [busy, setBusy] = useState("");
  const [reading, setReading] = useState<string[]>([]);
  const [view, setView] = useState<ReportFile | null>(null);
  const [taking, setTaking] = useState<"" | "camera" | "phone">("");
  useEffect(() => onAsk((what) => { if (!locked && (what === "camera" || what === "phone")) setTaking(what); if (what === "close-reports") { setTaking(""); setView(null); } }), [locked]);
  const [edit, setEdit] = useState<{ doc: ReportFile; result?: LabResult } | null>(null);

  async function go(key: string, task: () => Promise<unknown>) {
    setBusy(key);
    try { await run(task); } catch (e) { toast(errorText(e), true); }
    setBusy("");
  }
  const canRead = !locked && me.features.report_reading && creditOut !== "all" && creditOut !== "text";
  const readable = (d: ReportFile) => d.mime === "application/pdf" || me.pictures_to_ai;
  async function read(doc: ReportFile, quiet = false) {
    setReading((r) => [...r, doc.id]);
    let failed = "";
    try { await run(async () => { try { await api(`/documents/${doc.id}/read`, { method: "POST" }); } catch (e) { failed = errorText(e); } }); } catch (e) { failed ||= errorText(e); }
    if (failed && !quiet) toast(failed, true);
    setReading((r) => r.filter((x) => x !== doc.id));
  }
  // Reports added here are read as soon as they are uploaded. Older ones wait for the button.
  const before = useRef(new Set(documents.map((d) => d.id)));
  const readRef = useRef(read);
  useEffect(() => { readRef.current = read; });
  useEffect(() => {
    for (const d of documents) if (!before.current.has(d.id)) {
      before.current.add(d.id);
      if (canRead && readable(d) && d.analysis_status === "none") readRef.current(d, true);
    }
  });
  async function upload(files: File[]) {
    setBusy("upload");
    for (const file of files) try { await run(() => api(uploadPath, { file })); } catch (e) { toast(`${file.name}: ${errorText(e)}`, true); }
    setBusy("");
    onUploaded?.();
  }
  const review = (r: LabResult, status: "confirmed" | "rejected", d = toDraft(r)) => api(`/lab-results/${r.id}`, { method: "PUT", body: { ...toBody(d), status } });

  return (
    <div className="stack">
      {!locked && <div className="row between">
        <p className="muted small">Add a PDF or picture, or photograph a paper report. {me.features.report_reading ? "Each one is read as soon as it is added." : "Values are read from text PDFs. Photos and scans need typing in."}{canRead && me.ai_provider !== "builtin" && ` Text reports go to the AI without the patient’s name. ${me.pictures_to_ai ? "Photos and scans go as they are, with any name printed on them, so cover the name first if you do not want it sent." : "Photos and scans are not sent."}`}</p>
        <div className="row"><Button icon={<Upload size={17} aria-hidden />} busy={busy === "upload"} onClick={() => input.current?.click()}>Add a file</Button><Button icon={<Camera size={17} aria-hidden />} onClick={() => setTaking("camera")}>Take a photo</Button><span className="not-phone"><Button kind="quiet" icon={<Smartphone size={17} aria-hidden />} onClick={() => setTaking("phone")}>Use my phone</Button></span></div>
        <input ref={input} type="file" accept="application/pdf,image/png,image/jpeg" hidden multiple onChange={(e) => {
          const files = [...(e.target.files ?? [])];
          e.target.value = "";
          if (files.length) upload(files);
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
              <div className="row"><Button small onClick={() => setView(doc)}>View original</Button>{canRead && readable(doc) && !reading.includes(doc.id) && <Button small icon={<Sparkles size={15} aria-hidden />} onClick={() => read(doc)}>{doc.analysis ? "Read again" : "Read with AI"}</Button>}{!locked && <Button small icon={<Plus size={16} aria-hidden />} onClick={() => setEdit({ doc })}>Enter a value</Button>}</div>
            </div>
            {reading.includes(doc.id) && <p className="row muted" role="status"><Spinner size={16} /> AI is reading this report. This can take up to a minute.</p>}
            {doc.analysis_error && !reading.includes(doc.id) && !creditOut && <Notice tone="amber">The AI could not read this report. {doc.analysis_error} The original is kept.</Notice>}
            {doc.analysis && <Reading doc={doc} locked={locked} busy={busy === `c${doc.id}`} onReview={() => go(`c${doc.id}`, () => api(`/documents/${doc.id}/read/review`, { method: "POST" }))} />}
            {doc.extraction_note && !reading.includes(doc.id) && <Notice tone="amber">{doc.extraction_note}</Notice>}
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
      {taking === "camera" && <Dialog large title="Photograph a report" onClose={() => setTaking("")}><ReportCamera usePhone={() => setTaking("phone")} onDone={async (file) => { await run(() => api(uploadPath, { file })); setTaking(""); toast("The report was added."); onUploaded?.(); }} /></Dialog>}
      {taking === "phone" && <PhoneCamera patientId={patientId} target={uploadPath.startsWith("/encounters/") ? { encounter_id: uploadPath.split("/")[2] } : { patient_id: patientId }} onArrived={() => run(async () => {})} onClose={() => setTaking("")} />}
      {view && <Dialog large title={view.filename} onClose={() => setView(null)}>
        {view.mime === "application/pdf" ? <iframe className="preview" title={view.filename} src={`/api/documents/${view.id}/file`} /> : <img className="preview" alt={`Original report ${view.filename}`} src={`/api/documents/${view.id}/file`} />}
        <a href={`/api/documents/${view.id}/file`} target="_blank" rel="noreferrer">Open in a new tab</a>
      </Dialog>}
      {edit && <ResultForm title={edit.result ? "Check this value" : "Enter a value from the report"} initial={toDraft(edit.result, edit.doc.report_date)} onClose={() => setEdit(null)}
        onSave={async (d) => { const { doc, result } = edit; await run(() => (result ? review(result, "confirmed", d) : api(`/documents/${doc.id}/results`, { body: toBody(d) }))); setEdit(null); }} />}
    </div>
  );
}
