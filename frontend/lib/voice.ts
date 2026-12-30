import { api } from "./api";

/** An English voice installed on this device. It works without internet. Voices that need the internet are left out, so nothing is sent. */
export function deviceVoice(text: string, done?: () => void): boolean {
  const english = window.speechSynthesis?.getVoices().filter((v) => v.localService && v.lang.startsWith("en")) ?? [];
  const voice = english.find((v) => v.lang.replace("_", "-") === "en-IN") ?? english[0];
  if (!voice) return false;
  const u = new SpeechSynthesisUtterance(text);
  u.voice = voice; u.rate = 0.9;
  if (done) { u.onend = done; u.onerror = done; }
  window.speechSynthesis.cancel();
  window.speechSynthesis.speak(u);
  return true;
}

const sounds = new Map<string, string>();
let player: HTMLAudioElement | null = null;
let turn = 0, release = () => {};
/** Stops speaking. */
export const quiet = () => { turn++; player?.pause(); window.speechSynthesis?.cancel(); release(); };

/** Fetches the sound of a sentence that must also be spoken when the internet is gone. */
export async function prepare(text: string) {
  if (!sounds.has(text)) sounds.set(text, (await api<{ audio: string }>("/drishti/say", { body: { text } })).audio);
}

/** Speaks one of Drishti's short replies. `device`: do not ask the server, because the internet or Sarvam does not work. */
export async function speak(text: string, device: boolean, hush: (on: boolean) => void) {
  quiet();
  const mine = turn;
  release = () => hush(false);
  const end = () => { if (mine === turn) hush(false); };
  const own = () => { if (mine !== turn) return; hush(true); if (!deviceVoice(text, end)) end(); };
  if (device && !sounds.has(text)) return own();
  try {
    await prepare(text);
    if (mine !== turn) return; // something newer is being said
    player ??= new Audio();
    player.src = `data:audio/wav;base64,${sounds.get(text)}`;
    player.onended = end; player.onerror = end;
    hush(true);
    await player.play();
  } catch { own(); }
}
