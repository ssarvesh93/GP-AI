"use client";
import { Square } from "lucide-react";
import { useEffect, useRef, useState } from "react";
import { errorText } from "@/lib/api";
import type { Workspace } from "@/lib/types";
import { Button, Notice } from "../ui";
import type { StepProps } from "./shared";

/** Full-screen view handed to the patient. Shows only questions the doctor chose, and no clinical information. */
export function PatientQuestions({ ws, w }: { ws: Workspace; w: StepProps["w"] }) {
  const [busy, setBusy] = useState("");
  const [error, setError] = useState("");
  const dialog = useRef<HTMLDialogElement>(null);
  async function go(key: string, task: () => Promise<unknown>) {
    setBusy(key); setError("");
    try { await task(); } catch (e) { setError(errorText(e)); }
    setBusy("");
  }
  const waiting = ws.questions.filter((q) => q.status === "authorized" && q.answer_status === "unanswered");
  const total = useRef(waiting.length);
  const heading = useRef<HTMLParagraphElement>(null);
  const [text, setText] = useState("");
  const q = waiting[0];
  useEffect(() => { setText(""); heading.current?.focus(); }, [q?.id]);
  // A modal dialog makes the record behind it unreachable, including by keyboard.
  useEffect(() => {
    const d = dialog.current!;
    const show = () => { if (!d.open) d.showModal(); };
    // Browsers close a dialog on a second Escape or a back gesture, so open it again. Only the stop button ends this mode.
    d.addEventListener("close", show);
    show();
    document.body.style.overflow = "hidden";
    return () => { d.removeEventListener("close", show); d.close(); document.body.style.overflow = ""; };
  }, []);
  const save = (answer_status: string, answer = "") => go("save", () => w.act(`/questions/${q.id}`, { method: "PATCH", body: { answer_status, answer, answered_by: "patient" } }));
  const stop = () => go("stop", () => w.act("/question-mode", { body: { on: false } }));
  return (
    <dialog ref={dialog} className="ask" aria-label="Questions for the patient" onCancel={(e) => e.preventDefault()} onKeyDown={(e) => { if (e.key === "Escape") e.preventDefault(); }}>
      <div className="row between"><span className="muted">{q ? `Question ${total.current - waiting.length + 1} of ${total.current}` : "Finished"}</span><Button small icon={<Square size={14} aria-hidden />} busy={busy === "stop"} onClick={stop}>Stop and return to doctor</Button></div>
      <div className="body">
        {q ? <>
          <p className="question" ref={heading} tabIndex={-1} style={{ outline: "none" }}>{q.text}</p>
          <div className="field"><label htmlFor="patient-answer">Your answer</label><textarea id="patient-answer" className="input" value={text} maxLength={2000} onChange={(e) => setText(e.target.value)} /></div>
          <div className="grid2">
            <Button kind="primary" className="wide" disabled={!text.trim()} busy={busy === "save"} onClick={() => save("answered", text)}>Save my answer</Button>
            <Button disabled={!!busy} onClick={() => save("negative")}>No</Button>
            <Button disabled={!!busy} onClick={() => save("unknown")}>I do not know</Button>
            <Button className="wide" disabled={!!busy} onClick={() => save("declined")}>I prefer not to answer</Button>
          </div></> : <><p className="question" ref={heading} tabIndex={-1} style={{ outline: "none" }}>Thank you. Please hand this back to your doctor.</p><p className="muted">Your doctor will read your answers with you.</p></>}
      </div>
      {error && <Notice tone="red" role="alert">{error}</Notice>}
      <p className="muted small" style={{ textAlign: "center" }}>If you feel very unwell, tell the doctor now.</p>
    </dialog>
  );
}
