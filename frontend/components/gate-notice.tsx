"use client";
import { useEffect, useState, useSyncExternalStore } from "react";
import { gate, serverFetch } from "@/lib/gate";
import { Notice } from "./ui";

/** Set just before a visit to Cloudflare's page. Being refused again so soon means that the browser does not keep the sign-in. */
const LAST = "gpai-gate", SOON = 90_000;

/** Covers the screen when Cloudflare's email check stops accepting this browser. The page underneath, and all typing in it, stays. */
export function GateNotice() {
  const closed = useSyncExternalStore(gate.watch, gate.closed, () => false);
  const [again, setAgain] = useState(false);
  useEffect(() => {
    if (!closed) return;
    try { setAgain(Date.now() - Number(localStorage.getItem(LAST) ?? 0) < SOON); } catch { setAgain(true); }
    const ask = () => { serverFetch("/api/status").catch(() => {}); }; // a good answer closes this notice
    const timer = setInterval(ask, 3000);
    window.addEventListener("focus", ask);
    return () => { clearInterval(timer); window.removeEventListener("focus", ask); };
  }, [closed]);
  if (!closed) return null;
  const leave = () => { try { localStorage.setItem(LAST, String(Date.now())); } catch { /* storage is blocked */ } };
  return <div className="lock gate" role="dialog" aria-modal="true" aria-label="Confirm your email again">
    <div className="sheet stack">
      <h1>Confirm your email again</h1>
      <p>Cloudflare, which protects this shared link, no longer accepts your sign-in. GP-AI is still running, and anything you typed is still here.</p>
      <p>A new tab opens. Enter your email and the code there, then come back to this tab.</p>
      <a className="btn primary" href="/confirmed" target="_blank" onClick={leave} autoFocus>Confirm my email</a>
      {again && <Notice tone="amber"><strong>Did you just do this?</strong> Then your browser is not keeping the sign-in. Open the link in Chrome, Edge or Safari itself, not inside WhatsApp or Gmail and not in a private window, and allow cookies.</Notice>}
      <p className="small muted">If no code arrives, ask the person who sent you the link whether it is still open.</p>
    </div>
  </div>;
}
