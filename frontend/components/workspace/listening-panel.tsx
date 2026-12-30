"use client";
import { Check, Ear, Lightbulb, MessageCircleQuestion, Mic, Pencil, Plus, RefreshCw, Square, Trash2, Volume2 } from "lucide-react";
import { useEffect, useState } from "react";
import { api } from "@/lib/api";
import { serverFetch } from "@/lib/gate";
import { onAsk } from "@/lib/connection";
import { dateTime, time } from "@/lib/format";
import { micProblem } from "@/lib/recorder";
import type { ConversationSummary, Recording, Workspace } from "@/lib/types";
import type { ListeningApi } from "@/lib/use-listening";
import { useMe } from "../session";
import { Button, Checkbox, Confirmed, Dialog, Notice, Spinner, Suggested, TextArea, TextField, Unverified, useToast } from "../ui";
import { AskUntilComplete } from "./interview";
import { type StepProps, useAction } from "./shared";

const clock = (s: number) => `${Math.floor(s / 60)}:${String(Math.floor(s % 60)).padStart(2, "0")}`;
type Props = { listen: ListeningApi; w: StepProps["w"]; ws: Workspace; locked: boolean };

/** Stays in the header while the doctor scrolls or changes step. */
export function ListeningChip({ listen }: { listen: ListeningApi }) {
  if (listen.mic !== "on") return null;
  return <span className="row" style={{ gap: 8 }}><span className="tag pen"><Meter level={listen.level} />Listening {clock(listen.seconds)}</span><Button small icon={<Square size={13} aria-hidden />} onClick={listen.stop}>Stop</Button></span>;
}

function Meter({ level }: { level: number }) {
  const lit = Math.min(4, Math.round(Math.sqrt(level) * 12));
  return <span className="meter" aria-hidden>{[0, 1, 2, 3].map((i) => <i key={i} className={i < lit ? "on" : ""} style={{ height: 5 + i * 3 }} />)}</span>;
}

function StartDialog({ listen, onClose }: { listen: ListeningApi; onClose: () => void }) {
  const { me, creditOut } = useMe();
  const [agreed, setAgreed] = useState(false);
  const d = listen.data!;
  const problem = micProblem();
  const off = d.speech_off || creditOut === "all" || creditOut === "speech";
  const drishti = me.features.drishti && !off;
  return <Dialog title={drishti ? "Turn on the microphone and Drishti" : "Turn on the microphone"} onClose={onClose}>
    <p>GP-AI will record this consultation, save the recording in the patient’s record, and suggest things to ask while you talk.</p>
    {off ? <Notice tone="amber">The recording will be saved, but not turned into text yet. {d.speech_off || "The AI credit is used up. The recording can be turned into text after credit is added."}</Notice> : <p className="small">The sound is sent to Sarvam AI, which turns it into English text. It can include names that are spoken aloud.</p>}
    {problem ? <Notice tone="amber" role="alert">{problem}</Notice> : <form className="stack" onSubmit={(e) => { e.preventDefault(); listen.start("unknown", drishti); onClose(); }}>
      <p className="small">GP-AI finds out by itself which language is spoken, and speaks to the patient in that language.</p>
      {drishti && <p className="small"><strong>Drishti</strong> is your voice assistant. Say “Drishti” first, for example “Drishti, open medicines” or “Drishti, help”. Commands are kept apart from the conversation, and Drishti asks you before anything is saved.</p>}
      <Checkbox checked={agreed} onChange={setAgreed}>I told the patient that this will be recorded and used by software, and the patient agreed.</Checkbox>
      <div className="row"><Button type="submit" kind="primary" icon={<Mic size={17} aria-hidden />} disabled={!agreed}>{drishti ? "Record, with Drishti" : "Start listening"}</Button>{drishti && !listen.awake && <Button disabled={!agreed} onClick={() => { listen.startDrishti(); onClose(); }}>Only Drishti, do not record</Button>}<Button kind="quiet" onClick={onClose}>Cancel</Button></div>
    </form>}
  </Dialog>;
}

function Suggestions({ listen, w, ws, locked }: Props) {
  const { busy, go } = useAction();
  const s = listen.data!.suggestions;
  const allowed = new Map(ws.questions.filter((q) => q.status === "authorized").map((q) => [q.text.toLowerCase(), q]));
  const ask = (indexes: number[], ask_patient: boolean) => go(`${ask_patient}${indexes}`, () => w.act("/listening/ask", { body: { interaction_id: s!.id, indexes, ask_patient } }));
  if (!s) return <div className="pencil-box" role="status">{listen.mic === "on" ? "Nothing to suggest yet. Suggestions appear as you talk." : "No suggestions were made."}</div>;
  const open = s.questions.map((q, i) => ({ ...q, i })).filter((q) => !allowed.has(q.text.toLowerCase()));
  return <div className="pencil-box stack" aria-live="polite">
    <div className="row between"><Suggested>{s.provider === "builtin" ? "Demonstration rules, not AI" : "Suggested by AI"}</Suggested><span className="muted small">Updated {time(s.at)}</span></div>
    {s.warning_signs.length > 0 && <div className="alert important stack tight"><h3>Warning signs mentioned</h3><ul className="dots">{s.warning_signs.map((p, i) => <li key={i}><strong>{p.text}</strong><br /><span className="small">{p.reason}</span></li>)}</ul></div>}
    {s.questions.length > 0 && <section className="stack tight"><div className="row between"><h3>Questions to ask</h3>
      {!locked && open.length > 1 && <Button small icon={<Volume2 size={16} aria-hidden />} busy={busy === `true${open.map((q) => q.i)}`} onClick={() => ask(open.map((q) => q.i), true)}>Let the AI ask all {open.length}</Button>}</div>
      <ul className="lines">{s.questions.map((q, i) => { const done = allowed.get(q.text.toLowerCase()); return <li key={i} className="stack tight"><p><strong>{q.text}</strong></p>{q.reason && <p className="small">{q.reason}</p>}
        {done ? <div><Confirmed>{done.answer_status === "unanswered" ? "You allowed this" : "Answered, see History"}</Confirmed></div> : !locked && <div className="row"><Button small icon={<Volume2 size={16} aria-hidden />} busy={busy === `true${i}`} onClick={() => ask([i], true)}>Let the AI ask</Button><Button small kind="quiet" busy={busy === `false${i}`} onClick={() => ask([i], false)}>I will ask this</Button></div>}</li>; })}</ul></section>}
    {s.considerations.length > 0 && <section><h3>Worth thinking about</h3><ul className="dots">{s.considerations.map((p, i) => <li key={i}>{p.text}<br /><span className="small">{p.reason}</span></li>)}</ul></section>}
    {!s.questions.length && !s.considerations.length && !s.warning_signs.length && <p>Nothing to add to what has been said so far.</p>}
    <p className="small">Suggestions come from what the microphone heard and can be wrong. You decide what to use.</p>
  </div>;
}

function Audio({ rec }: { rec: Recording }) {
  const { busy, go } = useAction();
  const [url, setUrl] = useState("");
  useEffect(() => () => { if (url) URL.revokeObjectURL(url); }, [url]);
  if (url) return <audio controls autoPlay src={url} aria-label="Recording" />;
  return <Button small icon={<Ear size={16} aria-hidden />} busy={!!busy} onClick={() => go("a", async () => {
    const r = await serverFetch(`/api/recordings/${rec.id}/audio`);
    if (!r.ok) throw new Error((await r.json().catch(() => null))?.detail ?? "The recording could not be opened.");
    setUrl(URL.createObjectURL(await r.blob()));
  })}>Listen to the recording</Button>;
}

function RecordingItem({ rec, listen, locked, live }: { rec: Recording; listen: ListeningApi; locked: boolean; live: boolean }) {
  const { busy, go } = useAction();
  const [line, setLine] = useState("");
  const [deleting, setDeleting] = useState(false);
  const [reason, setReason] = useState("");
  if (rec.status === "deleted") return <li className="muted small">Recording from {dateTime(rec.created_at)} was deleted. Reason: {rec.deleted_reason}</li>;
  const left = rec.parts.filter((p) => p.status === "waiting" || p.status === "failed");
  const { creditOut } = useMe();
  // The notice at the top of the page already says why, so this only says what to do.
  const problem = creditOut === "all" || creditOut === "speech" ? "Choose Turn it into text after AI credit is added." : left.find((p) => p.status === "failed")?.error;
  return <li className="stack">
    <div className="row between"><strong>{dateTime(rec.created_at)}, length {clock(rec.seconds)}</strong>{!live && <div className="row">{rec.has_audio && <Audio rec={rec} />}<Button small kind="quiet" icon={<Trash2 size={15} aria-hidden />} onClick={() => setDeleting(true)}>Delete</Button></div>}</div>
    {!live && rec.status === "recording" && <Notice tone="amber"><p>This recording was not stopped properly, or another window is still recording. Everything up to then is saved.</p><Button small busy={busy === "stop"} onClick={() => go("stop", () => listen.call(`/recordings/${rec.id}/stop`, { method: "POST" }))}>Close this recording</Button></Notice>}
    {left.length > 0 && !live && !locked && !listen.data!.speech_off && <Notice tone="amber"><p>{left.length === 1 ? "One part has" : `${left.length} parts have`} not been turned into text. {problem}</p><Button small busy={busy === "text"} onClick={() => go("text", () => listen.transcribe(rec.id), "The recording is now text.")}>Turn it into text</Button></Notice>}
    {rec.parts.some((p) => p.text || p.command) ? <div className="transcript" tabIndex={0} role="region" aria-label="What was said">{rec.parts.filter((p) => p.text || p.command).map((p) => <p key={p.id}><span className="muted small num">{time(p.at)}</span> {p.text}{p.typed && <span className="muted small"> (typed)</span>}{p.command && <span className="muted small"> [To Drishti: {p.command}]</span>}</p>)}</div>
      : <p className="empty">{live ? "Words appear here a few seconds after they are spoken." : "No text for this recording."}</p>}
    {!locked && <form className="row" onSubmit={(e) => { e.preventDefault(); if (line.trim()) go("line", () => listen.call(`/recordings/${rec.id}/lines`, { body: { text: line } })).then((ok) => { if (ok) setLine(""); }); }}>
      <input className="input grow" style={{ minWidth: 200 }} aria-label="Type something the microphone missed" placeholder="Type something the microphone missed" maxLength={2000} value={line} onChange={(e) => setLine(e.target.value)} /><Button type="submit" busy={busy === "line"} icon={<Plus size={16} aria-hidden />}>Add</Button></form>}
    {deleting && <Dialog title="Delete this recording" onClose={() => setDeleting(false)}><form className="stack" onSubmit={(e) => { e.preventDefault(); go("del", () => listen.call(`/recordings/${rec.id}/delete`, { body: { reason } }), "Recording deleted.").then((ok) => { if (ok) setDeleting(false); }); }}>
      <p>The sound, its text, and the summary of this conversation are removed for good. Anything you wrote in the consultation yourself stays, and so do answers given by the patient.</p><TextField label="Reason" required minLength={3} maxLength={500} placeholder="For example: patient changed their mind" value={reason} onValue={setReason} /><Button type="submit" kind="danger" busy={busy === "del"}>Delete recording</Button></form></Dialog>}
  </li>;
}

const TITLES = [["summary", "What was discussed"], ["symptoms", "Symptoms reported"], ["denied", "Symptoms denied"], ["background", "Background"], ["advice", "Advice and plan stated"], ["unclear", "Unclear, please check"]] as const;

function Summary({ s, listen, w, ws, locked }: Props & { s: ConversationSummary }) {
  const { busy, go } = useAction();
  const toast = useToast();
  const [text, setText] = useState(s.content);
  const [editing, setEditing] = useState(false);
  const save = (approve: boolean) => go(approve ? "ok" : "save", async () => {
    await listen.call(`/encounters/${ws.encounter.id}/listening/summary`, { method: "PUT", body: { content: text, approve } });
    setEditing(false);
    // The approved discussion is now part of the record, so bring the summary of the whole history up to date as well.
    if (approve) api(`/patients/${ws.patient.id}/summary`, { body: {} }).catch(() => {});
  }, approve ? "Summary approved and saved in the record." : "Saved.");
  const addToHistory = () => {
    const found = [text.summary, text.symptoms && `Reported:\n${text.symptoms}`, text.denied && `Denied:\n${text.denied}`, text.background && `Background:\n${text.background}`].filter(Boolean).join("\n");
    const before = w.values!.history.trim();
    w.setField("history", before ? `${before}\n\n${found}` : found);
    toast("Added to the history.");
  };
  return <section className="stack"><div className="row between"><h3>Summary of the conversation</h3><div className="row">{s.status === "approved" ? <Confirmed>Approved by {s.reviewed_by_name}</Confirmed> : <Unverified>{s.provider === "builtin" ? "Demonstration draft, not approved" : "Written by AI, not approved"}</Unverified>}</div></div>
    {s.outdated && !locked && <Notice tone="amber"><p>More was said after this summary was written.</p><Button small busy={listen.summarising} onClick={() => go("again", listen.summarise)}>Write it again</Button></Notice>}
    {editing ? <div className="stack">{TITLES.map(([k, t]) => <TextArea key={k} label={t} maxLength={20000} value={text[k] ?? ""} onValue={(v) => setText({ ...text, [k]: v })} />)}</div>
      : <dl className={s.status === "approved" ? "stack" : "pencil-box stack"}>{TITLES.map(([k, t]) => s.content[k] && <div key={k}><dt className="label">{t}</dt><dd className="pre">{s.content[k]}</dd></div>)}</dl>}
    {!locked && <div className="row">
      {(editing || s.status !== "approved") && <Button kind="primary" icon={<Check size={17} aria-hidden />} busy={busy === "ok"} onClick={() => save(true)}>Approve summary</Button>}
      {editing ? <><Button busy={busy === "save"} onClick={() => save(false)}>Save as draft</Button><Button kind="quiet" onClick={() => { setText(s.content); setEditing(false); }}>Cancel</Button></>
        : <><Button icon={<Pencil size={16} aria-hidden />} onClick={() => setEditing(true)}>Edit</Button><Button icon={<Plus size={16} aria-hidden />} onClick={addToHistory}>Add to the history</Button></>}
    </div>}
  </section>;
}

export function ListeningPanel(props: Props) {
  const { listen, locked } = props;
  const { data, mic } = listen;
  const { creditOut } = useMe();
  const { busy, go } = useAction();
  const [asking, setAsking] = useState(false);
  const [show, setShow] = useState(false);
  const ready = !!data && !locked, { me } = useMe();
  useEffect(() => onAsk((what) => { if (what === "show-suggestions") setShow(true); if (what === "hide-suggestions") setShow(false); if (what === "microphone") setAsking(true); }), []);
  useEffect(() => {
    if (!ready || sessionStorage.getItem("gpai:begin") !== props.ws.encounter.id) return;
    sessionStorage.removeItem("gpai:begin");
    if (me.features.drishti && !me.speech_off) setAsking(true); // Start consultation was just chosen
  }, [ready, me, props.ws.encounter.id]);
  if (!data) return listen.error ? <Notice tone="amber">{listen.error}</Notice> : null;
  const kept = data.recordings.filter((r) => r.status !== "deleted");
  if (locked && !data.recordings.length) return null;
  const s = data.suggestions;
  const count = s ? s.questions.length + s.considerations.length + s.warning_signs.length : 0;
  const words = kept.some((r) => r.parts.some((p) => p.text));
  const live = mic === "on" || mic === "saving";
  return <section className="sheet stack listening" aria-label="Conversation">
    <div className="row between">
      <div><h2>{mic === "on" ? "Listening to the conversation" : "Conversation"}</h2>
        <p className="muted small" role="status">{mic === "on" ? (listen.thinking ? "Thinking about what was said" : data.speech_off || creditOut === "all" || creditOut === "speech" ? "Recording and saving, without turning speech into text" : "Recording, saving and turning speech into text")
          : mic === "starting" ? "Opening the microphone" : mic === "saving" ? "Saving the last part of the recording" : kept.length ? `The recording is saved with this visit.${!locked && !data.speech_off && kept.some((r) => r.parts.some((p) => p.status === "waiting" || p.status === "failed")) ? " Some of it is not text yet. Open Recording and full text to change that." : ""}` : "Turn on the microphone and GP-AI listens, then suggests what to ask."}</p></div>
      <div className="row">
        {!show && !!s?.warning_signs.length && <Unverified>{s.warning_signs.length === 1 ? "1 warning sign" : `${s.warning_signs.length} warning signs`} mentioned</Unverified>}
        {(mic === "on" || s) && <Button icon={<Lightbulb size={17} aria-hidden />} aria-expanded={show} onClick={() => setShow(!show)}>{show ? "Hide suggestions" : `Show suggestions${count ? ` (${count})` : ""}`}</Button>}
        {!locked && mic === "on" && <AskUntilComplete w={props.w} ws={props.ws} />}
        {mic === "on" ? <Button kind="primary" icon={<Square size={15} aria-hidden />} onClick={listen.stop}><Meter level={listen.level} />Stop recording, {clock(listen.seconds)}</Button>
          : !locked && <Button kind={kept.length ? undefined : "primary"} busy={mic !== "off"} icon={<Mic size={17} aria-hidden />} onClick={() => setAsking(true)}>{kept.length ? "Record more" : "Turn on the microphone"}</Button>}
      </div>
    </div>
    {listen.error && <Notice tone="amber" role="alert">{listen.error}{listen.unsent > 0 && ` Trying again. ${listen.unsent} ${listen.unsent === 1 ? "part is" : "parts are"} kept in this window until then, so do not close it.`}</Notice>}
    {data.speech_off && live && <Notice>{data.speech_off} You can still type what was said, below.</Notice>}
    {show && <>{listen.suggestError && <Notice tone="amber" role="status">New suggestions could not be made. {listen.suggestError}</Notice>}<Suggestions {...props} />
      {!locked && words && <div><Button small kind="quiet" icon={<RefreshCw size={15} aria-hidden />} busy={listen.thinking} onClick={listen.suggest}>Suggest again now</Button></div>}</>}
    {listen.summarising && <p role="status" className="row muted"><Spinner /> Writing a summary of the conversation. This can take up to a minute.</p>}
    {data.summary && !live && !listen.summarising && <Summary key={data.summary.id + data.summary.status} s={data.summary} {...props} />}
    {!data.summary && !live && !listen.summarising && !locked && words && <div><Button icon={<MessageCircleQuestion size={17} aria-hidden />} busy={!!busy} onClick={() => go("sum", listen.summarise)}>Summarise the conversation</Button></div>}
    {data.recordings.length > 0 && <details><summary>{live ? "What was said so far" : "Recording and full text"}</summary><ul className="lines" style={{ marginTop: 12 }}>{data.recordings.map((r, i) => <RecordingItem key={r.id} rec={r} listen={listen} locked={locked} live={live && i === data.recordings.length - 1} />)}</ul></details>}
    {asking && <StartDialog listen={listen} onClose={() => setAsking(false)} />}
  </section>;
}
