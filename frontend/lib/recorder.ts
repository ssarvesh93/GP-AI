import { pitched } from "./pitch";

const RATE = 16000, BLOCK = 1600; // samples in a second, and in each tenth of a second that arrives
const SHORT = 6, LONG = 25; // seconds: a pause ends a piece after SHORT, and LONG ends it in any case
const VOICE = 2; // tenths of a second that sound like a voice: less is a fan, a click or rustling, and is never a command
const NAME = 12; // tenths of a second: so little speech may be only the name, so wait longer for the command that belongs to it

function wav(blocks: Int16Array<ArrayBuffer>[]): File {
  const bytes = blocks.reduce((n, b) => n + b.byteLength, 0);
  const head = new DataView(new ArrayBuffer(44));
  const text = (at: number, s: string) => [...s].forEach((c, i) => head.setUint8(at + i, c.charCodeAt(0)));
  text(0, "RIFF"); head.setUint32(4, 36 + bytes, true); text(8, "WAVEfmt "); head.setUint32(16, 16, true); head.setUint16(20, 1, true); head.setUint16(22, 1, true);
  head.setUint32(24, RATE, true); head.setUint32(28, RATE * 2, true); head.setUint16(32, 2, true); head.setUint16(34, 16, true); text(36, "data"); head.setUint32(40, bytes, true);
  return new File([head.buffer, ...blocks], "speech.wav", { type: "audio/wav" });
}

export const micProblem = (): string =>
  typeof navigator !== "undefined" && !navigator.mediaDevices?.getUserMedia
    ? "This browser allows the microphone only on this computer (localhost) or over a secure https address. Open GP-AI on the computer that runs it."
    : "";

/** Records the microphone as short WAV pieces, cut at pauses, so that nothing said is lost if the browser closes. */
export class Recorder {
  private blocks: Int16Array<ArrayBuffer>[] = [];
  private quiet = 0; private spoken = 0; private voice = 0; private floor = 0.02; private loud = false; private running = false;
  /** Ends a piece soon after someone stops speaking, so that a command is not kept waiting. */
  brisk = false;
  /** Tenths of a second with a voice, and without one since the last voice. For noticing when a reply has ended. */
  voiced = 0; silent = 0;
  /** Records silence, while this device itself is speaking. */
  muted = false;
  private constructor(private stream: MediaStream, private ctx: AudioContext, private on: { piece: (file: File, loud: boolean, voice: boolean) => void; level: (level: number, seconds: number) => void; lost: (why: string) => void }) {}

  static async open(on: Recorder["on"]): Promise<Recorder> {
    if (micProblem()) throw new Error(micProblem());
    let stream: MediaStream;
    try {
      stream = await navigator.mediaDevices.getUserMedia({ audio: { channelCount: 1, echoCancellation: true, noiseSuppression: true, autoGainControl: true } });
    } catch (e) {
      const name = (e as DOMException).name;
      throw new Error(name === "NotAllowedError" ? "The microphone is blocked. Allow it from the icon beside the web address, then try again."
        : name === "NotFoundError" ? "No microphone was found. Connect one and try again." : "The microphone could not be opened. Another program may be using it.");
    }
    const ctx = new AudioContext();
    try {
      await ctx.audioWorklet.addModule("/recorder.js");
      await ctx.resume();
    } catch { stream.getTracks().forEach((t) => t.stop()); ctx.close(); throw new Error("This browser cannot record. Use a current version of Chrome, Edge, Firefox or Safari."); }
    const r = new Recorder(stream, ctx, on);
    const node = new AudioWorkletNode(ctx, "recorder", { numberOfOutputs: 0, channelCount: 1, channelCountMode: "explicit" });
    node.port.onmessage = (e: MessageEvent<Int16Array<ArrayBuffer>>) => r.take(e.data);
    ctx.createMediaStreamSource(stream).connect(node);
    stream.getAudioTracks()[0].addEventListener("ended", () => { if (r.running) on.lost("The microphone was disconnected."); });
    // Phones and tablets silence the microphone when the screen locks, a call comes in or another app takes it.
    let silenced: ReturnType<typeof setTimeout> | undefined;
    stream.getAudioTracks()[0].addEventListener("mute", () => { silenced = setTimeout(() => { if (r.running) on.lost("This device stopped the microphone. The screen was locked, or a call or another app took it."); }, 4000); });
    stream.getAudioTracks()[0].addEventListener("unmute", () => clearTimeout(silenced));
    ctx.addEventListener("statechange", () => { if (r.running && ctx.state !== "running" && ctx.state !== "closed") ctx.resume().catch(() => {}); });
    return r;
  }

  begin() { this.running = true; }

  private take(block: Int16Array<ArrayBuffer>) {
    if (!this.running) return;
    if (this.muted) block = new Int16Array(block.length);
    let sum = 0;
    for (const s of block) sum += s * s;
    const level = Math.sqrt(sum / BLOCK) / 32768;
    // The room's own noise level: follows a quieter room at once, and a noisier one slowly.
    if (!this.muted) this.floor = Math.min(level, this.floor * 1.01 + 0.00001);
    const still = level < Math.max(0.008, this.floor * 2);
    this.quiet = still ? this.quiet + 1 : 0;
    this.loud ||= !still;
    if (!still) { this.spoken++; if (pitched(block)) this.voice++; }
    if (still) { if (++this.silent > 10 && this.voiced < 3) this.voiced = 0; } else { this.voiced++; this.silent = 0; }
    this.blocks.push(block);
    this.on.level(level, BLOCK / RATE);
    const seconds = (this.blocks.length * BLOCK) / RATE;
    if ((this.brisk && this.loud && seconds >= 1.5 && this.quiet >= (this.spoken <= NAME ? 16 : 8)) || (seconds >= SHORT && this.quiet >= 5) || seconds >= LONG) this.cut();
  }

  /** Ends the current piece now and hands it over. */
  cut() {
    if (this.blocks.length < 3) return;
    const [blocks, loud, voice] = [this.blocks, this.loud, this.voice >= VOICE];
    this.blocks = []; this.loud = false; this.quiet = 0; this.spoken = 0; this.voice = 0;
    this.on.piece(wav(blocks), loud, voice);
  }

  stop() {
    this.cut();
    this.running = false;
    this.stream.getTracks().forEach((t) => t.stop());
    this.ctx.close().catch(() => {});
  }
}
