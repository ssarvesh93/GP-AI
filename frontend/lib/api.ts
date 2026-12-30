import { connection } from "./connection";
import { GateClosed, serverFetch } from "./gate";

export class ApiError extends Error {
  constructor(public status: number, message: string, public field?: string) {
    super(message);
  }
}

/** Fired when the session has ended, so the app can ask for the password without losing unsaved text. */
export const SESSION_ENDED = "gpai:session-ended";

/** The server names what cannot be used while the AI credit is used up. An empty string means that everything works. */
export type CreditOut = "" | "all" | "text" | "speech";
let creditOut: CreditOut = "";
const watchers = new Set<() => void>();
export const credit = {
  now: () => creditOut,
  watch: (f: () => void) => { watchers.add(f); return () => { watchers.delete(f); }; },
};

export async function api<T = unknown>(path: string, options: { method?: string; body?: unknown; file?: File; quiet?: boolean } = {}): Promise<T> {
  const { body, file, quiet } = options;
  const headers: Record<string, string> = { "X-GPAI": "1" };
  let payload: BodyInit | undefined;
  if (file) {
    payload = new FormData();
    payload.append("file", file);
  } else if (body !== undefined) {
    headers["Content-Type"] = "application/json";
    payload = JSON.stringify(body);
  }
  let res: Response;
  try {
    res = await serverFetch(`/api${path}`, { method: options.method ?? (payload ? "POST" : "GET"), headers, body: payload });
  } catch (e) {
    if (e instanceof GateClosed) throw new ApiError(0, e.message);
    connection.set("offline");
    throw new ApiError(0, "Cannot reach GP-AI. Check your internet connection and try again. If it still fails, ask the person who runs GP-AI whether it is switched on.");
  }
  const out = (res.headers.get("x-ai-credit") ?? "") as CreditOut;
  // An answer that is not JSON comes from the web server itself, which knows nothing about credit.
  if (out !== creditOut && res.headers.get("content-type")?.includes("json")) { creditOut = out; watchers.forEach((f) => f()); }
  const data = res.headers.get("content-type")?.includes("json") ? await res.json() : null;
  // Reading still works on a full disk, so only something stored shows that storing works again.
  const stored = res.ok && (options.method ?? (payload ? "POST" : "GET")) !== "GET";
  connection.set(res.status === 507 ? "storage" : res.status >= 500 && !data ? "offline" : connection.now() === "storage" && !stored ? "storage" : "");
  if (!res.ok) {
    if (res.status === 401 && !quiet) window.dispatchEvent(new Event(SESSION_ENDED));
    // The dev proxy answers 500 without JSON when the backend is not running.
    throw new ApiError(res.status, data?.detail ?? "GP-AI is not answering. Ask the person who runs it to check that it is still running, then try again.", data?.field);
  }
  return data as T;
}

export const errorText = (e: unknown) => (e instanceof Error ? e.message : "Something went wrong. Please try again.");

export function download(name: string, content: unknown) {
  const url = URL.createObjectURL(new Blob([JSON.stringify(content, null, 2)], { type: "application/json" }));
  const a = Object.assign(document.createElement("a"), { href: url, download: name });
  a.click();
  setTimeout(() => URL.revokeObjectURL(url), 1000);
}
