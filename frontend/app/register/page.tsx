"use client";
import Link from "next/link";
import { useRouter } from "next/navigation";
import { type FormEvent, useEffect, useState } from "react";
import { Button, Checkbox, Loading, Notice, TextField } from "@/components/ui";
import { StateField } from "@/components/place";
import { api, ApiError, errorText } from "@/lib/api";

const BLANK = { name: "", email: "", phone: "", password: "", qualification: "", specialty: "", council: "", registration_no: "", clinic_name: "", clinic_address: "", clinic_city: "", clinic_district: "", clinic_state: "" };

export default function Register() {
  const router = useRouter();
  const [open, setOpen] = useState<boolean | null>(null);
  const [f, setF] = useState(BLANK);
  const [again, setAgain] = useState("");
  const [declared, setDeclared] = useState(false);
  const [error, setError] = useState<{ text: string; field?: string } | null>(null);
  const [busy, setBusy] = useState(false);
  useEffect(() => { api<{ open: boolean }>("/auth/registration", { quiet: true }).then((r) => setOpen(r.open)).catch((e) => { setOpen(true); setError({ text: errorText(e) }); }); }, []);

  const field = (k: keyof typeof BLANK) => ({ value: f[k], onValue: (v: string) => setF({ ...f, [k]: v }), error: error?.field === k ? error.text : undefined });
  async function submit(e: FormEvent) {
    e.preventDefault();
    if (f.password !== again) return setError({ text: "The two passwords do not match.", field: "again" });
    setBusy(true); setError(null);
    try { await api("/auth/register", { body: { ...f, declaration: declared }, quiet: true }); router.replace("/"); } catch (err) {
      setError({ text: errorText(err), field: err instanceof ApiError ? err.field : undefined }); setBusy(false);
    }
  }
  if (open === null) return <Loading />;
  return (
    <main className="entry"><title>Register as a doctor | GP-AI</title>
      <div className="sheet register stack loose">
        <div className="stack tight"><span className="brand" style={{ padding: 0 }}>GP-AI</span><h1>Register as a doctor</h1></div>
        {!open ? <><Notice>New registrations are closed. Ask your clinic administrator for an invitation.</Notice><Link href="/login">Back to sign in</Link></> : (
          <form className="stack loose" onSubmit={submit}>
            <Notice>This opens a new clinic with its own private records. To join a clinic that already uses GP-AI, ask its administrator to register you instead.</Notice>
            <fieldset className="group"><legend>About you</legend><div className="grid2">
              <TextField wide label="Full name" autoComplete="name" required maxLength={200} {...field("name")} />
              <TextField label="Email" type="email" autoComplete="username" required {...field("email")} />
              <TextField label="Phone (optional)" type="tel" autoComplete="tel" {...field("phone")} />
            </div></fieldset>
            <fieldset className="group"><legend>Medical registration</legend><div className="grid2">
              <TextField label="Registration number" required maxLength={80} {...field("registration_no")} />
              <TextField label="Medical council" placeholder="For example: Goa Medical Council" required maxLength={120} {...field("council")} />
              <TextField label="Qualification (optional)" placeholder="For example: MBBS, MD" maxLength={120} {...field("qualification")} />
              <TextField label="Specialty (optional)" placeholder="For example: General medicine" maxLength={120} {...field("specialty")} />
            </div></fieldset>
            <fieldset className="group"><legend>Clinic</legend><div className="grid2">
              <TextField label="Clinic name" autoComplete="organization" required maxLength={200} {...field("clinic_name")} />
              <TextField label="Clinic address (optional)" autoComplete="street-address" maxLength={500} {...field("clinic_address")} />
              <TextField label="Town or city (optional)" maxLength={80} {...field("clinic_city")} />
              <TextField label="District (optional)" maxLength={80} {...field("clinic_district")} />
              <StateField label="State (optional)" value={f.clinic_state} onValue={(v) => setF({ ...f, clinic_state: v })} />
            </div></fieldset>
            <fieldset className="group"><legend>Password</legend><div className="grid2">
              <TextField label="Password" hint="At least 12 characters. A few unrelated words work well." type="password" autoComplete="new-password" required minLength={12} {...field("password")} />
              <TextField label="Type it again" type="password" autoComplete="new-password" required value={again} onValue={setAgain} error={error?.field === "again" ? error.text : undefined} />
            </div></fieldset>
            <Checkbox checked={declared} onChange={setDeclared}>I am a registered medical practitioner and these details are correct.</Checkbox>
            {error && !(error.field && (error.field in f || error.field === "again")) && <Notice tone="red" role="alert">{error.text}</Notice>}
            <Button type="submit" kind="primary" busy={busy} disabled={!declared}>Create my account</Button>
            <p className="muted small">Your registration is shown as not checked until someone else confirms it with the medical council.</p>
            <p className="new-here">Already registered? <Link href="/login">Sign in</Link></p>
          </form>)}
      </div>
    </main>
  );
}
