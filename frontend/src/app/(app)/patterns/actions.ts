"use server";

import { revalidatePath } from "next/cache";
import { redirect } from "next/navigation";
import { apiPost } from "@/lib/api";

export type ActionState = { error?: string; done?: string };

async function failure(res: Response, fallback: string): Promise<ActionState> {
  if (res.status === 401) redirect("/login");
  const body = await res.json().catch(() => null);
  return { error: typeof body?.detail === "string" ? body.detail : fallback };
}

/** Approve or reject an emerging pattern. The API checks the role and the note. */
export async function decidePattern(patternId: number, _: ActionState, form: FormData): Promise<ActionState> {
  const decision = String(form.get("decision") ?? "");
  if (decision !== "approve" && decision !== "reject") return { error: "Choose Approve or Reject." };
  let res: Response;
  try {
    res = await apiPost(`/api/patterns/${patternId}/decision`, { decision, note: String(form.get("note") ?? "") });
  } catch {
    return { error: "TRACE can't be reached right now. Nothing was saved." };
  }
  if (!res.ok) return failure(res, "The decision could not be saved.");
  revalidatePath("/patterns");
  revalidatePath(`/patterns/${patternId}`);
  return { done: decision === "approve" ? "Approved. TRACE now watches new payments for this pattern." : "Rejected." };
}

/** Run the pattern discovery agent now. */
export async function findPatterns(): Promise<ActionState> {
  let res: Response;
  try {
    res = await apiPost("/api/patterns/discover", {});
  } catch {
    return { error: "TRACE can't be reached right now." };
  }
  if (!res.ok) return failure(res, "The search could not run.");
  const out: { candidates: number; patterns: number } = await res.json();
  revalidatePath("/patterns");
  return { done: out.patterns ? `Found ${out.patterns} new pattern${out.patterns === 1 ? "" : "s"} among ${out.candidates} unexplained payments.` : `No new pattern among ${out.candidates} unexplained payments.` };
}
