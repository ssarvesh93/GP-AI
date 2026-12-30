"use client";
import { type FormEvent, useCallback, useEffect, useState } from "react";
import { useMe } from "@/components/session";
import { Button, Confirmed, Notice, TextField, useToast } from "@/components/ui";
import { VoiceSamples } from "@/components/voice-samples";
import { useAction } from "@/components/workspace/shared";
import { api, errorText } from "@/lib/api";
import { dateTime } from "@/lib/format";

interface Device { id: string; device: string; last_seen: string; current: boolean }
const browser = (ua: string) => `${/Edg/.test(ua) ? "Edge" : /Chrome/.test(ua) ? "Chrome" : /Firefox/.test(ua) ? "Firefox" : /Safari/.test(ua) ? "Safari" : "Browser"} on ${/iPhone|iPad/.test(ua) ? "iPhone or iPad" : /Android/.test(ua) ? "Android" : /Windows/.test(ua) ? "Windows" : /Mac/.test(ua) ? "Mac" : "another device"}`;

export default function Account() {
  const { me, reload } = useMe();
  const toast = useToast();
  const { busy, go } = useAction();
  const [setup, setSetup] = useState<{ secret: string; qr: string } | null>(null);
  const [code, setCode] = useState("");
  const [password, setPassword] = useState("");
  const [turningOff, setTurningOff] = useState(false);
  const [pw, setPw] = useState({ current: "", next: "" });
  const [devices, setDevices] = useState<Device[]>([]);
  const load = useCallback(() => api<Device[]>("/auth/sessions").then(setDevices).catch((e) => toast(errorText(e), true)), [toast]);
  useEffect(() => { load(); }, [load]);
  const submit = (task: () => void) => (e: FormEvent) => { e.preventDefault(); task(); };

  return (
    <div className="page narrow">
      <title>Account | GP-AI</title>
      <div><h1>Account</h1><p className="muted">{me.user.name}, {me.user.email}</p></div>
      {me.mfa_setup_required && <Notice tone="amber" role="alert">Two-step sign-in is required here. Set it up below to continue.</Notice>}
      {me.roles.includes("doctor") && <section className="sheet stack" id="voice"><div><h2>Voice for patient questions</h2><p className="muted small">Each language has its own calm female voice. GP-AI finds the patient’s language by itself, so there is nothing to set. You can hear the voices here.</p></div><VoiceSamples /></section>}
      <section className="sheet stack">
        <div className="row between"><h2>Two-step sign-in</h2>{me.user.mfa_enabled && <Confirmed>On</Confirmed>}</div>
        {!me.user.mfa_enabled && !setup && <><p>Protect patient records with a code from your phone. Use any authenticator app, such as Google Authenticator or Microsoft Authenticator.</p><div><Button kind="primary" busy={busy === "setup"} onClick={() => go("setup", async () => setSetup(await api("/auth/mfa/setup", { method: "POST" })))}>Set up two-step sign-in</Button></div></>}
        {setup && <form className="stack" onSubmit={submit(() => go("enable", async () => { await api("/auth/mfa/enable", { body: { code } }); setSetup(null); setCode(""); await reload(); }, "Two-step sign-in is on."))}>
          <p>1. Scan this with your authenticator app.</p><img src={setup.qr} alt="QR code for your authenticator app" width={200} height={200} /><p className="small">Cannot scan it? Type this key into the app: <code style={{ wordBreak: "break-all" }}>{setup.secret}</code></p>
          <TextField label="2. Enter the six-digit code it shows" inputMode="numeric" autoComplete="one-time-code" required value={code} onValue={setCode} /><div><Button type="submit" kind="primary" busy={busy === "enable"}>Turn on</Button></div></form>}
        {me.user.mfa_enabled && !turningOff && <div><Button kind="quiet" onClick={() => setTurningOff(true)}>Turn off</Button></div>}
        {turningOff && <form className="stack" onSubmit={submit(() => go("off", async () => { await api("/auth/mfa/disable", { body: { code, password } }); setTurningOff(false); setCode(""); setPassword(""); await reload(); }, "Two-step sign-in is off."))}>
          <TextField label="Password" type="password" autoComplete="current-password" required value={password} onValue={setPassword} /><TextField label="Current six-digit code" inputMode="numeric" required value={code} onValue={setCode} />
          <div className="row"><Button type="submit" kind="danger" busy={busy === "off"}>Turn off</Button><Button onClick={() => setTurningOff(false)}>Cancel</Button></div></form>}
      </section>
      <section className="sheet"><header><h2>Change password</h2></header>
        <form className="stack" onSubmit={submit(() => go("pw", async () => { await api("/auth/change-password", { body: { current_password: pw.current, new_password: pw.next } }); setPw({ current: "", next: "" }); load(); }, "Password changed. Other devices were signed out."))}>
          <TextField label="Current password" type="password" autoComplete="current-password" required value={pw.current} onValue={(v) => setPw({ ...pw, current: v })} />
          <TextField label="New password" hint="At least 12 characters." type="password" autoComplete="new-password" required minLength={12} value={pw.next} onValue={(v) => setPw({ ...pw, next: v })} />
          <div><Button type="submit" busy={busy === "pw"}>Change password</Button></div></form>
      </section>
      <section className="sheet"><header><h2>Where you are signed in</h2></header><ul className="lines">{devices.map((d) => <li key={d.id} className="row between"><div>{browser(d.device)}<p className="muted small">Last used {dateTime(d.last_seen)}</p></div>{d.current ? <span className="tag">This device</span> : <Button small busy={busy === d.id} onClick={() => go(d.id, async () => { await api(`/auth/sessions/${d.id}`, { method: "DELETE" }); await load(); }, "Signed out.")}>Sign out</Button>}</li>)}</ul></section>
    </div>
  );
}
