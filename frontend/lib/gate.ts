/**
 * With `start.py --share`, Cloudflare's email check stands in front of the app. When it no longer accepts a visitor, it answers a page
 * with its sign-in page, but a request from the app with a redirect to another site or a plain 401. Only a page visit can open it again.
 */
let closed = false;
const watchers = new Set<() => void>();
const set = (now: boolean) => { if (now !== closed) { closed = now; watchers.forEach((f) => f()); } };

export const gate = {
  closed: () => closed,
  watch: (f: () => void) => { watchers.add(f); return () => { watchers.delete(f); }; },
};

export class GateClosed extends Error {
  constructor() { super("Your email needs to be confirmed again. Nothing you typed is lost."); }
}

/** `fetch` for this app's own server. GP-AI never redirects a request, and its own 401 is always JSON. */
export async function serverFetch(path: string, options: RequestInit = {}): Promise<Response> {
  const res = await fetch(path, { ...options, cache: "no-store", redirect: "manual" });
  const refused = res.type === "opaqueredirect" || (res.status === 401 && !res.headers.get("content-type")?.includes("json"));
  set(refused);
  if (refused) throw new GateClosed();
  return res;
}
