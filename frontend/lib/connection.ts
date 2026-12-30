import { useSyncExternalStore } from "react";

/** Whether the last request reached GP-AI, and whether it could store what it was given. */
export type Connection = "" | "offline" | "storage";
let now: Connection = "";
const watchers = new Set<() => void>();
export const connection = {
  set: (next: Connection) => { if (next !== now) { now = next; watchers.forEach((f) => f()); } },
  now: () => now,
  watch: (f: () => void) => { watchers.add(f); return () => { watchers.delete(f); }; },
};
export const useConnection = () => useSyncExternalStore(connection.watch, connection.now, () => "" as const);

/** One component asks another to do something, for example when the doctor said it. */
type Ask = "summary" | "close-summary" | "close-reports" | "microphone" | "camera" | "phone" | "show-suggestions" | "hide-suggestions";
export const ask = (what: Ask) => window.dispatchEvent(new CustomEvent("gpai:ask", { detail: what }));
export function onAsk(f: (what: Ask) => void) {
  const g = (e: Event) => f((e as CustomEvent<Ask>).detail);
  window.addEventListener("gpai:ask", g);
  return () => window.removeEventListener("gpai:ask", g);
}
