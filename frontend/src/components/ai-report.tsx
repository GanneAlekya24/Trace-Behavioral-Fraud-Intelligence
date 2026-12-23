"use client";

import { Sparkles } from "lucide-react";
import { useActionState } from "react";
import { createReport, type ReportState } from "@/app/(app)/cases/[id]/actions";
import { Button } from "@/components/ui/button";
import { dateTime, titleCase } from "@/lib/format";
import type { CaseReport } from "@/lib/types";

/** AI investigation report. Advice only: the investigator still decides. */
export function AiReport({ caseId, saved }: { caseId: number; saved: CaseReport | null }) {
  const [state, action, pending] = useActionState<ReportState>(createReport.bind(null, caseId), {});
  const r = saved?.report;
  return (
    <div className="space-y-4 text-sm">
      {!r && <p className="text-muted-foreground">Get a short summary of the evidence, possible innocent explanations and what to check next.</p>}
      {r && saved && (
        <>
          <div className="rounded-lg bg-accent p-4">
            <p className="font-heading text-lg font-semibold">The AI suggests: {titleCase(r.recommendation)}</p>
            <p className="text-muted-foreground">{titleCase(r.confidence)} confidence. Pattern: {titleCase(r.likely_pattern).toLowerCase()}.</p>
          </div>
          <p className="max-w-prose text-base">{r.summary}</p>
          <div>
            <h3 className="font-medium">Evidence</h3>
            <ul className="list-disc space-y-1.5 pl-5">
              {r.evidence.map((e) => (
                <li key={e.text}>
                  {e.text}{e.txn_ids.length > 0 && <span className="text-muted-foreground"> ({e.txn_ids.join(", ")})</span>}
                  {e.sources.length > 0 && (
                    <span className="ml-1 inline-flex flex-wrap gap-1 align-middle">
                      {e.sources.map((s) => <span key={s} className="rounded bg-muted px-1.5 py-0.5 text-[0.7rem] text-muted-foreground" title="The tool this fact came from">{toolName(s)}</span>)}
                    </span>
                  )}
                </li>
              ))}
            </ul>
          </div>
          <div className="grid gap-4 sm:grid-cols-2">
            <List title="Possible innocent explanations" items={r.innocent_explanations} />
            <List title="Check next" items={r.next_steps} />
          </div>
          <p className="text-xs text-muted-foreground">
            Written by AI ({saved.model}) on {dateTime(saved.created_at)}
            {r.tools_used?.length ? `, after checking: ${r.tools_used.map(toolName).join(", ").toLowerCase()}` : ""}. It can be wrong. You make the decision.
          </p>
        </>
      )}
      <form action={action}>
        <Button type="submit" variant="outline" disabled={pending}>
          <Sparkles aria-hidden="true" /> {pending ? "Reading the evidence…" : r ? "Write a new report" : "Ask the AI assistant"}
        </Button>
      </form>
      <p role="status" aria-live="polite" className="text-destructive">{state.error}</p>
    </div>
  );
}

const TOOL_NAMES: Record<string, string> = {
  get_case_alerts: "Case alerts", get_customer_profile: "Customer profile", get_transaction_history: "Payment history",
  get_network: "Network", get_similar_cases: "Similar past cases", get_rule_hits: "Legacy rules",
};
const toolName = (t: string) => TOOL_NAMES[t] ?? t;

function List({ title, items }: { title: string; items: string[] }) {
  if (items.length === 0) return null;
  return (
    <div>
      <h3 className="font-medium">{title}</h3>
      <ul className="list-disc space-y-1 pl-5">{items.map((i) => <li key={i}>{i}</li>)}</ul>
    </div>
  );
}
