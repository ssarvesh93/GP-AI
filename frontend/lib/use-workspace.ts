"use client";
import { useCallback, useEffect, useRef, useState } from "react";
import { api, ApiError, errorText } from "./api";
import type { Encounter, Workspace } from "./types";

export type CaseFields = Pick<Encounter, "complaint" | "duration_value" | "duration_unit" | "history" | "examination" | "assessment" | "plan" | "investigations_ordered" | "follow_up_date" | "follow_up_note">;
type Draft = Partial<CaseFields>;
export type SaveState = "saved" | "waiting" | "saving" | "failed" | "conflict";

/**
 * Loads one consultation and saves it as the doctor types.
 * Every change goes through one queue, so requests never overtake each other, and a field stays in `draft` until the server confirms it.
 */
export function useWorkspace(id: string) {
  const [ws, setWs] = useState<Workspace | null>(null);
  const [draft, setDraft] = useState<Draft>({});
  const [state, setState] = useState<SaveState>("saved");
  const [error, setError] = useState("");
  const wsRef = useRef<Workspace | null>(null);
  const draftRef = useRef<Draft>({});
  const queue = useRef<Promise<unknown>>(Promise.resolve());
  const timer = useRef<ReturnType<typeof setTimeout>>(undefined);

  const accept = useCallback((next: Workspace) => { wsRef.current = next; setWs(next); }, []);
  const putDraft = useCallback((d: Draft) => { draftRef.current = d; setDraft(d); }, []);

  const enqueue = useCallback(<T,>(task: () => Promise<T>): Promise<T> => {
    const next = queue.current.then(task, task);
    queue.current = next.catch(() => {});
    return next;
  }, []);

  const saveNow = useCallback(async () => {
    clearTimeout(timer.current);
    const sent = draftRef.current;
    if (!wsRef.current || Object.keys(sent).length === 0) return;
    setState("saving");
    try {
      let next: Workspace;
      for (let attempt = 1; ; attempt++) {
        const base = wsRef.current;
        try { next = await api<Workspace>(`/encounters/${id}`, { method: "PATCH", body: { ...sent, revision: base.encounter.revision } }); break; } catch (e) {
          if (!(e instanceof ApiError) || e.status !== 409 || attempt > 3) throw e;
          // Something else was saved meanwhile, such as a value in another window. The typing is only in doubt if one of these same fields changed.
          const now = await api<Workspace>(`/encounters/${id}`);
          if (now.encounter.status !== "draft" || (Object.keys(sent) as (keyof Draft)[]).some((k) => now.encounter[k] !== base.encounter[k])) throw e;
          accept(now);
        }
      }
      const left = { ...draftRef.current };
      for (const k of Object.keys(sent) as (keyof Draft)[]) if (left[k] === sent[k]) delete left[k];
      accept(next); putDraft(left); setError("");
      setState(Object.keys(left).length ? "waiting" : "saved");
      if (Object.keys(left).length) timer.current = setTimeout(() => enqueue(saveNow).catch(() => {}), 800);
    } catch (e) {
      setError(errorText(e));
      setState(e instanceof ApiError && e.status === 409 ? "conflict" : "failed");
      if (e instanceof ApiError && (e.status === 0 || e.status >= 500)) timer.current = setTimeout(() => enqueue(saveNow).catch(() => {}), 6000);
      throw e;
    }
  }, [accept, enqueue, id, putDraft]);

  const setField = useCallback(<K extends keyof CaseFields>(key: K, value: CaseFields[K]) => {
    putDraft({ ...draftRef.current, [key]: value });
    setState((s) => (s === "conflict" ? s : "waiting"));
    clearTimeout(timer.current);
    timer.current = setTimeout(() => enqueue(saveNow).catch(() => {}), 800);
  }, [enqueue, putDraft, saveNow]);

  /** Saves anything typed, then performs one action that returns the updated consultation. */
  const act = useCallback((path: string, options?: Parameters<typeof api>[1]) => enqueue(async () => {
    await saveNow();
    const next = await api<Workspace>(`/encounters/${id}${path}`, options);
    accept(next);
    return next;
  }), [accept, enqueue, id, saveNow]);

  const refresh = useCallback(() => enqueue(async () => { const next = await api<Workspace>(`/encounters/${id}`); accept(next); return next; }), [accept, enqueue, id]);

  const resolveConflict = useCallback(async (keepMine: boolean) => {
    if (!keepMine) putDraft({});
    await refresh();
    setState(keepMine ? "waiting" : "saved"); setError("");
    if (keepMine) enqueue(saveNow).catch(() => {});
  }, [enqueue, putDraft, refresh, saveNow]);

  useEffect(() => {
    refresh().catch((e) => setError(errorText(e)));
    return () => { enqueue(saveNow).catch(() => {}); };
  }, [enqueue, refresh, saveNow]);

  const dirty = state !== "saved";
  useEffect(() => {
    if (!dirty) return;
    const warn = (e: BeforeUnloadEvent) => e.preventDefault();
    window.addEventListener("beforeunload", warn);
    return () => window.removeEventListener("beforeunload", warn);
  }, [dirty]);

  const values = ws ? ({ ...ws.encounter, ...draft } as Encounter) : null;
  /** True if the server has a newer record, or other heard values, than this screen. */
  const outdated = useCallback((l: { revision: number; heard_waiting: string[]; heard_medicines: string[] }) => {
    const now = wsRef.current;
    return !!now && (l.revision > now.encounter.revision || l.heard_medicines.join() !== now.heard_medicines.map((m) => `${m.id} ${m.rev}`).sort().join() || l.heard_waiting.join() !== Object.values(now.heard_waiting).map((v) => v.id).sort().join());
  }, []);
  return { ws, values, outdated, setField, act, refresh, state, error, retry: () => enqueue(saveNow).catch(() => {}), save: () => enqueue(saveNow), resolveConflict };
}
export type WorkspaceApi = ReturnType<typeof useWorkspace>;
