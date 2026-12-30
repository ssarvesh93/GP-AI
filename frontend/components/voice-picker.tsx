"use client";
import { Check, Square, Volume2 } from "lucide-react";
import { useEffect, useRef, useState } from "react";
import { api, errorText } from "@/lib/api";
import { useMe } from "./session";
import { Button, Confirmed, Notice, SelectField, Spinner } from "./ui";
import { useAction } from "./workspace/shared";

interface Voice { id: string; name: string; kind: string; style: string; newer: boolean }
interface Voices { off: string; pace: number; languages: { code: string; name: string; chosen: string; voices: Voice[] }[] }

/** True when questions are spoken by this device instead of Sarvam. */
export function useDeviceVoice(): "" | "off" | "credit" {
  const { me, creditOut } = useMe();
  return me.speech_off ? "off" : creditOut === "all" || creditOut === "speech" ? "credit" : "";
}

export function DeviceVoiceNotice() {
  const why = useDeviceVoice();
  if (!why) return null;
  return <Notice tone="amber">Questions are spoken in English by this device’s own voice, which sounds robotic. {why === "off" ? "Natural voices need the Sarvam service, which is not switched on." : "Natural voices come back after Sarvam credit is added."}</Notice>;
}

export function VoicePicker() {
  const { busy, go } = useAction();
  const [data, setData] = useState<Voices | null>(null);
  const [error, setError] = useState("");
  const [language, setLanguage] = useState("hi-IN");
  const [pace, setPace] = useState("0.9");
  const [heard, setHeard] = useState({ id: "", text: "" });
  const [playing, setPlaying] = useState("");
  const player = useRef<HTMLAudioElement | null>(null);
  const device = useDeviceVoice();
  useEffect(() => {
    api<Voices>("/voices").then((d) => { setData(d); setPace(String(d.pace)); }).catch((e) => setError(errorText(e)));
    return () => player.current?.pause();
  }, []);
  const quiet = () => { player.current?.pause(); setPlaying(""); };
  if (error) return <Notice tone="amber">{error}</Notice>;
  if (!data) return <Spinner />;
  const now = data.languages.find((l) => l.code === language)!;
  const body = (voice: string, p = pace) => ({ language, voice, pace: Number(p) });
  const play = (v: Voice) => {
    quiet();
    player.current ??= new Audio(); // made during the tap, because phones allow sound only then
    const a = player.current;
    go(`play${v.id}`, async () => {
      const s = await api<{ text: string; audio: string }>("/voices/sample", { body: body(v.id) });
      a.src = `data:audio/wav;base64,${s.audio}`;
      a.onended = () => setPlaying("");
      setHeard({ id: v.id, text: s.text });
      await a.play();
      setPlaying(v.id);
    });
  };
  const save = (voice: string, p = pace) => go(`use${voice}`, async () => setData(await api<Voices>("/voices", { method: "PUT", body: body(voice, p) })), "Voice saved.");
  return <div className="stack">
    <DeviceVoiceNotice />
    <div className="grid2">
      <SelectField label="Language" value={language} onValue={(v) => { quiet(); setHeard({ id: "", text: "" }); setLanguage(v); }} options={data.languages.map((l) => [l.code, l.name] as const)} />
      <SelectField label="Speed" value={pace} onValue={(p) => { quiet(); setPace(p); save(now.chosen, p); }} options={[["0.8", "Slow"], ["0.9", "A little slow"], ["1", "Normal"], ["1.1", "A little fast"]]} />
    </div>
    <ul className="lines" aria-label={`Voices for ${now.name}`}>{now.voices.map((v) => <li key={v.id} className="stack tight">
      <div className="row between"><div><strong>{v.name}</strong> <span className="muted small">{[v.kind, v.style].filter(Boolean).join(", ")}{v.newer && ", newer voice"}</span></div>
        <div className="row">
          {playing === v.id ? <Button small icon={<Square size={14} aria-hidden />} onClick={quiet}>Stop</Button>
            : <Button small icon={<Volume2 size={16} aria-hidden />} busy={busy === `play${v.id}`} disabled={!!device || !!busy} aria-label={`Listen to ${v.name}, ${v.style}`} onClick={() => play(v)}>Listen</Button>}
          {now.chosen === v.id ? <Confirmed>In use</Confirmed> : <Button small icon={<Check size={16} aria-hidden />} busy={busy === `use${v.id}`} disabled={!!busy} aria-label={`Use ${v.name}, ${v.style}`} onClick={() => save(v.id)}>Use this voice</Button>}</div></div>
      {heard.id === v.id && <p className="small">{heard.text}</p>}</li>)}</ul>
    <p className="muted small">Listening to a new voice uses a very small amount of Sarvam credit. Hearing the same one again soon is free. The sentence is invented and holds no patient information. Your choice applies to you only.</p>
  </div>;
}
