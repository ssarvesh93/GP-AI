"use client";
import { Square } from "lucide-react";
import { useEffect, useRef, useState } from "react";
import type { Workspace } from "@/lib/types";
import { Button } from "../ui";
import { type StepProps, useAction } from "./shared";

/** Full-screen view handed to the patient. Shows only questions the doctor chose, and no clinical information. */
export function PatientQuestions({ ws, w }: { ws: Workspace; w: StepProps["w"] }) {
  const { busy, go } = useAction();
  const waiting = ws.questions.filter((q) => q.status === "authorized" && q.answer_status === "unanswered");
  const total = useRef(waiting.length);
  const heading = useRef<HTMLParagraphElement>(null);
  const [text, setText] = useState("");
  const q = waiting[0];
  useEffect(() => { setText(""); heading.current?.focus(); }, [q?.id]);
  useEffect(() => { document.body.style.overflow = "hidden"; return () => { document.body.style.overflow = ""; }; }, []);
  const save = (answer_status: string, answer = "") => go("save", () => w.act(`/questions/${q.id}`, { method: "PATCH", body: { answer_status, answer, answered_by: "patient" } }));
  const stop = () => go("stop", () => w.act("/question-mode", { body: { on: false } }));
  return (
    <div className="ask" role="dialog" aria-modal="true" aria-label="Questions for the patient">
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
      <p className="muted small" style={{ textAlign: "center" }}>If you feel very unwell, tell the doctor now.</p>
    </div>
  );
}
