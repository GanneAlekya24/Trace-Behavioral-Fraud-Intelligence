"use server";

import { revalidatePath } from "next/cache";
import { redirect } from "next/navigation";
import { apiPost, apiPut } from "@/lib/api";

export type SettingsState = { error?: string; done?: string };

async function explain(res: Response, fallback: string): Promise<SettingsState> {
  if (res.status === 401) redirect("/login");
  const body = await res.json().catch(() => null);
  return { error: typeof body?.detail === "string" ? body.detail : fallback };
}

/** Saves the alert threshold and the retraining schedule. The API checks that the user is an admin. */
export async function saveSettings(_: SettingsState, form: FormData): Promise<SettingsState> {
  const threshold = Number(form.get("alert_threshold"));
  const schedule = form.get("retrain_schedule") === "weekly" ? "weekly" : "off";
  let res: Response;
  try {
    res = await apiPut("/api/admin/settings", { alert_threshold: threshold, retrain_schedule: schedule });
  } catch {
    return { error: "TRACE can't be reached right now. Nothing was saved." };
  }
  if (!res.ok) return explain(res, "The settings could not be saved.");
  revalidatePath("/settings");
  return { done: "Saved. New payments use these settings within about 10 seconds." };
}

/** Asks the trainer to retrain now. */
export async function retrainNow(): Promise<SettingsState> {
  let res: Response;
  try {
    res = await apiPost("/api/admin/retrain", {});
  } catch {
    return { error: "TRACE can't be reached right now." };
  }
  if (!res.ok) return explain(res, "Retraining could not be started.");
  revalidatePath("/settings");
  return { done: "Retraining has started. It takes about 7 minutes; refresh this page to see when it is done." };
}
