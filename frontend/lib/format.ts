let zone: string | undefined;
export const setTimeZone = (tz: string) => { zone = tz; };

const make = (o: Intl.DateTimeFormatOptions) => (iso: string) => new Intl.DateTimeFormat("en-IN", { timeZone: zone, ...o }).format(new Date(iso));

export const dateTime = make({ day: "numeric", month: "short", year: "numeric", hour: "numeric", minute: "2-digit" });
export const time = make({ hour: "numeric", minute: "2-digit" });
export const shortDate = make({ day: "numeric", month: "short", year: "numeric" });

/** For calendar dates (YYYY-MM-DD), which have no time zone. */
export const day = (d: string | null) =>
  d ? new Intl.DateTimeFormat("en-IN", { day: "numeric", month: "short", year: "numeric", timeZone: "UTC" }).format(new Date(`${d}T00:00:00Z`)) : "";

export const today = (offset = 0) => new Intl.DateTimeFormat("en-CA", { timeZone: zone }).format(new Date(Date.now() + offset * 864e5));

export const person = (p: { age: number | null; sex: string }) =>
  [p.age === null ? "Age not recorded" : `${p.age} years`, p.sex === "unknown" ? "" : p.sex].filter(Boolean).join(", ");

export const words = (s: string) => { const t = s.replaceAll("_", " "); return t.charAt(0).toUpperCase() + t.slice(1); };

export const STATUS: Record<string, string> = { draft: "Draft", under_review: "In review", finalized: "Finalized" };
export const CHANNELS = { sms: "SMS", email: "Email", whatsapp: "WhatsApp" } as const;
export const VITALS = {
  systolic: { label: "Systolic BP", unit: "mmHg" }, diastolic: { label: "Diastolic BP", unit: "mmHg" }, pulse: { label: "Pulse", unit: "/min" },
  temperature: { label: "Temperature", unit: "°C" }, resp_rate: { label: "Respiratory rate", unit: "/min" }, spo2: { label: "SpO₂", unit: "%" },
  glucose: { label: "Blood sugar", unit: "mg/dL" }, weight: { label: "Weight", unit: "kg" },
} as const;

export const range = (low: number | null, high: number | null) =>
  low !== null && high !== null ? `${low} to ${high}` : low !== null ? `${low} or more` : high !== null ? `up to ${high}` : "";
