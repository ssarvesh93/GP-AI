"use client";
import { Mic, Square, Volume2 } from "lucide-react";
import { useCallback, useEffect, useRef, useState } from "react";
import { api, errorText } from "@/lib/api";
import type { Workspace } from "@/lib/types";
import type { ListeningApi } from "@/lib/use-listening";
import { useMe } from "../session";
import { Button, Notice, Spinner } from "../ui";
import type { StepProps } from "./shared";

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
  const [language, setLanguage] = useState(() => {
    const heard = listen.data?.recordings.flatMap((r) => r.parts).findLast((p) => p.language && !p.typed)?.language ?? "";
    return listen.data && heard in listen.data.languages ? heard : "en-IN";
  });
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

  useEffect(() => { setText(""); setFrom(null); setSaid(null); heading.current?.focus(); }, [id]);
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
  const save = (answer_status: string, answer = "") => go("save", () => w.act(`/questions/${q!.id}`, { method: "PATCH", body: { answer_status, answer, answered_by: "patient" } }));
  const stop = () => go("stop", () => w.act("/question-mode", { body: { on: false } }));
  const canSpeak = on && listen.mic === "on";
  const speak = () => {
    quiet();
    if (from === null) { setError(""); setFrom(listen.beginAnswer()); return; }
    go("hear", async () => {
      const heard = await listen.endAnswer(from);
      setFrom(null);
      if (!heard) throw new Error("Nothing was heard. Please try again, or type your answer.");
      setText((t) => (t.trim() ? `${t.trim()} ${heard}` : heard));
    }).finally(() => setFrom(null));
  };
  return (
    <dialog ref={dialog} className="ask" aria-label="Questions for the patient" onCancel={(e) => e.preventDefault()} onKeyDown={(e) => { if (e.key === "Escape") e.preventDefault(); }}>
      <div className="row between"><span className="muted">{more ? "" : !q ? "Finished" : asking ? `Question ${answered + 1}` : `Question ${total.current - waiting.length + 1} of ${total.current}`}</span>
        <div className="row">{speech && q && <select className="input" style={{ width: "auto" }} aria-label="Language" value={language} onChange={(e) => setLanguage(e.target.value)}>{Object.entries(speech.languages).map(([k, v]) => <option key={k} value={k}>{v}</option>)}</select>}
          <Button small icon={<Square size={14} aria-hidden />} busy={busy === "stop"} onClick={stop}>Stop and return to doctor</Button></div></div>
      <div className="body">
        {q ? <>
          <div className="stack tight"><p className="question" ref={heading} tabIndex={-1} style={{ outline: "none" }} lang={said ? language : "en"}>{said?.text ?? q.text}</p>
            {said && language !== "en-IN" && <p className="muted">{q.text}</p>}
            <div><Button icon={<Volume2 size={19} aria-hidden />} busy={busy === "say"} onClick={() => say()}>Hear the question</Button></div></div>
          {canSpeak && <Button kind={from === null ? undefined : "primary"} busy={busy === "hear"} disabled={busy === "save"} icon={from === null ? <Mic size={20} aria-hidden /> : <Square size={17} aria-hidden />} onClick={speak}>{busy === "hear" ? "Writing down your answer" : from === null ? "Speak your answer" : "I have finished speaking"}</Button>}
          <div className="field"><label htmlFor="patient-answer">Your answer</label>{canSpeak && <span className="hint">What you say is written here in English. You can change it.</span>}<textarea id="patient-answer" className="input" value={text} maxLength={2000} onChange={(e) => setText(e.target.value)} /></div>
          <div className="grid2">
            <Button kind="primary" className="wide" disabled={!text.trim() || from !== null || busy === "hear"} busy={busy === "save"} onClick={() => save("answered", text)}>Save my answer</Button>
            <Button disabled={busy === "save" || busy === "hear"} onClick={() => save("negative")}>No</Button>
            <Button disabled={busy === "save" || busy === "hear"} onClick={() => save("unknown")}>I do not know</Button>
            <Button className="wide" disabled={busy === "save" || busy === "hear"} onClick={() => save("declined")}>I prefer not to answer</Button>
          </div></> : more ? <div className="stack" role="status">{error ? <div><Button kind="primary" onClick={next}>Try again</Button></div> : <><p className="question">Thank you. One moment, please.</p><p className="row muted"><Spinner /> The next question is coming.</p></>}</div> : <><p className="question" ref={heading} tabIndex={-1} style={{ outline: "none" }}>{alert ? "Please hand this to your doctor now." : "Thank you. Please hand this back to your doctor."}</p><p className="muted">{alert ? "Your doctor would like to talk with you about your answer." : "Your doctor will read your answers with you."}</p></>}
      </div>
      {error && <Notice tone="red" role="alert">{error}</Notice>}
      <p className="muted small" style={{ textAlign: "center" }}>If you feel very unwell, tell the doctor now.</p>
    </dialog>
  );
}
