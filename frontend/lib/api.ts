export class ApiError extends Error {
  constructor(public status: number, message: string, public field?: string) {
    super(message);
  }
}

/** Fired when the session has ended, so the app can ask for the password without losing unsaved text. */
export const SESSION_ENDED = "gpai:session-ended";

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
    res = await fetch(`/api${path}`, { method: options.method ?? (payload ? "POST" : "GET"), headers, body: payload, cache: "no-store" });
  } catch {
    throw new ApiError(0, "Cannot reach GP-AI. Check that the backend is running, then try again.");
  }
  const data = res.headers.get("content-type")?.includes("json") ? await res.json() : null;
  if (!res.ok) {
    if (res.status === 401 && !quiet) window.dispatchEvent(new Event(SESSION_ENDED));
    // The dev proxy answers 500 without JSON when the backend is not running.
    throw new ApiError(res.status, data?.detail ?? "Cannot reach the GP-AI backend. Check that it is running.", data?.field);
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
