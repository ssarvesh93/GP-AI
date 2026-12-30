"use client";
import { Check, CircleHelp, MessagesSquare } from "lucide-react";
import { useState } from "react";
import type { Interview, Workspace } from "@/lib/types";
import { useMe } from "../session";
import { Button, Checkbox, Dialog, Notice } from "../ui";
import { DeviceVoiceNotice } from "../voice-samples";
import { type StepProps, useAction } from "./shared";

type Props = { w: StepProps["w"]; ws: Workspace; small?: boolean };

/** One permission from the doctor: GP-AI then asks the patient, question by question, until the chosen topics are complete. */
export function AskUntilComplete({ w, ws, small }: Props) {
  const { me, creditOut } = useMe();
  const { busy, go } = useAction();
  const [open, setOpen] = useState(false);
  const [off, setOff] = useState<string[]>([]);
  if (!me.features.continuous_questions || ws.encounter.question_mode) return null;
  const chosen = ws.interview_topics.filter((t) => !off.includes(t.key));
  const noAi = me.ai_provider === "builtin" || creditOut === "all" || creditOut === "text";
  const start = () => go("start", () => w.act("/interview", { body: { topics: chosen.map((t) => t.key) } })).then((ok) => { if (ok) setOpen(false); });
  return <>
    <Button small={small} icon={<MessagesSquare size={small ? 16 : 17} aria-hidden />} onClick={() => setOpen(true)}>{ws.interview && ws.interview.state !== "complete" ? "Let the AI continue asking" : "Let the AI ask until it has enough"}</Button>
    {open && <Dialog title="Let the AI ask the patient" onClose={() => setOpen(false)}>
      <form className="stack" onSubmit={(e) => { e.preventDefault(); start(); }}>
        <p>GP-AI asks the patient one question at a time by voice, and registers each reply when the patient stops talking. You see everything in a small window and can go on using this page. It chooses each question from the answers so far, and stops when these topics are complete. You do not approve each question before it is asked.</p>
        <fieldset className="stack tight" style={{ border: 0, padding: 0, margin: 0 }}><legend className="label">It may ask about</legend>
          <div className="grid2">{ws.interview_topics.map((t) => <Checkbox key={t.key} checked={!off.includes(t.key)} onChange={(v) => setOff(v ? off.filter((k) => k !== t.key) : [...off, t.key])}>{t.label}</Checkbox>)}</div></fieldset>
        <p className="small">What is already recorded is not asked again. A critical safety alert ends the questions at once. You can pause or stop at any time, correct a reply at once, and every reply waits for your review.</p>
        {noAi && <Notice tone="amber">{me.ai_provider === "builtin" ? "No AI service is connected" : "The AI credit is used up"}, so GP-AI will use a prepared list of questions instead of following the answers.</Notice>}
        <DeviceVoiceNotice />
        <p className="small">The questions are spoken in the patient’s language, as heard in the conversation. Keep the microphone on, because replies are heard through it.</p>
        <div className="row"><Button type="submit" kind="primary" busy={!!busy} disabled={!chosen.length}>Start asking</Button><Button kind="quiet" onClick={() => setOpen(false)}>Cancel</Button></div>
      </form>
    </Dialog>}
  </>;
}

const ENDED: Record<Interview["state"], string> = {
  asking: "GP-AI is asking the patient now.", complete: "GP-AI finished asking.", stopped: "The questions were stopped before they were complete.",
  limit: "GP-AI stopped after 25 questions. Some topics are still open.", alert: "GP-AI stopped asking because an answer raised a critical alert. Please look at the alert first.",
};
const LEFT = { missing: "Not asked or not complete", unavailable: "Patient did not know or did not want to say", unclear: "Still unclear after asking", not_needed: "Not needed for this complaint", known: "" } as const;

/** What was found out for each topic, and what is left for the doctor. */
export function InterviewResult({ ws }: { ws: Workspace }) {
  const s = ws.interview;
  if (!s) return null;
  const known = s.topics.filter((t) => t.state === "known"), rest = s.topics.filter((t) => t.state !== "known");
  return <div className="pencil-box stack tight">
    <p role="status"><strong>{ENDED[s.state]}</strong> {known.length} of {s.topics.length} topics have an answer.</p>
    {s.prepared && <p className="small">Some questions came from the prepared list, not from AI.</p>}
    {rest.length > 0 && <ul className="lines">{rest.map((t) => <li key={t.key} className="row between" style={{ padding: "6px 0" }}><span className="row" style={{ gap: 6 }}><CircleHelp size={16} aria-hidden />{t.label}</span><span className="muted small">{LEFT[t.state]}</span></li>)}</ul>}
    {known.length > 0 && <details><summary>Topics with an answer ({known.length})</summary><ul className="lines" style={{ marginTop: 8 }}>{known.map((t) => <li key={t.key} style={{ padding: "6px 0" }}><span className="row" style={{ gap: 6 }}><Check size={16} aria-hidden />{t.label}</span>{t.quote && <span className="muted small">{t.quote}</span>}</li>)}</ul></details>}
    <p className="small">GP-AI judged this from the answers and can be wrong. Please check the answers below.</p>
  </div>;
}
