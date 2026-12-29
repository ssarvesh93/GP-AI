"use client";
import { LogOut, LayoutDashboard, Settings, SlidersHorizontal, ShieldCheck, Users } from "lucide-react";
import Link from "next/link";
import { usePathname, useRouter } from "next/navigation";
import { createContext, type FormEvent, type ReactNode, useCallback, useContext, useEffect, useState, useSyncExternalStore } from "react";
import { api, credit, type CreditOut, errorText, SESSION_ENDED } from "@/lib/api";
import { gate } from "@/lib/gate";
import { setTimeZone } from "@/lib/format";
import { STILL_HERE } from "@/lib/use-listening";
import type { Me } from "@/lib/types";
import { StatusBar } from "./status-bar";
import { Button, Loading, Notice, TextField } from "./ui";

const MeContext = createContext<{ me: Me; reload: () => Promise<void>; creditOut: CreditOut } | null>(null);
export const useMe = () => useContext(MeContext)!;

const STOPPED = { all: "Suggestions, speech to text, spoken questions and summaries do", text: "Suggestions and summaries do", speech: "Speech to text and spoken questions do" };
/** Tells every doctor, on every page, why the AI features have stopped. */
export function CreditNotice() {
  const { creditOut } = useMe();
  if (!creditOut) return null;
  return <Notice tone="amber" role="status"><strong>AI features cannot be used now, because the AI credit (tokens) is used up.</strong> {STOPPED[creditOut]} not work until the person who runs GP-AI adds credit. You can still record, type notes and finish consultations, and the safety checks still run.</Notice>;
}

/** Covers the screen when the session ends or the desk is left idle. Unsaved text stays in place underneath. */
function Lock({ me, onUnlock }: { me: Me; onUnlock: () => void }) {
  const [password, setPassword] = useState("");
  const [code, setCode] = useState("");
  const [needCode, setNeedCode] = useState(me.user.mfa_enabled);
  const [error, setError] = useState("");
  const [busy, setBusy] = useState(false);
  async function submit(e: FormEvent) {
    e.preventDefault();
    setBusy(true); setError("");
    try {
      const r = await api<{ step: string }>("/auth/login", { body: { email: me.user.email, password, code, clinic_id: me.clinic.id }, quiet: true });
      if (r.step === "mfa") setNeedCode(true); else onUnlock();
    } catch (err) { setError(errorText(err)); }
    setBusy(false);
  }
  return (
    <div className="lock" role="dialog" aria-modal="true" aria-label="Sign in again">
      <form className="sheet stack" onSubmit={submit}>
        <h1>Sign in again</h1>
        <p className="muted">You were away or your session ended. Anything you typed is still here.</p>
        <p><strong>{me.user.name}</strong></p>
        <TextField label="Password" type="password" autoComplete="current-password" autoFocus required value={password} onValue={setPassword} />
        {needCode && <TextField label="Six-digit code" inputMode="numeric" autoComplete="one-time-code" value={code} onValue={setCode} />}
        {error && <Notice tone="red" role="alert">{error}</Notice>}
        <Button type="submit" kind="primary" busy={busy}>Continue</Button>
        <a href="/login">Use a different account</a>
      </form>
    </div>
  );
}

export function SessionProvider({ children }: { children: ReactNode }) {
  const [me, setMe] = useState<Me | null>(null);
  const [error, setError] = useState("");
  const [locked, setLocked] = useState(false);
  const creditOut = useSyncExternalStore(credit.watch, credit.now, () => "" as const);
  const router = useRouter();
  const path = usePathname();

  const reload = useCallback(async () => {
    try {
      const data = await api<Me>("/auth/me", { quiet: true });
      setTimeZone(data.clinic.timezone);
      setMe(data); setError("");
    } catch (e) {
      if ((e as { status?: number }).status === 401) router.replace("/login"); else setError(errorText(e));
    }
  }, [router]);
  useEffect(() => { reload(); }, [reload]);
  // The first request was refused by Cloudflare's email check. Once the email is confirmed, the page can open.
  useEffect(() => error ? gate.watch(() => { if (!gate.closed()) reload(); }) : undefined, [error, reload]);

  useEffect(() => {
    const end = () => setLocked(true);
    window.addEventListener(SESSION_ENDED, end);
    return () => window.removeEventListener(SESSION_ENDED, end);
  }, []);

  const idle = me?.idle_minutes;
  useEffect(() => {
    if (!idle) return;
    let last = Date.now();
    const active = () => { last = Date.now(); };
    const events = ["pointerdown", "keydown", "scroll", "touchstart", STILL_HERE];
    events.forEach((e) => window.addEventListener(e, active, { passive: true, capture: true }));
    const timer = setInterval(() => {
      if (Date.now() - last > idle * 60_000) { setLocked(true); api("/auth/logout", { method: "POST", quiet: true }).catch(() => {}); last = Date.now(); }
    }, 20_000);
    return () => { events.forEach((e) => window.removeEventListener(e, active, { capture: true })); clearInterval(timer); };
  }, [idle]);

  const mustSetUp = me?.mfa_setup_required && path !== "/settings";
  useEffect(() => { if (mustSetUp) router.replace("/settings"); }, [mustSetUp, router]);

  if (error) return <main className="entry"><div className="sheet stack"><h1>GP-AI is not available</h1><p>{error}</p><Button kind="primary" onClick={() => window.location.reload()}>Try again</Button></div></main>;
  if (!me || mustSetUp) return <Loading />;
  return (
    <MeContext value={{ me, reload, creditOut }}>
      <div inert={locked}>{children}</div>
      {locked && <Lock me={me} onUnlock={() => { setLocked(false); reload(); }} />}
    </MeContext>
  );
}

export function Shell({ children }: { children: ReactNode }) {
  const { me } = useMe();
  const path = usePathname();
  const router = useRouter();
  const doctor = me.roles.includes("doctor"), admin = me.roles.includes("admin") || me.roles.includes("technical");
  const items = [
    ...(doctor ? [["/", "Today", LayoutDashboard], ["/patients", "Patients", Users], ["/limits", "Limits", SlidersHorizontal]] as const : []),
    ...(admin ? [["/admin", "Admin", ShieldCheck]] as const : []),
    ["/settings", "Account", Settings] as const,
  ];
  const active = (href: string) => (href === "/" ? path === "/" : path.startsWith(href) || (href === "/patients" && path.startsWith("/encounters")));
  async function signOut() {
    await api("/auth/logout", { method: "POST", quiet: true }).catch(() => {});
    router.replace("/login");
  }
  return (
    <>
      <a className="skip" href="#main">Skip to content</a>
      {me.environment !== "production" && <div className="demo-bar">Development version. Use fictional patients only.</div>}
      <StatusBar />
      <div className="app">
        <nav className="nav" aria-label="Main">
          <Link className="brand" href="/">GP-AI</Link>
          <div className="clinic">{me.clinic.name}</div>
          {items.map(([href, label, Icon]) => <Link key={href} href={href} className="item" aria-current={active(href) ? "page" : undefined}><Icon size={20} aria-hidden />{label}</Link>)}
          <div className="spacer" />
          <div className="who"><strong>{me.user.name}</strong><br /><span className="muted">{me.registration.number ? `Reg. ${me.registration.number}` : me.user.email}</span></div>
          <button className="item" onClick={signOut}><LogOut size={20} aria-hidden />Sign out</button>
        </nav>
        <main className="main" id="main" tabIndex={-1}>
          {!path.startsWith("/encounters/") && <div className="page credit"><CreditNotice /></div>}
          {me.subscription_status !== "active" && <div className="page" style={{ marginBottom: 20 }}><Notice tone="amber">This clinic’s subscription is suspended. You can read records, finish open consultations and export data, but not start new ones.</Notice></div>}
          {children}
        </main>
      </div>
    </>
  );
}
