"use client";
import { Square, Volume2 } from "lucide-react";
import { useEffect, useRef, useState } from "react";
import { api } from "@/lib/api";
import { useMe } from "./session";
import { Button, Notice, SelectField } from "./ui";
import { useAction } from "./workspace/shared";

const LANGUAGES = [["hi-IN", "Hindi"], ["en-IN", "English"], ["bn-IN", "Bengali"], ["gu-IN", "Gujarati"], ["kn-IN", "Kannada"], ["ml-IN", "Malayalam"],
  ["mr-IN", "Marathi"], ["od-IN", "Odia"], ["pa-IN", "Punjabi"], ["ta-IN", "Tamil"], ["te-IN", "Telugu"]] as const;

/** Set when questions are spoken by this device instead of Sarvam. */
export function useDeviceVoice(): "" | "off" | "credit" {
  const { me, creditOut } = useMe();
  return me.speech_off ? "off" : creditOut === "all" || creditOut === "speech" ? "credit" : "";
}

export function DeviceVoiceNotice() {
  const why = useDeviceVoice();
  if (!why) return null;
  return <Notice tone="amber">Questions are spoken in English by this device’s own voice, which sounds robotic. {why === "off" ? "Natural voices need the Sarvam service, which is not switched on." : "Natural voices come back after Sarvam credit is added."}</Notice>;
}

export function VoiceSamples() {
  const { busy, go } = useAction();
  const [language, setLanguage] = useState<string>("hi-IN");
  const [text, setText] = useState("");
  const [playing, setPlaying] = useState(false);
  const player = useRef<HTMLAudioElement | null>(null);
  const device = useDeviceVoice();
  const quiet = () => { player.current?.pause(); setPlaying(false); };
  useEffect(() => () => player.current?.pause(), []);
  const play = () => {
    player.current ??= new Audio(); // made during the tap, because phones allow sound only then
    const a = player.current;
    go("play", async () => {
      const s = await api<{ text: string; audio: string }>("/voices/sample", { body: { language } });
      a.src = `data:audio/wav;base64,${s.audio}`;
      a.onended = () => setPlaying(false);
      setText(s.text);
      await a.play();
      setPlaying(true);
    });
  };
  return <div className="stack">
    <DeviceVoiceNotice />
    <div className="grid2"><SelectField label="Language" value={language} onValue={(v) => { quiet(); setText(""); setLanguage(v); }} options={[...LANGUAGES]} /></div>
    <div>{playing ? <Button icon={<Square size={15} aria-hidden />} onClick={quiet}>Stop</Button> : <Button icon={<Volume2 size={18} aria-hidden />} busy={!!busy} disabled={!!device} onClick={play}>Listen</Button>}</div>
    {text && <p>{text}</p>}
    <p className="muted small">The first time, a sample uses a very small amount of Sarvam credit. The sentence is invented and holds no patient information.</p>
  </div>;
}
