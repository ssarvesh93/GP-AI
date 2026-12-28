"use client";
import { useState } from "react";
import { errorText } from "@/lib/api";
import type { Encounter, Workspace } from "@/lib/types";
import type { WorkspaceApi } from "@/lib/use-workspace";
import { useToast } from "../ui";

export interface StepProps { w: WorkspaceApi; ws: Workspace; values: Encounter; locked: boolean }

/** Runs one action at a time and reports any failure. `busy` holds the key of the action in progress. */
export function useAction() {
  const [busy, setBusy] = useState("");
  const toast = useToast();
  async function go(key: string, task: () => Promise<unknown>, done?: string): Promise<boolean> {
    setBusy(key);
    try { await task(); if (done) toast(done); return true; } catch (e) { toast(errorText(e), true); return false; } finally { setBusy(""); }
  }
  return { busy, go };
}
