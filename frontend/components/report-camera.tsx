"use client";
import { Camera, Check, Lightbulb, RefreshCw, Smartphone, Trash2, ZoomIn } from "lucide-react";
import { useCallback, useEffect, useRef, useState } from "react";
import { api, errorText } from "@/lib/api";
import { onAsk } from "@/lib/connection";
import { asFile, MOST_PAGES, type Shot, shotFrom } from "@/lib/photo";
import { Button, Dialog, Notice, Spinner } from "./ui";

type Torch = MediaTrackCapabilities & { torch?: boolean };
const touch = () => window.matchMedia("(pointer: coarse)").matches;

/** Takes the pages of one paper report, checks each photo, and hands them over as one file. */
export function ReportCamera({ onDone, usePhone }: { onDone: (file: File) => Promise<void>; usePhone?: () => void }) {
  const video = useRef<HTMLVideoElement>(null), stream = useRef<MediaStream | null>(null), picker = useRef<HTMLInputElement>(null);
  const [pages, setPages] = useState<Shot[]>([]);
  const [shot, setShot] = useState<Shot | null>(null);
  const [live, setLive] = useState(false);
  const [cameras, setCameras] = useState<MediaDeviceInfo[]>([]);
  const [chosen, setChosen] = useState("");
  const [light, setLight] = useState<boolean | null>(null);
  const [error, setError] = useState("");
  const [busy, setBusy] = useState("");
  const [handheld, setHandheld] = useState(false);
  useEffect(() => { setHandheld(touch()); }, []);
  const [zoom, setZoom] = useState(false);
  const looking = !shot;

  // The camera is on only while a photo can be taken.
  useEffect(() => {
    if (!looking) return;
    let here = true;
    const off = () => { stream.current?.getTracks().forEach((t) => t.stop()); stream.current = null; setLive(false); setLight(null); };
    (async () => {
      if (!navigator.mediaDevices?.getUserMedia) return setError(touch() ? "This address is not secure, so the page cannot show the camera. Use the camera app of this device instead." : "The camera works only on this computer (localhost) or over a secure https address.");
      try {
        const s = await navigator.mediaDevices.getUserMedia({ video: { ...(chosen ? { deviceId: { exact: chosen } } : { facingMode: { ideal: "environment" } }), width: { ideal: 3840 }, height: { ideal: 2160 } } });
        if (!here) return s.getTracks().forEach((t) => t.stop());
        stream.current = s;
        if (video.current) { video.current.srcObject = s; await video.current.play().catch(() => {}); }
        const track = s.getVideoTracks()[0];
        track.addEventListener("ended", () => { if (here) { setLive(false); setError("The camera was disconnected. Connect it and open this again."); } });
        setLight((track.getCapabilities?.() as Torch | undefined)?.torch ? false : null);
        setCameras((await navigator.mediaDevices.enumerateDevices()).filter((d) => d.kind === "videoinput" && d.deviceId));
        if (here) { setLive(true); setError(""); }
      } catch (e) {
        const name = (e as DOMException).name;
        if (here) setError(name === "NotAllowedError" ? "The camera is blocked. Allow it from the icon beside the web address, then open this again."
          : name === "NotFoundError" ? "This device has no camera." : "The camera could not be opened. Another program may be using it.");
      }
    })();
    return () => { here = false; off(); };
  }, [looking, chosen]);
  const kept = useRef<Shot[]>([]);
  useEffect(() => { kept.current = [...pages, ...(shot ? [shot] : [])]; });
  useEffect(() => () => kept.current.forEach((p) => URL.revokeObjectURL(p.url)), []);

  const take = useCallback(async (source: HTMLVideoElement | Blob) => {
    setBusy("take"); setError("");
    try { setShot(await shotFrom(source)); } catch (e) { setError(source instanceof Blob ? "This picture could not be opened. Take it again." : errorText(e)); }
    setBusy("");
  }, []);
  const ready = live && looking && !busy && pages.length < MOST_PAGES;
  useEffect(() => onAsk((what) => { if (what === "camera" && ready) take(video.current!); }), [ready, take]);
  const add = async (all: Shot[]) => {
    setBusy("add"); setError("");
    try { await onDone(await asFile(all)); } catch (e) { setPages(all); setShot(null); setError(errorText(e)); }
    setBusy("");
  };
  const all = shot ? [...pages, shot] : pages;
  return <div className="stack">
    {shot ? <>
      <div className={zoom ? "camera zoom" : "camera"}><img src={shot.url} alt={`Page ${all.length}, to check`} /></div>
      {shot.problem ? <Notice tone="amber" role="alert">{shot.problem}</Notice> : <Notice tone="green" role="status">The photo looks sharp. Check that the whole page is in it and that you can read the small print.</Notice>}
      <div className="row">
        <Button kind={shot.problem ? undefined : "primary"} icon={<Check size={17} aria-hidden />} busy={busy === "add"} onClick={() => add(all)}>{all.length === 1 ? (shot.problem ? "Use it anyway" : "Use this photo") : `Finish with ${all.length} pages`}</Button>
        {all.length < MOST_PAGES && <Button disabled={!!busy} onClick={() => { setPages(all); setShot(null); }}>Add another page</Button>}
        <Button kind={shot.problem ? "primary" : undefined} icon={<RefreshCw size={16} aria-hidden />} disabled={!!busy} onClick={() => { URL.revokeObjectURL(shot.url); setShot(null); }}>Take it again</Button>
        <Button icon={<ZoomIn size={16} aria-hidden />} onClick={() => setZoom(!zoom)}>{zoom ? "Show the whole page" : "Enlarge"}</Button>
      </div>
    </> : <>
      <p className="small">{pages.length ? `Page ${pages.length + 1}. ` : ""}Lay the page flat in good light. Fill the picture with it, and avoid shadows and shine.</p>
      <div className="camera"><video ref={video} muted playsInline aria-label="What the camera sees" hidden={!live} />{!live && !error && <p className="row muted"><Spinner /> Opening the camera</p>}{!live && error && <p className="muted">The camera is off.</p>}</div>
      <div className="row">
        {live && <Button kind="primary" icon={<Camera size={18} aria-hidden />} busy={busy === "take"} disabled={!ready} onClick={() => take(video.current!)}>Take the photo</Button>}
        {handheld && <Button kind={live ? undefined : "primary"} icon={<Smartphone size={16} aria-hidden />} onClick={() => picker.current?.click()}>Use the camera app</Button>}
        {light !== null && <Button aria-pressed={light} icon={<Lightbulb size={16} aria-hidden />} onClick={async () => { await stream.current?.getVideoTracks()[0].applyConstraints({ advanced: [{ torch: !light } as MediaTrackConstraintSet] }).catch(() => {}); setLight(!light); }}>Light</Button>}
        {cameras.length > 1 && <select className="input" style={{ width: "auto", maxWidth: "100%" }} aria-label="Camera" value={chosen || stream.current?.getVideoTracks()[0]?.getSettings().deviceId || ""} onChange={(e) => setChosen(e.target.value)}>{cameras.map((c, i) => <option key={c.deviceId} value={c.deviceId}>{c.label || `Camera ${i + 1}`}</option>)}</select>}
        {usePhone && !handheld && <Button icon={<Smartphone size={16} aria-hidden />} onClick={usePhone}>Use my phone instead</Button>}
      </div>
      {handheld && usePhone && <p className="muted small">On an iPhone or iPad, the camera app stops a recording that is running. The camera on this page is better during a conversation.</p>}
      <input ref={picker} type="file" accept="image/*" capture="environment" hidden aria-label="Camera app" onChange={(e) => { const f = e.target.files?.[0]; e.target.value = ""; if (f) take(f); }} />
    </>}
    {error && <Notice tone="red" role="alert">{error}</Notice>}
    {pages.length > 0 && <section aria-label="Pages so far" className="stack tight"><h3>{pages.length === 1 ? "1 page" : `${pages.length} pages`} so far</h3>
      <ul className="shots">{pages.map((p, i) => <li key={p.url}><img src={p.url} alt={`Page ${i + 1}`} /><button className="icon-btn" aria-label={`Remove page ${i + 1}`} disabled={!!busy} onClick={() => { URL.revokeObjectURL(p.url); setPages(pages.filter((x) => x !== p)); }}><Trash2 size={17} /></button></li>)}</ul>
      {!shot && <div><Button icon={<Check size={17} aria-hidden />} busy={busy === "add"} onClick={() => add(pages)}>Finish with {pages.length === 1 ? "this page" : `these ${pages.length} pages`}</Button></div>}</section>}
  </div>;
}

interface Link { link: string; qr: string; minutes: number; patient: string; count: number }

/** Shows a QR code. The phone that scans it adds photos to this patient, and they appear here by themselves. */
export function PhoneCamera({ target, patientId, onArrived, onClose }: { target: { encounter_id: string } | { patient_id: string }; patientId: string; onArrived: () => Promise<unknown>; onClose: () => void }) {
  const [link, setLink] = useState<Link | null>(null);
  const [error, setError] = useState("");
  const [got, setGot] = useState(0);
  const [over, setOver] = useState(false);
  const arrived = useRef(onArrived), body = JSON.stringify(target);
  useEffect(() => { arrived.current = onArrived; });
  const make = useCallback(() => {
    setOver(false); setError(""); setGot(0);
    api<Link>("/photo-link", { body: { ...JSON.parse(body), origin: window.location.origin } }).then(setLink).catch((e) => setError(errorText(e)));
  }, [body]);
  useEffect(() => { make(); }, [make]);
  useEffect(() => {
    if (!link || over) return;
    const end = Date.now() + link.minutes * 60_000;
    let seen = link.count, asking = false;
    const timer = setInterval(async () => {
      if (Date.now() > end) return setOver(true);
      if (asking) return;
      asking = true;
      try {
        const { count } = await api<{ count: number }>(`/photo-link/${patientId}`);
        if (count > seen) { seen = count; setGot(count - link.count); await arrived.current(); }
      } catch { /* the next round tries again */ }
      asking = false;
    }, 3000);
    return () => clearInterval(timer);
  }, [link, over, patientId]);
  return <Dialog title="Use your phone as the camera" onClose={onClose}>
    {error ? <Notice tone="amber" role="alert">{error}</Notice> : !link ? <p className="row muted"><Spinner /> Making the code</p> : over ? <><p>This code has ended.</p><div><Button kind="primary" onClick={make}>Make a new code</Button></div></> : <>
      <ol className="numbered"><li>Open the camera of your phone and point it at this code.</li><li>Open the link. Check that the phone shows <strong>{link.patient}</strong>.</li><li>Take the photos. They appear here by themselves.</li></ol>
      <img className="qr" src={link.qr} alt="QR code with the link for your phone" />
      <p role="status">{got ? <strong>{got === 1 ? "1 report has" : `${got} reports have`} arrived.</strong> : <span className="row muted"><Spinner size={16} /> Waiting for the first photo. Keep this open.</span>}</p>
      <p className="muted small">The code works for {link.minutes} minutes. It can only add reports to this patient, and shows no record. Do not let anyone else scan it.</p></>}
    <div><Button kind={got ? "primary" : undefined} onClick={onClose}>{got ? "Done" : "Close"}</Button></div>
  </Dialog>;
}
