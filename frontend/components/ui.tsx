"use client";
import { AlertTriangle, Check, CircleDashed, Info, Loader2, OctagonAlert, PenLine, X } from "lucide-react";
import { createContext, type ReactNode, useCallback, useContext, useEffect, useId, useRef, useState } from "react";
import { STATUS } from "@/lib/format";

export function Spinner({ size = 18 }: { size?: number }) {
  return <Loader2 className="spin" size={size} aria-hidden />;
}

export function Loading({ label = "Loading" }: { label?: string }) {
  return <div className="loading" role="status"><Spinner /> {label}</div>;
}

type ButtonProps = React.ButtonHTMLAttributes<HTMLButtonElement> & { kind?: "primary" | "danger" | "quiet"; small?: boolean; busy?: boolean; icon?: ReactNode };
export function Button({ kind, small, busy, icon, children, disabled, className, type = "button", ...rest }: ButtonProps) {
  return (
    <button type={type} className={["btn", kind, small && "small", className].filter(Boolean).join(" ")} disabled={disabled || busy} aria-busy={busy} {...rest}>
      {busy ? <Spinner /> : icon}{children}
    </button>
  );
}

interface FieldProps { label: string; hint?: ReactNode; error?: string; children: (p: { id: string; "aria-describedby"?: string; "aria-invalid"?: boolean }) => ReactNode; className?: string }
export function Field({ label, hint, error, children, className }: FieldProps) {
  const id = useId();
  const described = [hint && `${id}h`, error && `${id}e`].filter(Boolean).join(" ") || undefined;
  return (
    <div className={`field ${className ?? ""}`}>
      <label htmlFor={id}>{label}</label>
      {children({ id, "aria-describedby": described, "aria-invalid": error ? true : undefined })}
      {hint && <span className="hint" id={`${id}h`}>{hint}</span>}
      {error && <span className="error" id={`${id}e`} role="alert">{error}</span>}
    </div>
  );
}

type TextProps = Omit<React.InputHTMLAttributes<HTMLInputElement>, "onChange"> & { label: string; hint?: ReactNode; error?: string; onValue: (v: string) => void; wide?: boolean };
export function TextField({ label, hint, error, onValue, wide, ...rest }: TextProps) {
  return (
    <Field label={label} hint={hint} error={error} className={wide ? "wide" : undefined}>
      {(p) => <input className="input" autoComplete="off" {...p} {...rest} onChange={(e) => onValue(e.target.value)} />}
    </Field>
  );
}

type AreaProps = Omit<React.TextareaHTMLAttributes<HTMLTextAreaElement>, "onChange"> & { label: string; hint?: ReactNode; onValue: (v: string) => void };
export function TextArea({ label, hint, onValue, ...rest }: AreaProps) {
  return (
    <Field label={label} hint={hint} className="wide">
      {(p) => <textarea className="input" {...p} {...rest} onChange={(e) => onValue(e.target.value)} />}
    </Field>
  );
}

type SelectProps = Omit<React.SelectHTMLAttributes<HTMLSelectElement>, "onChange"> & { label: string; hint?: ReactNode; onValue: (v: string) => void; options: readonly (readonly [string, string])[] };
export function SelectField({ label, hint, onValue, options, ...rest }: SelectProps) {
  return (
    <Field label={label} hint={hint}>
      {(p) => <select className="input" {...p} {...rest} onChange={(e) => onValue(e.target.value)}>{options.map(([v, t]) => <option key={v} value={v}>{t}</option>)}</select>}
    </Field>
  );
}

export function Checkbox({ checked, onChange, children, disabled }: { checked: boolean; onChange: (v: boolean) => void; children: ReactNode; disabled?: boolean }) {
  return <label className="check"><input type="checkbox" checked={checked} disabled={disabled} onChange={(e) => onChange(e.target.checked)} /><span>{children}</span></label>;
}

export function Notice({ tone, children, role }: { tone?: "amber" | "red" | "green" | "pen"; children: ReactNode; role?: string }) {
  const Icon = tone === "red" ? OctagonAlert : tone === "amber" ? AlertTriangle : tone === "green" ? Check : Info;
  return <div className={`notice ${tone ?? ""}`} role={role}><Icon size={18} aria-hidden /><div>{children}</div></div>;
}

/** The four data states. Each has its own words, icon and line style, so colour is never the only signal. */
export function Confirmed({ children = "Confirmed" }: { children?: ReactNode }) {
  return <span className="tag pen"><PenLine size={13} aria-hidden />{children}</span>;
}
export function Suggested({ children = "AI suggestion" }: { children?: ReactNode }) {
  return <span className="tag pencil"><CircleDashed size={13} aria-hidden />{children}</span>;
}
export function Unverified({ children = "Needs review" }: { children?: ReactNode }) {
  return <span className="tag amber"><AlertTriangle size={13} aria-hidden />{children}</span>;
}
export function StatusTag({ status }: { status: string }) {
  return <span className={`tag ${status === "finalized" ? "green" : status === "under_review" ? "amber" : ""}`}>{status === "finalized" && <Check size={13} aria-hidden />}{STATUS[status] ?? status}</span>;
}

export function Dialog({ title, onClose, children, large }: { title: string; onClose: () => void; children: ReactNode; large?: boolean }) {
  const ref = useRef<HTMLDialogElement>(null);
  const id = useId();
  useEffect(() => { ref.current?.showModal(); }, []);
  return (
    <dialog ref={ref} className={large ? "large" : ""} aria-labelledby={id} onCancel={(e) => { e.preventDefault(); onClose(); }}>
      <div>
        <div className="row between" style={{ flexWrap: "nowrap" }}><h2 id={id}>{title}</h2><button className="icon-btn" onClick={onClose} aria-label="Close"><X size={20} /></button></div>
        {children}
      </div>
    </dialog>
  );
}

const ToastContext = createContext<(text: string, bad?: boolean) => void>(() => {});
export const useToast = () => useContext(ToastContext);
export function ToastProvider({ children }: { children: ReactNode }) {
  const [toast, setToast] = useState<{ text: string; bad?: boolean; key: number } | null>(null);
  const show = useCallback((text: string, bad?: boolean) => setToast({ text, bad, key: Date.now() }), []);
  useEffect(() => {
    if (!toast) return;
    const t = setTimeout(() => setToast(null), toast.bad ? 8000 : 3500);
    return () => clearTimeout(t);
  }, [toast]);
  return <ToastContext value={show}>{children}<div aria-live="polite">{toast && <div className={`toast ${toast.bad ? "bad" : ""}`} key={toast.key}>{toast.text}</div>}</div></ToastContext>;
}
