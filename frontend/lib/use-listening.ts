"use client";
import { useCallback, useEffect, useRef, useState } from "react";
import { api, ApiError, errorText } from "./api";
import { Recorder } from "./recorder";
import type { Listening } from "./types";
import type { WorkspaceApi } from "./use-workspace";

/** Sent while someone is speaking, so that the screen does not lock in the middle of a consultation. */
export const STILL_HERE = "gpai:still-here";
const MEDICINES_EVERY = 12_000, SUGGEST_EVERY = 20_000, AFTER_FAILURE = 60_000;
type Piece = { rid: string; seq: number; file: File };
type Mic = "off" | "starting" | "on" | "saving";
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
        const { rid, seq, file } = queue.current[0];
        try {
          await call(`/recordings/${rid}/parts?seq=${seq}`, { file });
          setError("");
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
  }, [call]);

  const summarise = useCallback(async () => {
    setSummarising(true);
    try { await call(`/encounters/${id}/listening/summary`, { method: "POST" }); } finally { setSummarising(false); }
  }, [call, id]);

  const stop = useCallback(async () => {
    const { rid } = session.current;
    if (!recorder.current) return;
    recorder.current.stop();
    recorder.current = null;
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

  const start = useCallback(async (language: string) => {
    setMic("starting"); setError("");
    let r: Recorder | null = null;
    try {
      r = await Recorder.open({
        piece: (file, loud) => {
          queue.current.push({ rid: session.current.rid, seq: ++session.current.seq, file });
          setUnsent(queue.current.length);
          if (loud) window.dispatchEvent(new Event(STILL_HERE));
          send();
        },
        level: (l, s) => { setLevel(l); setSeconds((t) => t + s); },
        lost: (why) => { stop().then(() => setError(`${why} The recording up to then is saved.`)); },
      });
      const made = await call(`/encounters/${id}/recordings`, { body: { consent: true, language } }) as Listening & { recording_id: string };
      session.current = { rid: made.recording_id, seq: 0 };
      suggested.current = { at: Date.now() - SUGGEST_EVERY / 2, heard: heardCount(made), busy: false };
      recorder.current = r;
      setSeconds(0); setSuggestError("");
      r.begin();
      setMic("on");
      if (gone.current) return stop(); // the page was left while the microphone was starting
      refresh().catch(() => {});
    } catch (e) {
      r?.stop();
      setMic("off"); setError(errorText(e));
    }
  }, [call, id, refresh, send, stop]);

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
    const lock = navigator.wakeLock?.request("screen").catch(() => null); // keeps a phone or tablet awake while listening
    return () => { clearInterval(timer); lock?.then((l) => l?.release()).catch(() => {}); };
  }, [mic, suggest]);

  useEffect(() => {
    if (mic === "off" && !unsent) return;
    const warn = (e: BeforeUnloadEvent) => e.preventDefault();
    window.addEventListener("beforeunload", warn);
    return () => window.removeEventListener("beforeunload", warn);
  }, [mic, unsent]);

  useEffect(() => { call(`/encounters/${id}/listening`).catch((e) => setError(errorText(e))); }, [call, id]);
  const stopRef = useRef(stop);
  useEffect(() => { stopRef.current = stop; }, [stop]);
  useEffect(() => { gone.current = false; return () => { gone.current = true; stopRef.current(); }; }, []); // leaving the page stops the microphone and saves what was said

  /** Turns saved audio that has no text yet into text, a few pieces at a time. */
  const transcribe = useCallback(async (rid: string) => {
    const left = (l: Listening | null) => l?.recordings.find((r) => r.id === rid)?.parts.filter((p) => p.status === "waiting" || p.status === "failed").length ?? 0;
    for (let before = left(latest.current); before > 0;) {
      const now = left(await call(`/recordings/${rid}/transcribe`, { method: "POST" }));
      if (now >= before) throw new Error(latest.current?.recordings.find((r) => r.id === rid)?.parts.find((p) => p.status === "failed")?.error || "The audio could not be turned into text.");
      before = now;
    }
  }, [call]);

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

  return { data, mic, level, seconds, unsent, error, thinking, suggestError, summarising, start, stop, suggest, summarise, transcribe, call, beginAnswer, endAnswer, findMedicines, looking, medicineError };
}
export type ListeningApi = ReturnType<typeof useListening>;
