"use client";
import Link from "next/link";
import { type FormEvent, useState } from "react";
import { Button, Notice, TextField } from "@/components/ui";
import { api, errorText } from "@/lib/api";

export default function SetPassword() {
  const [password, setPassword] = useState("");
  const [again, setAgain] = useState("");
  const [error, setError] = useState("");
  const [done, setDone] = useState(false);
  const [busy, setBusy] = useState(false);
  async function submit(e: FormEvent) {
    e.preventDefault();
    if (password !== again) return setError("The two passwords do not match.");
    setBusy(true); setError("");
    try { await api("/auth/set-password", { body: { token: window.location.hash.slice(1), password }, quiet: true }); setDone(true); } catch (err) { setError(errorText(err)); }
    setBusy(false);
  }
  return (
    <main className="entry">
      <form className="sheet stack" onSubmit={submit}>
        <h1>{done ? "Password saved" : "Set your password"}</h1>
        {done ? <><p>You can sign in with your new password now.</p><Link className="btn primary" href="/login">Go to sign in</Link></> : (
          <>
            <TextField label="New password" hint="At least 12 characters. A few unrelated words work well." type="password" autoComplete="new-password" required minLength={12} value={password} onValue={setPassword} />
            <TextField label="Type it again" type="password" autoComplete="new-password" required value={again} onValue={setAgain} />
            {error && <Notice tone="red" role="alert">{error}</Notice>}
            <Button type="submit" kind="primary" busy={busy}>Save password</Button>
          </>
        )}
      </form>
    </main>
  );
}
