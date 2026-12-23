"use server";

import { revalidatePath } from "next/cache";
import { redirect } from "next/navigation";
import { apiPost } from "@/lib/api";

export type DecisionState = { error?: string; saved?: boolean };

/** Sends the investigator's decision to the API. The API enforces roles, notes and the escalation rules. */
export async function decide(caseId: number, _: DecisionState, form: FormData): Promise<DecisionState> {
  const decision = String(form.get("decision") ?? "");
  const note = String(form.get("note") ?? "");
  if (!["confirm", "dismiss", "escalate"].includes(decision)) return { error: "Choose Confirm, Dismiss or Escalate." };

  let res: Response;
  try {
    res = await apiPost(`/api/cases/${caseId}/decision`, { decision, note });
  } catch {
    return { error: "TRACE can't be reached right now. Your decision was not saved." };
  }
  if (res.status === 401) redirect("/login");
  if (!res.ok) {
    const body = await res.json().catch(() => null);
    const detail = body?.detail;
    return { error: typeof detail === "string" ? detail : "The decision could not be saved. Please check the note and try again." };
  }
  revalidatePath(`/cases/${caseId}`);
  revalidatePath("/cases");
  revalidatePath("/");
  return { saved: true };
}

export type ReportState = { error?: string };

/** Asks the AI assistant for a report on this case. It only advises; it cannot change the case. */
export async function createReport(caseId: number): Promise<ReportState> {
  let res: Response;
  try {
    res = await apiPost(`/api/cases/${caseId}/report`, {});
  } catch {
    return { error: "TRACE can't be reached right now. Please try again." };
  }
  if (res.status === 401) redirect("/login");
  if (!res.ok) {
    const body = await res.json().catch(() => null);
    return { error: typeof body?.detail === "string" ? body.detail : "The report could not be created. Please try again." };
  }
  revalidatePath(`/cases/${caseId}`);
  return {};
}
