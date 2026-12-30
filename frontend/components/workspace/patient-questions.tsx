"use client";
import { Mic, Square, Volume2 } from "lucide-react";
import { useCallback, useEffect, useMemo, useRef, useState } from "react";
import { api, errorText } from "@/lib/api";
import type { Workspace } from "@/lib/types";
import type { ListeningApi } from "@/lib/use-listening";
import { useMe } from "../session";
import { Button, Notice, Spinner } from "../ui";
import type { StepProps } from "./shared";

const REPLY: Record<string, string> = { negative: "No", unknown: "Does not know", declined: "Prefers not to answer" };
type Spoken = { text: string; audio: string };

/** Without a speech service, use an English voice installed on this device. Voices that need the internet are left out, so nothing is sent. */
function deviceVoice(text: string): boolean {
  const english = window.speechSynthesis?.getVoices().filter((v) => v.localService && v.lang.startsWith("en")) ?? [];
  const voice = english.find((v) => v.lang.replace("_", "-") === "en-IN") ?? english[0];
  if (!voice) return false;
  const u = new SpeechSynthesisUtterance(text);
  u.voice = voice; u.rate = 0.9;
  window.speechSynthesis.cancel();
  window.speechSynthesis.speak(u);
  return true;
}

/** Full-screen view for the patient. GP-AI asks only the questions or topics the doctor allowed, and shows no clinical information. */
export function PatientQuestions({ ws, w, listen }: { ws: Workspace; w: StepProps["w"]; listen: ListeningApi }) {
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
  const answered = ws.questions.filter((x) => ws.interview && x.answer_status !== "unanswered" && x.created_at >= ws.interview.at).length;
  const heading = useRef<HTMLParagraphElement>(null);
  const [text, setText] = useState("");
  const [said, setSaid] = useState<Spoken | null>(null);
  const [from, setFrom] = useState<number | null>(null);
  const player = useRef<HTMLAudioElement | null>(null);
  const cache = useRef(new Map<string, Promise<Spoken>>());
  const asking = ws.interview?.state === "asking", alert = ws.interview?.state === "alert";
  const q = alert ? undefined : waiting[0];
  // Without credit, the question is read by the device in English instead. The patient is not told about credit.
  const { creditOut } = useMe();
  const speech = listen.data && !listen.data.speech_off && creditOut !== "all" && creditOut !== "speech" ? listen.data : null;
  // The language follows the patient: first the conversation, then each spoken answer. A new language starts with the next question.
  const spoken = useRef("");
  const [picked, setPicked] = useState(""); // only if someone corrects it by hand
  const known = listen.data?.patient_language ?? "en-IN";
  // eslint-disable-next-line react-hooks/exhaustive-deps
  const auto = useMemo(() => spoken.current || known, [q?.id, !listen.data]);
  const language = picked || auto;
  const id = q?.id, question = q?.text, enc = ws.encounter.id, on = !!speech;

  const quiet = useCallback(() => { player.current?.pause(); window.speechSynthesis?.cancel(); }, []);
  const fetchSpeech = useCallback((qid: string) => {
    const key = qid + language;
    if (!cache.current.has(key)) {
      const p = api<Spoken>(`/encounters/${enc}/questions/${qid}/speech`, { body: { language } });
      cache.current.set(key, p);
      p.catch(() => cache.current.delete(key));
    }
    return cache.current.get(key)!;
  }, [enc, language]);
  const say = useCallback(async (still: () => boolean = () => true) => {
    if (!id || !question) return;
    quiet(); setError("");
    if (!on) { deviceVoice(question); return; }
    setBusy("say");
    try {
      const s = await fetchSpeech(id);
      if (!still()) return;
      setSaid(s);
      player.current ??= new Audio();
      player.current.src = `data:audio/wav;base64,${s.audio}`;
      await player.current.play().catch(() => {}); // some phones wait for a tap, and the Listen button gives one
    } catch (e) { if (still()) setError(`The question could not be spoken. ${errorText(e)} Please read it instead.`); }
    if (still()) setBusy("");
  }, [fetchSpeech, id, on, question, quiet]);

  useEffect(() => { setText(""); inEnglish.current = ""; setFrom(null); setSaid(null); heading.current?.focus(); }, [id]);
  useEffect(() => { let here = true; say(() => here); return () => { here = false; quiet(); }; }, [say, quiet]);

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
  const { act } = w;
  const next = useCallback(async () => {
    setBusy("next"); setError("");
    try { await act("/interview/next", { method: "POST" }); } catch (e) { setError(errorText(e)); }
    setBusy("");
  }, [act]);
  // After each answer, GP-AI thinks of the next question until the topics the doctor allowed are complete.
  const more = asking && !q;
  useEffect(() => { if (more) next(); }, [more, next]);
  // Speech arrives in English. Typed words may be in the patient's language, so the server translates them.
  const inEnglish = useRef("");
  const save = (answer_status: string, answer = "") => go("save", () => w.act(`/questions/${q!.id}`, { method: "PATCH", body: { answer_status, answer, answered_by: "patient", ...(answer && answer !== inEnglish.current && { typed_in: language }) } }));
  const before = useRef(new Set(ws.interview ? [] : ws.questions.filter((x) => x.answer_status !== "unanswered").map((x) => x.id)));
  const done = ws.questions.filter((x) => x.status === "authorized" && x.answer_status !== "unanswered" && (ws.interview ? x.created_at >= ws.interview.at : !before.current.has(x.id)));
  const log = useRef<HTMLOListElement>(null);
  useEffect(() => { log.current?.scrollTo({ top: log.current.scrollHeight }); }, [done.length, id, text]);
  const stop = () => go("stop", () => w.act("/question-mode", { body: { on: false } }));
  const canSpeak = on && listen.mic === "on";
  const speak = () => {
    quiet();
    if (from === null) { setError(""); setFrom(listen.beginAnswer()); return; }
    go("hear", async () => {
      const heard = await listen.endAnswer(from);
      setFrom(null);
      if (!heard.text) throw new Error("Nothing was heard. Please try again, or type your answer.");
      if (speech && heard.language in speech.languages) spoken.current = heard.language;
      setText((t) => { const all = t.trim() ? `${t.trim()} ${heard.text}` : heard.text; if (t.trim() === inEnglish.current.trim()) inEnglish.current = all; return all; });
    }).finally(() => setFrom(null));
  };
  return (
    <dialog ref={dialog} className="ask" aria-label="Questions for the patient" onCancel={(e) => e.preventDefault()} onKeyDown={(e) => { if (e.key === "Escape") e.preventDefault(); }}>
      <div className="row between"><span className="muted">{more ? "" : !q ? "Finished" : asking ? `Question ${answered + 1}` : `Question ${total.current - waiting.length + 1} of ${total.current}`}</span>
        <div className="row">{speech && q && <select className="input" style={{ width: "auto" }} aria-label="Language" value={language} onChange={(e) => setPicked(e.target.value)}>{Object.entries(speech.languages).map(([k, v]) => <option key={k} value={k}>{v}</option>)}</select>}
          <Button small icon={<Square size={14} aria-hidden />} busy={busy === "stop"} onClick={stop}>Stop and return to doctor</Button></div></div>
      <div className="body">
        {q ? <>
          <div className="stack tight"><p className="question" ref={heading} tabIndex={-1} style={{ outline: "none" }} lang={said ? language : "en"}>{said?.text ?? q.text}</p>
            {said && language !== "en-IN" && <p className="muted">{q.text}</p>}
            <div><Button icon={<Volume2 size={19} aria-hidden />} busy={busy === "say"} onClick={() => say()}>Hear the question</Button></div></div>
          {canSpeak && <Button kind={from === null ? undefined : "primary"} busy={busy === "hear"} disabled={busy === "save"} icon={from === null ? <Mic size={20} aria-hidden /> : <Square size={17} aria-hidden />} onClick={speak}>{busy === "hear" ? "Writing down your answer" : from === null ? "Speak your answer" : "I have finished speaking"}</Button>}
          <div className="field"><label htmlFor="patient-answer">Your answer</label>{canSpeak && <span className="hint">What you say is written here in English. You can also type in your own language.</span>}<textarea id="patient-answer" className="input" value={text} maxLength={2000} onChange={(e) => setText(e.target.value)} /></div>
          <div className="grid2">
            <Button kind="primary" className="wide" disabled={!text.trim() || from !== null || busy === "hear"} busy={busy === "save"} onClick={() => save("answered", text)}>Save my answer</Button>
            <Button disabled={busy === "save" || busy === "hear"} onClick={() => save("negative")}>No</Button>
            <Button disabled={busy === "save" || busy === "hear"} onClick={() => save("unknown")}>I do not know</Button>
            <Button className="wide" disabled={busy === "save" || busy === "hear"} onClick={() => save("declined")}>I prefer not to answer</Button>
          </div></> : more ? <div className="stack" role="status">{error ? <div><Button kind="primary" onClick={next}>Try again</Button></div> : <><p className="question">Thank you. One moment, please.</p><p className="row muted"><Spinner /> The next question is coming.</p></>}</div> : <><p className="question" ref={heading} tabIndex={-1} style={{ outline: "none" }}>{alert ? "Please hand this to your doctor now." : "Thank you. Please hand this back to your doctor."}</p><p className="muted">{alert ? "Your doctor would like to talk with you about your answer." : "Your doctor will read your answers with you."}</p></>}
      </div>
      {error && <Notice tone="red" role="alert">{error}</Notice>}
      {(done.length > 0 || q) && <section className="log" aria-label="Conversation in English"><h2>Conversation in English</h2>
        <ol ref={log} tabIndex={0}>{done.map((x) => <li key={x.id}><p><span className="muted small">GP-AI</span> {x.text}</p><p><span className="muted small">Patient</span> <strong>{x.answer_status === "answered" ? x.answer : REPLY[x.answer_status]}</strong></p></li>)}
          {q && <li><p><span className="muted small">GP-AI</span> {q.text}</p><p><span className="muted small">Patient</span> {text.trim() ? <strong>{text}</strong> : <span className="muted">{from !== null ? "Speaking now" : busy === "hear" ? "Being translated" : "Waiting for the reply"}</span>}</p></li>}</ol></section>}
      <p className="muted small" style={{ textAlign: "center" }}>If you feel very unwell, tell the doctor now.</p>
    </dialog>
  );
}
