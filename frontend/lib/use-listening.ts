"use client";
import { useCallback, useEffect, useRef, useState } from "react";
import { api, ApiError, credit, errorText } from "./api";
import { Recorder } from "./recorder";
import type { Listening } from "./types";
import type { WorkspaceApi } from "./use-workspace";

/** Sent while someone is speaking, so that the screen does not lock in the middle of a consultation. */
export const STILL_HERE = "gpai:still-here";
const MEDICINES_EVERY = 12_000, SUGGEST_EVERY = 20_000, AFTER_FAILURE = 60_000;
type Piece = { rid: string; seq: number; file: File; voice: boolean; at: number };
export interface Command { name: string; arg: string; text: string; said: string }
const TOO_LATE = 30_000; // a command that arrives later than this is not carried out
type Mic = "off" | "starting" | "on" | "saving";
const ENDED = 20, WORD = 3; // tenths of a second: this much silence ends a reply, and this much voice is more than a click or a cough
const LONGEST = 90_000;
const wait = (ms: number) => new Promise((r) => setTimeout(r, ms));

const heardCount = (l: Listening | null) => l?.recordings.reduce((n, r) => n + r.parts.filter((p) => p.status === "done").length, 0) ?? 0;

/**
 * The microphone and everything drawn from it, for one consultation. It lives on the consultation page, so changing step does not interrupt it.
 * Pieces are sent one at a time and kept until the server has them.
 */
export function useListening(id: string, w: WorkspaceApi) {
  const [data, setData] = useState<Listening | null>(null);
  const [mic, setMic] = useState<Mic>("off");
  const [level, setLevel] = useState(0);
  const [seconds, setSeconds] = useState(0);
  const [unsent, setUnsent] = useState(0);
  const [error, setError] = useState("");
  const [thinking, setThinking] = useState(false);
  const [suggestError, setSuggestError] = useState("");
  const [summarising, setSummarising] = useState(false);
  const [looking, setLooking] = useState(false);
  const [medicineError, setMedicineError] = useState("");
  const medicines = useRef({ at: 0, heard: -1, busy: false });
  const latest = useRef<Listening | null>(null);
  const recorder = useRef<Recorder | null>(null);
  // Drishti. `heed` is set by the part of the page that carries out commands.
  const [awake, setAwake] = useState(false);
  const [lost, setLost] = useState("");
  const [hearError, setHearError] = useState("");
  const awakeRef = useRef(false), called = useRef(0), obeyed = useRef(0);
  const heed = useRef<(c: Command, late: boolean) => void>(() => {});
  const wake = useCallback((on: boolean) => { awakeRef.current = on; setAwake(on); setHearError(""); if (recorder.current) recorder.current.brisk = on; }, []);
  const deliver = useCallback((commands: Command[] | undefined, at: number) => {
    if (!awakeRef.current) return;
    for (const c of commands ?? []) {
      obeyed.current++;
      if (c.name === "wake") called.current = Date.now() + 12_000; else called.current = 0;
      heed.current(c, Date.now() - at > TOO_LATE);
    }
  }, []);
  /** After a question from Drishti, the answer does not need the name. */
  const attend = useCallback(() => { called.current = Date.now() + 15_000; }, []);
  const flags = (at: number) => (awakeRef.current ? `&drishti=1${at < called.current ? "&awake=1" : ""}` : "");
  const session = useRef<{ rid: string; seq: number }>({ rid: "", seq: 0 });
  const queue = useRef<Piece[]>([]);
  const sending = useRef<Promise<void> | null>(null);
  const suggested = useRef({ at: 0, heard: 0, busy: false });
  const gone = useRef(false);
  const { refresh, outdated } = w;

  const accept = useCallback((l: Listening) => {
    latest.current = l; setData(l);
    if (outdated(l)) refresh().catch(() => {}); // a value was heard
    return l;
  }, [refresh, outdated]);
  const call = useCallback(async (path: string, options?: Parameters<typeof api>[1]) => accept(await api<Listening>(path, options)), [accept]);

  const send = useCallback(() => {
    sending.current ??= (async () => {
      while (queue.current.length) {
        const { rid, seq, file, voice, at } = queue.current[0];
        try {
          const got = await call(`/recordings/${rid}/parts?seq=${seq}${flags(at)}`, { file }) as Listening & { drishti?: Command[] };
          setError("");
          if (voice) deliver(got.drishti, at); // the service can take room noise for the name
        } catch (e) {
          setError(`Part of the recording is not saved yet. ${errorText(e)}`);
          const again = !(e instanceof ApiError) || e.status === 0 || e.status === 401 || e.status >= 500;
          if (again) { await wait(4000); continue; }
        }
        queue.current.shift();
        setUnsent(queue.current.length);
      }
      sending.current = null;
    })();
    return sending.current;
  }, [call, deliver]);

  /** While nothing is recorded, speech is only searched for commands and then thrown away. */
  const heard = useRef<Promise<void>>(Promise.resolve());
  const hear = useCallback((file: File) => {
    const at = Date.now();
    // One after another, so that a command said just after the name finds that the name was heard.
    heard.current = heard.current.then(async () => {
    try {
      deliver((await api<{ drishti: Command[] }>(`/encounters/${id}/drishti/hear?${flags(at).slice(1)}`, { file })).drishti, at);
      setHearError("");
    } catch (e) { setHearError(errorText(e)); }
    });
  }, [deliver, id]);

  const summarise = useCallback(async () => {
    setSummarising(true);
    try { await call(`/encounters/${id}/listening/summary`, { method: "POST" }); } finally { setSummarising(false); }
  }, [call, id]);

  const stop = useCallback(async () => {
    const { rid } = session.current;
    if (!recorder.current || !rid) return;
    if (awakeRef.current) { recorder.current.cut(); session.current = { rid: "", seq: 0 }; } // Drishti goes on listening for commands
    else { recorder.current.stop(); recorder.current = null; session.current = { rid: "", seq: 0 }; }
    setMic("saving"); setLevel(0);
    await send();
    for (;;) {
      try { await call(`/recordings/${rid}/stop`, { method: "POST" }); break; } catch (e) {
        setError(`The recording is saved but not closed yet. ${errorText(e)}`);
        if (e instanceof ApiError && e.status >= 400 && e.status < 500 && e.status !== 401) break;
        await wait(4000);
      }
    }
    setMic("off"); setError("");
    refresh().catch(() => {});
    // A summary the doctor has edited or approved is never replaced unasked. The panel offers to write a new one instead.
    const old = latest.current?.summary;
    if (heardCount(latest.current) && old?.status !== "approved" && !old?.edited) await summarise().catch((e) => setError(`The recording is saved, but it could not be summarised. ${errorText(e)}`));
  }, [call, refresh, send, summarise]);

  const open = useCallback(() => Recorder.open({
    piece: (file, loud, voice) => {
      if (loud) window.dispatchEvent(new Event(STILL_HERE));
      if (session.current.rid) {
        queue.current.push({ rid: session.current.rid, seq: ++session.current.seq, file, voice, at: Date.now() });
        setUnsent(queue.current.length);
        send();
      } else if (voice && awakeRef.current) hear(file); // room noise is not sent
    },
    level: (l, s) => { if (session.current.rid) { setLevel(l); setSeconds((t) => t + s); } },
    lost: (why) => {
      wake(false); setLost(why);
      if (session.current.rid) stop().then(() => setError(`${why} The recording up to then is saved.`)); else { recorder.current?.stop(); recorder.current = null; }
    },
  }), [hear, send, stop, wake]);

  /** Turns on voice commands without recording. */
  const startDrishti = useCallback(async () => {
    setError(""); setLost("");
    try {
      const r = await open();
      try { await api(`/encounters/${id}/drishti/start`, { body: { consent: true } }); } catch (e) { r.stop(); throw e; }
      recorder.current = r;
      wake(true);
      r.begin();
      if (gone.current) { wake(false); r.stop(); recorder.current = null; }
    } catch (e) { setError(errorText(e)); }
  }, [id, open, wake]);
  const sleep = useCallback(() => {
    wake(false);
    if (!session.current.rid) { recorder.current?.stop(); recorder.current = null; }
  }, [wake]);
  /** Keeps this device's own voice out of the recording. The end is a little later, because a room echoes. */
  const loudAgain = useRef<ReturnType<typeof setTimeout>>(undefined);
  const hush = useCallback((on: boolean) => {
    const r = recorder.current;
    if (!r) return;
    clearTimeout(loudAgain.current);
    if (on) r.muted = true;
    loudAgain.current = setTimeout(() => { r.muted = false; }, on ? 30_000 : 500); // never silent for longer, even if the end is missed
  }, []);

  const start = useCallback(async (language: string, withDrishti = false) => {
    setMic("starting"); setError(""); setLost("");
    const had = recorder.current;
    let r = had;
    try {
      r ??= await open();
      had?.cut(); // what was said before is not part of the recording
      const made = await call(`/encounters/${id}/recordings`, { body: { consent: true, language } }) as Listening & { recording_id: string };
      session.current = { rid: made.recording_id, seq: 0 };
      suggested.current = { at: Date.now() - SUGGEST_EVERY / 2, heard: heardCount(made), busy: false };
      recorder.current = r;
      setSeconds(0); setSuggestError("");
      if (!had) r.begin();
      if (withDrishti) wake(true);
      setMic("on");
      if (gone.current) return stop(); // the page was left while the microphone was starting
      refresh().catch(() => {});
    } catch (e) {
      if (!had) r?.stop();
      setMic("off"); setError(errorText(e));
    }
  }, [call, id, open, refresh, stop, wake]);

  const suggest = useCallback(async () => {
    const s = suggested.current;
    if (s.busy) return;
    s.busy = true; s.heard = heardCount(latest.current);
    setThinking(true);
    try { await call(`/encounters/${id}/listening/suggest`, { method: "POST" }); setSuggestError(""); s.at = Date.now(); } catch (e) {
      setSuggestError(errorText(e)); s.at = Date.now() + AFTER_FAILURE - SUGGEST_EVERY;
    }
    s.busy = false; setThinking(false);
  }, [call, id]);

  /** Fills in medicines the doctor said. The server uses the AI only when medicines were mentioned. */
  const findMedicines = useCallback(async (again = false) => {
    const m = medicines.current;
    if (m.busy) return;
    m.busy = true; m.at = Date.now(); m.heard = heardCount(latest.current);
    setLooking(true);
    try { await call(`/encounters/${id}/listening/medicines${again ? "?again=true" : ""}`, { method: "POST" }); setMedicineError(""); } catch (e) { setMedicineError(errorText(e)); }
    m.busy = false; setLooking(false);
  }, [call, id]);
  useEffect(() => {
    const m = medicines.current;
    if (!data || looking) return;
    const n = heardCount(data);
    if (m.heard < 0 || n <= m.heard) { m.heard = n; return; } // what was there when the page opened has been looked at before
    const t = setTimeout(() => findMedicines(), Math.max(0, m.at + MEDICINES_EVERY - Date.now()));
    return () => clearTimeout(t);
  }, [data, findMedicines, looking]);

  useEffect(() => {
    if (mic !== "on") return;
    const timer = setInterval(() => {
      const s = suggested.current;
      if (!s.busy && heardCount(latest.current) > s.heard && Date.now() - s.at >= SUGGEST_EVERY) suggest();
    }, 2000);
    return () => clearInterval(timer);
  }, [mic, suggest]);

  // A phone or tablet whose screen locks also stops the microphone. The browser ends the request when the page is hidden, so it is made again.
  const listening = mic === "on" || awake;
  useEffect(() => {
    if (!listening) return;
    let lock: Promise<WakeLockSentinel | null> | undefined;
    const keep = () => { if (document.visibilityState === "visible") lock = navigator.wakeLock?.request("screen").catch(() => null); };
    keep();
    document.addEventListener("visibilitychange", keep);
    return () => { document.removeEventListener("visibilitychange", keep); lock?.then((l) => l?.release()).catch(() => {}); };
  }, [listening]);

  useEffect(() => {
    if (mic === "off" && !unsent) return;
    const warn = (e: BeforeUnloadEvent) => e.preventDefault();
    window.addEventListener("beforeunload", warn);
    return () => window.removeEventListener("beforeunload", warn);
  }, [mic, unsent]);

  useEffect(() => { call(`/encounters/${id}/listening`).catch((e) => setError(errorText(e))); }, [call, id]);
  const stopRef = useRef(stop);
  useEffect(() => { stopRef.current = stop; }, [stop]);
  useEffect(() => { gone.current = false; return () => { gone.current = true; awakeRef.current = false; if (session.current.rid) stopRef.current(); else recorder.current?.stop(); }; }, []); // leaving the page stops the microphone and saves what was said

  /** Turns saved audio that has no text yet into text, a few pieces at a time. */
  const transcribe = useCallback(async (rid: string) => {
    const left = (l: Listening | null) => l?.recordings.find((r) => r.id === rid)?.parts.filter((p) => p.status === "waiting" || p.status === "failed").length ?? 0;
    for (let before = left(latest.current); before > 0;) {
      const now = left(await call(`/recordings/${rid}/transcribe`, { method: "POST" }));
      if (now >= before) throw new Error(latest.current?.recordings.find((r) => r.id === rid)?.parts.find((p) => p.status === "failed")?.error || "The audio could not be turned into text.");
      before = now;
    }
  }, [call]);

  // Speech that could not be turned into text is tried again by itself while the consultation goes on.
  const stuck = mic === "on" && !!data?.recordings.at(-1)?.parts.some((p) => p.status === "failed");
  useEffect(() => {
    if (!stuck) return;
    const timer = setInterval(() => { const { rid } = session.current; if (rid && !credit.now()) call(`/recordings/${rid}/transcribe`, { method: "POST" }).catch(() => {}); }, 30_000);
    return () => clearInterval(timer);
  }, [call, stuck]);

  /** For an answer spoken by the patient: everything said between the two calls, as text. */
  const beginAnswer = useCallback(() => { recorder.current?.cut(); return session.current.seq + 1; }, []);
  const endAnswer = useCallback(async (from: number) => {
    recorder.current?.cut();
    const { rid, seq: to } = session.current;
    while (queue.current.some((p) => p.rid === rid && p.seq <= to)) await wait(150);
    const parts = latest.current?.recordings.find((r) => r.id === rid)?.parts.filter((p) => !p.typed && p.seq >= from && p.seq <= to) ?? [];
    const failed = parts.find((p) => p.status === "failed");
    if (failed) throw new Error(failed.error);
    // A word or two is too little to tell a language by.
    const language = parts.findLast((p) => p.text && p.text.split(/\s+/).length > 2)?.language ?? "";
    return { text: parts.map((p) => p.text).filter(Boolean).join(" "), language };
  }, []);

  /**
   * Waits until the patient has spoken and has then stopped. Someone who only paused and goes on is not cut off: their words are added.
   * Gives null when the caller no longer needs it, and `why` when there was nothing that could be registered.
   */
  const awaitReply = useCallback(async (from: number, o: { silence: number; still: () => boolean; enough: { current: boolean }; onPhase: (p: "listening" | "writing" | "heard", text: string) => void }) => {
    const r = recorder.current;
    let begun = Date.now(), orders = obeyed.current;
    if (!r) return null;
    r.voiced = 0; r.silent = 0;
    for (let start = 0; ;) {
      while (!(r.voiced >= WORD && r.silent >= ENDED) && !o.enough.current && !(start && Date.now() - start > LONGEST)) {
        if (!o.still()) return null;
        if (r.voiced >= WORD) start ||= Date.now(); else if (Date.now() - begun > o.silence) return { text: "", language: "", why: "silent" };
        await wait(100);
      }
      if (!o.still()) return null;
      r.voiced = 0;
      o.onPhase("writing", "");
      const heard = await endAnswer(from), { text } = heard;
      if (!o.still()) return null;
      const late = o.enough.current || Date.now() - start > LONGEST;
      if (r.voiced >= WORD && !late) { o.onPhase("listening", text); continue; } // went on talking meanwhile
      if (!text && obeyed.current > orders) { orders = obeyed.current; begun = Date.now(); start = 0; o.onPhase("listening", ""); continue; } // the doctor spoke to Drishti
      if (!text) return { ...heard, why: "unclear" };
      o.onPhase("heard", text);
      for (let i = 0; i < 12 && r.voiced < WORD; i++) { await wait(100); if (!o.still()) return null; }
      if (r.voiced < WORD || late) return { ...heard, why: "" };
      o.onPhase("listening", text);
    }
  }, [endAnswer]);

  return { awaitReply, data, mic, level, seconds, unsent, error, thinking, suggestError, summarising, start, stop, suggest, summarise, transcribe, call, beginAnswer, endAnswer, findMedicines, looking, medicineError, awake, wake, attend, startDrishti, sleep, hush, heed, lost, hearError, stuck };
}
export type ListeningApi = ReturnType<typeof useListening>;
