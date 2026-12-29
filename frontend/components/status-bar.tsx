"use client";
import { useEffect, useRef, useState } from "react";
import { serverFetch } from "@/lib/gate";
import { Button, Notice } from "./ui";

/** Once a minute, asks whether GP-AI was updated and whether there is a notice for everybody. It never reloads the page by itself. */
export function StatusBar() {
  const [notice, setNotice] = useState("");
  const [updated, setUpdated] = useState(false);
  const first = useRef("");
  useEffect(() => {
    const ask = async () => {
      if (document.visibilityState !== "visible") return;
      try {
        const r = await serverFetch("/api/status");
        if (!r.ok) return;
        const s = await r.json() as { version: string; notice: string };
        first.current ||= s.version;
        setNotice(s.notice); setUpdated(s.version !== first.current);
      } catch { /* restarting, so ask again later */ }
    };
    ask();
    const timer = setInterval(ask, 60_000);
    document.addEventListener("visibilitychange", ask);
    return () => { clearInterval(timer); document.removeEventListener("visibilitychange", ask); };
  }, []);
  if (!notice && !updated) return null;
  return <div className="status-bar" role="status">
    {notice && <Notice tone="pen">{notice}</Notice>}
    {updated && <Notice tone="pen"><div className="row between"><span>GP-AI was updated. Refresh this page when it suits you. If the microphone is on, stop it first.</span><Button small onClick={() => window.location.reload()}>Refresh</Button></div></Notice>}
  </div>;
}
