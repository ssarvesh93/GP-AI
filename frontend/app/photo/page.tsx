"use client";
import { useEffect, useState } from "react";
import { ReportCamera } from "@/components/report-camera";
import { Button, Loading, Notice } from "@/components/ui";

/** Opened by the QR code on the doctor's computer. It can only add photos to one patient. */
export default function PhotoPage() {
  const [key, setKey] = useState("");
  const [patient, setPatient] = useState("");
  const [error, setError] = useState("");
  const [sent, setSent] = useState(0);
  const [again, setAgain] = useState(true);
  async function ask(k: string, file?: File) {
    const form = new FormData();
    if (file) form.append("file", file);
    let r: Response;
    try { r = await fetch("/api/photo", { method: file ? "POST" : "GET", headers: { "X-GPAI": "1", "X-Photo-Key": k }, body: file ? form : undefined, cache: "no-store" }); }
    catch { throw new Error("GP-AI could not be reached. Check the internet connection of this phone, then try again. The photos are still here."); }
    const data = await r.json().catch(() => null);
    if (!r.ok || !data) throw new Error(data?.detail ?? "GP-AI is not answering. Try again in a moment.");
    return data as { patient: string };
  }
  useEffect(() => {
    const open = () => { const k = window.location.hash.slice(1); setError(""); setPatient(""); setSent(0); setAgain(true); setKey(k); ask(k).then((d) => setPatient(d.patient)).catch((e) => setError(e.message)); };
    open();
    window.addEventListener("hashchange", open); // a new code scanned into the same tab
    return () => window.removeEventListener("hashchange", open);
  }, []);
  return <main className="page narrow" style={{ padding: "18px 14px 40px" }}>
    <title>Photo of a report | GP-AI</title>
    {error ? <Notice tone="amber" role="alert">{error}</Notice> : !patient ? <Loading label="Opening the camera page" /> : <>
      <div><h1>Photo of a report</h1><p>For patient <strong>{patient}</strong>. Check that your computer shows the same number.</p></div>
      {sent > 0 && <Notice tone="green" role="status"><strong>{sent === 1 ? "The report is" : `${sent} reports are`} on your computer.</strong> {!again && "You can close this page."}</Notice>}
      {again ? <section className="sheet"><ReportCamera key={sent} onDone={async (f) => { await ask(key, f); setSent((n) => n + 1); setAgain(false); }} /></section>
        : <div><Button kind="primary" onClick={() => setAgain(true)}>Photograph another report</Button></div>}
    </>}
  </main>;
}
