"use client";
import { Check, ChevronDown, ChevronUp, Mic, Pause, Pencil, Play, Square, Volume2 } from "lucide-react";
import { type ReactNode, useCallback, useEffect, useMemo, useRef, useState } from "react";
import { api, errorText } from "@/lib/api";
import type { Question, Workspace } from "@/lib/types";
import type { ListeningApi } from "@/lib/use-listening";
import { deviceVoice } from "@/lib/voice";
import { useMe } from "../session";
import { Button, Checkbox, Notice, Spinner, useToast } from "../ui";
import type { StepProps } from "./shared";

const REPLY: Record<string, string> = { negative: "No", unknown: "Does not know", declined: "Prefers not to answer" };
type Spoken = { text: string; audio: string };
type Phase = "" | "speaking" | "listening" | "writing" | "heard";
/** The patient did not start to speak in this time. */
const SILENCE = 12_000;

/** A short reply that means one of the fixed answers. Anything longer is kept as it was said. */
function meaning(text: string): string {
  const t = text.toLowerCase().replace(/[^a-z' ]/g, " ").replace(/\s+/g, " ").trim();
  if (/^(no|nope|not at all|no (doctor|sir|madam|ma'am)|no no)$/.test(t)) return "negative";
  if (/^(i )?(do not|don't) know( (doctor|sir|madam|ma'am))?$/.test(t)) return "unknown";
  if (/^i (do not|don't) want to (say|answer|tell)( (that|this|it))?$/.test(t)) return "declined";
  if (/^(what|pardon|sorry|(please )?(repeat|say) (it|that|the question)?( again)?( please)?|(can|could) you (please )?(repeat|say)( (it|that|the question))?( again)?( please)?)$/.test(t)) return "again";
  return "answered";
}

/**
 * GP-AI asks the patient by voice and registers each reply when the patient stops talking. The patient does not see this screen.
 * This is a small window for the doctor. The page behind it stays where it was and can be used.
 */
export function PatientQuestions({ ws, w, listen }: { ws: Workspace; w: StepProps["w"]; listen: ListeningApi }) {
  const toast = useToast();
  const { creditOut } = useMe();
  const [busy, setBusy] = useState("");
  const [error, setError] = useState("");
  const [note, setNote] = useState("");
  const [phase, setPhase] = useState<Phase>("");
  const [reply, setReply] = useState("");
  const [paused, setPaused] = useState(false);
  const [round, setRound] = useState(0); // asks the same question again
  const [byHand, setByHand] = useState(false);
  const [text, setText] = useState("");
  const [small, setSmall] = useState(false);
  const [agreed, setAgreed] = useState(false);
  const [slow, setSlow] = useState(false);
  const enough = useRef(false);
  const player = useRef<HTMLAudioElement | null>(null);
  const cache = useRef(new Map<string, Promise<Spoken>>());

  const waiting = ws.questions.filter((q) => q.status === "authorized" && q.answer_status === "unanswered");
  const total = useRef(waiting.length);
  const asking = ws.interview?.state === "asking", alert = ws.interview?.state === "alert";
  const q = alert ? undefined : waiting[0];
  const before = useRef(new Set(ws.interview ? [] : ws.questions.filter((x) => x.answer_status !== "unanswered").map((x) => x.id)));
  const done = ws.questions.filter((x) => x.status === "authorized" && x.answer_status !== "unanswered" && (ws.interview ? x.created_at >= ws.interview.at : !before.current.has(x.id)));

  // Without credit, the question is read by the device in English instead.
  const speech = listen.data && !listen.data.speech_off && creditOut !== "all" && creditOut !== "speech" ? listen.data : null;
  // The language follows the patient: first the conversation, then each reply. A new language starts with the next question.
  const spoken = useRef("");
  const [picked, setPicked] = useState(""); // only if the doctor corrects it by hand
  const known = listen.data?.patient_language ?? "en-IN";
  // eslint-disable-next-line react-hooks/exhaustive-deps
  const auto = useMemo(() => spoken.current || known, [q?.id, !listen.data]);
  const language = picked || auto;
  const id = q?.id, question = q?.text, enc = ws.encounter.id, on = !!speech, ready = !!listen.data;
  const canHear = on && listen.mic === "on";
  const { act } = w, { hush, beginAnswer, awaitReply } = listen;

  const quiet = useCallback(() => { player.current?.pause(); window.speechSynthesis?.cancel(); }, []);
  const fetchSpeech = useCallback((path: string, body: object) => {
    const key = path + JSON.stringify(body);
    if (!cache.current.has(key)) {
      const p = api<Spoken>(`/encounters/${enc}${path}`, { body });
      cache.current.set(key, p);
      p.catch(() => cache.current.delete(key));
    }
    return cache.current.get(key)!;
  }, [enc]);
  /** Says something to the patient, and ends when it has been said. GP-AI's own voice stays out of the recording. */
  const speak = useCallback(async (english: string, path: string, body: object, still: () => boolean) => {
    quiet();
    try {
      if (!on) { hush(true); await new Promise<void>((end) => { if (!deviceVoice(english, end)) end(); }); return; }
      const s = await fetchSpeech(path, body);
      if (!still()) return;
      const a = player.current ??= new Audio();
      a.src = `data:audio/wav;base64,${s.audio}`;
      hush(true);
      await new Promise<void>((end) => { a.onended = a.onpause = a.onerror = () => end(); a.play().catch(() => end()); });
    } finally { hush(false); }
  }, [fetchSpeech, hush, on, quiet]);
  const phrase = useCallback((key: string, english: string, still: () => boolean) => speak(english, "/phrases/speech", { key, language }, still).catch(() => {}), [language, speak]);
  const save = useCallback((qid: string, body: object) => act(`/questions/${qid}`, { method: "PATCH", body }), [act]);

  useEffect(() => { setText(""); setReply(""); setNote(""); setError(""); }, [id]);

  // One question: say it, listen, and register the reply. Leaving this effect, for any reason, ends it at once.
  useEffect(() => {
    if (!id || !question || paused || !ready) { setPhase(""); return; }
    let here = true;
    const still = () => here;
    let slowly: ReturnType<typeof setTimeout> | undefined;
    (async () => {
      for (let turn = 1; here; turn++) {
        setPhase("speaking"); setReply(""); setSlow(false); clearTimeout(slowly);
        try { await speak(question, `/questions/${id}/speech`, { language }, still); } catch (e) { if (here) setError(`The question could not be spoken. ${errorText(e)} Please read it to the patient.`); }
        if (!here) return;
        if (!canHear) return setPhase("");
        await new Promise((r) => setTimeout(r, 350)); // the room echoes for a moment
        if (!here) return;
        setPhase("listening"); enough.current = false;
        slowly = setTimeout(() => { if (here) setSlow(true); }, 15_000);
        try {
          const heard = await awaitReply(beginAnswer(), { silence: SILENCE, still, enough, onPhase: (p, t) => { if (here) { setPhase(p); setReply(t); } } });
          if (!heard || !here) return;
          if (heard.why) {
            if (turn > 2) { setPaused(true); setNote("There was no clear reply after three tries, so GP-AI paused. Nothing is saved for this question. Press Continue, or type the reply."); return; }
            setNote(turn === 1 ? (heard.why === "silent" ? "No reply was heard. GP-AI is asking again." : "The reply was not clear. GP-AI is asking again.")
              : "There is still no clear reply. GP-AI asks once more.");
            setPhase("speaking");
            await phrase(heard.why, heard.why === "silent" ? "Sorry, I could not hear you." : "Sorry, I did not understand you. Please say it again.", still);
            continue;
          }
          const what = meaning(heard.text);
          if (what === "again") { turn = 0; continue; }
          setNote("");
          if (speech && heard.language in speech.languages) spoken.current = heard.language;
          await save(id, { answer_status: what, answer: what === "answered" ? heard.text : "", answered_by: "patient" });
        } catch (e) { if (here) { setPhase(""); setPaused(true); setError(`The reply was not registered. ${errorText(e)} Press Continue to ask again, or type the reply.`); } }
        return;
      }
    })();
    return () => { here = false; clearTimeout(slowly); quiet(); };
    // eslint-disable-next-line react-hooks/exhaustive-deps
  }, [id, question, paused, ready, canHear, language, round, speak, phrase, save, beginAnswer, awaitReply, quiet]);

  const next = useCallback(async () => {
    setBusy("next"); setError("");
    try { await act("/interview/next", { method: "POST" }); } catch (e) { setError(errorText(e)); }
    setBusy("");
  }, [act]);
  // After each answer, GP-AI thinks of the next question until the topics the doctor allowed are complete.
  const more = asking && !q;
  useEffect(() => { if (more) next(); }, [more, next]);
  const stop = useCallback(async () => {
    setBusy("stop"); setError("");
    try { await act("/question-mode", { body: { on: false } }); } catch (e) { setError(errorText(e)); }
    setBusy("");
  }, [act]);

  // At the end the patient is told, and the window closes by itself. After a critical alert it stays, so that the doctor sees why.
  const finished = !q && !more && ready;
  useEffect(() => {
    if (!finished) return;
    let here = true;
    (async () => {
      await phrase(alert ? "alert" : "thanks", alert ? "Thank you. The doctor will talk with you now." : "Thank you. The doctor will go on now.", () => here);
      if (!here || alert) return;
      toast("GP-AI finished asking. The replies wait for your review on the History page.");
      stop();
    })();
    return () => { here = false; quiet(); };
    // eslint-disable-next-line react-hooks/exhaustive-deps
  }, [finished, alert]);

  const log = useRef<HTMLOListElement>(null);
  useEffect(() => { log.current?.scrollTo({ top: log.current.scrollHeight }); }, [done.length, small]);
  const enter = async (answer_status: string, answer = "") => {
    setBusy("save"); setError("");
    // Entered by the doctor. Words in the letters of an Indian language are translated by the server.
    try { await save(id!, { answer_status, answer, answered_by: "doctor", ...(/[\u0600-\u1CFF]/.test(answer) && { typed_in: language }) }); setPaused(false); setByHand(false); } catch (e) { setError(errorText(e)); }
    setBusy("");
  };
  const status: Record<Phase, ReactNode> = {
    "": paused ? <><Pause size={18} aria-hidden /> Paused. Nothing is registered now.</> : canHear ? null : <>Ask the patient, then enter the reply.</>,
    speaking: <><Volume2 size={18} aria-hidden /> Speaking to the patient</>,
    listening: <><Mic size={18} aria-hidden /><Meter level={listen.level} /> Listening to the patient</>,
    writing: <><Spinner size={18} /> Writing down the reply</>,
    heard: <><Check size={18} aria-hidden /> Registered</>,
  };
  const number = q ? (ws.interview ? `Question ${done.length + 1}` : `Question ${total.current - waiting.length + 1} of ${total.current}`) : "";
  return <aside className="asking stack tight" aria-label="GP-AI is asking the patient">
    <div className="row between" style={{ flexWrap: "nowrap" }}>
      <p><strong>{alert ? "GP-AI stopped asking" : "GP-AI is asking the patient"}</strong> <span className="muted small">{number}</span></p>
      <button className="icon-btn" aria-label={small ? "Show more" : "Show less"} aria-expanded={!small} onClick={() => setSmall(!small)}>{small ? <ChevronUp size={19} /> : <ChevronDown size={19} />}</button>
    </div>
    {q && <p className="question">{q.text}</p>}
    {q && status[phase] && <p className={`row state ${phase}`} role="status">{status[phase]}</p>}
    {q && reply && <p>Patient: <strong>{reply}</strong></p>}
    {more && !error && <p className="row muted" role="status"><Spinner size={18} /> Choosing the next question</p>}
    {more && error && busy !== "next" && <div><Button small kind="primary" onClick={next}>Try again</Button></div>}
    {finished && (alert ? <Notice tone="red" role="alert">A reply raised a critical alert. Please look at the safety checks on this page.</Notice> : <p role="status">All questions are answered.</p>)}
    {note && q && <Notice tone="amber" role="status">{note}</Notice>}
    {(error || listen.error) && <Notice tone="red" role="alert">{error || listen.error}</Notice>}
    {q && on && listen.mic === "off" && <div className="stack tight"><p className="small">The recording is off, so replies are not heard. Turn it on and GP-AI registers each reply by itself.</p>
      <Checkbox checked={agreed} onChange={setAgreed}>The patient agreed to be recorded.</Checkbox>
      <div><Button small kind="primary" icon={<Mic size={16} aria-hidden />} disabled={!agreed} onClick={() => listen.start("unknown")}>Turn on the microphone</Button></div></div>}
    <div className="row">
      {q && canHear && <Button small icon={paused ? <Play size={15} aria-hidden /> : <Pause size={15} aria-hidden />} onClick={() => { setError(""); setPaused(!paused); }}>{paused ? "Continue" : "Pause"}</Button>}
      {q && !paused && !small && <Button small icon={<Volume2 size={15} aria-hidden />} disabled={phase === "writing" || phase === "heard"} onClick={() => setRound(round + 1)}>Ask again</Button>}
      {q && canHear && !small && <Button small icon={<Pencil size={15} aria-hidden />} aria-expanded={byHand} onClick={() => { setByHand(!byHand); setPaused(!byHand); }}>Type the reply</Button>}
      {phase === "listening" && slow && <Button small icon={<Check size={15} aria-hidden />} onClick={() => { enough.current = true; }}>The reply is complete</Button>}
      {q && speech && !small && <select className="input" style={{ width: "auto", minHeight: 36, paddingBlock: 4 }} aria-label="Language spoken to the patient" value={language} onChange={(e) => setPicked(e.target.value)}>{Object.entries(speech.languages).map(([k, v]) => <option key={k} value={k}>{v}</option>)}</select>}
      <Button small icon={<Square size={13} aria-hidden />} busy={busy === "stop"} onClick={stop}>{finished ? "Close" : "Stop asking"}</Button>
    </div>
    {q && !small && (byHand || !canHear) && <form className="stack tight" onSubmit={(e) => { e.preventDefault(); if (text.trim()) enter("answered", text.trim()); }}>
      <input className="input" aria-label="Reply of the patient" placeholder="Reply of the patient" maxLength={2000} value={text} onChange={(e) => setText(e.target.value)} />
      <div className="row"><Button small type="submit" kind="primary" busy={busy === "save"} disabled={!text.trim()}>Save</Button>{Object.entries(REPLY).map(([k, v]) => <Button key={k} small disabled={busy === "save"} onClick={() => enter(k)}>{v}</Button>)}</div></form>}
    {!small && !byHand && done.length > 0 && <section className="log" aria-label="Replies so far, in English"><h3>Replies so far, in English</h3>
      <ol ref={log} tabIndex={0}>{done.map((x) => <Reply key={x.id} q={x} save={save} />)}</ol></section>}
    {!small && !byHand && !finished && canHear && <p className="muted small">Everything said while GP-AI listens counts as the reply. Press Pause before you speak yourself.</p>}
  </aside>;
}

function Meter({ level }: { level: number }) {
  const lit = Math.min(4, Math.round(Math.sqrt(level) * 12));
  return <span className="meter" aria-hidden>{[0, 1, 2, 3].map((i) => <i key={i} className={i < lit ? "on" : ""} style={{ height: 5 + i * 3 }} />)}</span>;
}

/** One reply, which the doctor can correct at once while GP-AI goes on. */
function Reply({ q, save }: { q: Question; save: (id: string, body: object) => Promise<unknown> }) {
  const said = q.answer_status === "answered" ? q.answer : REPLY[q.answer_status];
  const [text, setText] = useState<string | null>(null);
  const [busy, setBusy] = useState(false);
  const [error, setError] = useState("");
  if (text === null) return <li><p className="muted small">{q.text}</p><p className="row between" style={{ flexWrap: "nowrap" }}><strong>{said}</strong><button className="icon-btn" aria-label={`Correct the reply to: ${q.text}`} title="Correct" onClick={() => setText(said)}><Pencil size={16} /></button></p></li>;
  return <li><form className="stack tight" onSubmit={async (e) => {
    e.preventDefault(); setBusy(true); setError("");
    try { await save(q.id, { answer_status: "answered", answer: text.trim(), answered_by: "doctor" }); setText(null); } catch (x) { setError(errorText(x)); }
    setBusy(false);
  }}><label className="small" htmlFor={`fix-${q.id}`}>{q.text}</label><input id={`fix-${q.id}`} className="input" autoFocus maxLength={2000} value={text} onChange={(e) => setText(e.target.value)} />
    {error && <p className="small bad" role="alert">{error}</p>}
    <div className="row"><Button small type="submit" kind="primary" busy={busy} disabled={!text.trim()}>Save</Button><Button small onClick={() => setText(null)}>Cancel</Button></div></form></li>;
}
