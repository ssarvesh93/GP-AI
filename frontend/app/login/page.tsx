"use client";
import { useRouter } from "next/navigation";
import Link from "next/link";
import { type FormEvent, useEffect, useState } from "react";
import { Button, Notice, TextField } from "@/components/ui";
import { api, errorText } from "@/lib/api";

type Step = { step: "done" | "mfa" } | { step: "clinic"; clinics: { id: string; name: string }[] };

export default function Login() {
  const router = useRouter();
  const [email, setEmail] = useState("");
  const [password, setPassword] = useState("");
  const [code, setCode] = useState("");
  const [step, setStep] = useState<Step | null>(null);
  const [forgot, setForgot] = useState(false);
  const [message, setMessage] = useState("");
  const [error, setError] = useState("");
  const [busy, setBusy] = useState(false);
  const [open, setOpen] = useState(false);
  useEffect(() => { api<{ open: boolean }>("/auth/registration", { quiet: true }).then((r) => setOpen(r.open)).catch(() => {}); }, []);

  async function signIn(clinic_id?: string) {
    setBusy(true); setError("");
    try {
      const r = await api<Step>("/auth/login", { body: { email, password, code, clinic_id }, quiet: true });
      if (r.step === "done") return router.replace("/");
      setStep(r);
    } catch (e) { setError(errorText(e)); setCode(""); }
    setBusy(false);
  }
  async function sendLink() {
    setBusy(true); setError("");
    try { setMessage((await api<{ message: string }>("/auth/forgot-password", { body: { email }, quiet: true })).message); } catch (e) { setError(errorText(e)); }
    setBusy(false);
  }
  const submit = (e: FormEvent) => { e.preventDefault(); if (forgot) sendLink(); else signIn(); };

  return (
    <main className="entry">
      <form className="sheet stack loose" onSubmit={submit}>
        <div className="stack tight">
          <span className="brand" style={{ padding: 0 }}>GP-AI</span>
          <h1>{forgot ? "Reset your password" : step?.step === "mfa" ? "Enter your code" : step?.step === "clinic" ? "Choose a clinic" : "Sign in"}</h1>
        </div>
        {step?.step === "clinic" ? (
          <div className="stack">{step.clinics.map((c) => <Button key={c.id} busy={busy} onClick={() => signIn(c.id)}>{c.name}</Button>)}</div>
        ) : step?.step === "mfa" ? (
          <TextField label="Six-digit code" hint="From the authenticator app on your phone." inputMode="numeric" autoComplete="one-time-code" autoFocus required value={code} onValue={setCode} />
        ) : (
          <div className="stack">
            <TextField label="Email" type="email" autoComplete="username" autoFocus required value={email} onValue={setEmail} />
            {!forgot && <TextField label="Password" type="password" autoComplete="current-password" required value={password} onValue={setPassword} />}
          </div>
        )}
        {error && <Notice tone="red" role="alert">{error}</Notice>}
        {message && <Notice tone="green" role="status">{message} During local development, the link appears in the backend terminal.</Notice>}
        {step?.step !== "clinic" && <Button type="submit" kind="primary" busy={busy}>{forgot ? "Send reset link" : step ? "Continue" : "Sign in"}</Button>}
        <Button kind="quiet" onClick={() => { setForgot(!forgot && !step); setStep(null); setCode(""); setError(""); setMessage(""); }}>{forgot || step ? "Back to sign in" : "Forgot your password?"}</Button>
        {open && !step && !forgot && <p className="new-here">New to GP-AI? <Link href="/register">Register as a doctor</Link></p>}
      </form>
    </main>
  );
}
