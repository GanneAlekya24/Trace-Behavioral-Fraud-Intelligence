"use client";

import { CheckCircle2, ShieldAlert, ShieldCheck, XCircle } from "lucide-react";
import { useActionState } from "react";
import { decide, type DecisionState } from "@/app/(app)/cases/[id]/actions";
import { Button } from "@/components/ui/button";
import { Label } from "@/components/ui/label";
import type { CaseStatus, Role } from "@/lib/types";

/** Confirm / Dismiss / Escalate with a note. TRACE only advises; the investigator decides. */
export function DecisionPanel({ caseId, status, role }: { caseId: number; status: CaseStatus; role: Role }) {
  const [state, action, pending] = useActionState<DecisionState, FormData>(decide.bind(null, caseId), {});

  if (status === "confirmed" || status === "dismissed") {
    return <p className="text-sm text-muted-foreground">This case is closed ({status}). Decisions cannot be changed.</p>;
  }
  if (status === "escalated" && role === "analyst") {
    return (
      <p className="flex items-center gap-2 text-sm text-muted-foreground">
        <ShieldAlert className="size-4 text-amber-600" aria-hidden="true" />
        Escalated. A senior investigator will make the final decision.
      </p>
    );
  }
  const canEscalate = status === "open";
  return (
    <form action={action} className="space-y-3">
      <Label htmlFor="note">Note <span className="font-normal text-muted-foreground">(required to dismiss or escalate)</span></Label>
      <textarea
        id="note"
        name="note"
        rows={3}
        maxLength={2000}
        className="w-full rounded-lg border border-input bg-background px-3 py-2 text-sm outline-none focus-visible:ring-3 focus-visible:ring-ring/50"
        placeholder="What did you check? e.g. called the customer, confirmed they did not make these transfers."
      />
      <div className="flex flex-wrap gap-2">
        <Button type="submit" name="decision" value="confirm" disabled={pending}>
          <ShieldCheck aria-hidden="true" /> Confirm fraud
        </Button>
        <Button type="submit" name="decision" value="dismiss" variant="outline" disabled={pending}>
          <XCircle aria-hidden="true" /> Dismiss
        </Button>
        {canEscalate && (
          <Button type="submit" name="decision" value="escalate" variant="secondary" disabled={pending}>
            <ShieldAlert aria-hidden="true" /> Escalate
          </Button>
        )}
      </div>
      <p role="status" aria-live="polite" className="min-h-5 text-sm">
        {state.error && <span className="text-destructive">{state.error}</span>}
        {state.saved && (
          <span className="inline-flex items-center gap-1 text-primary">
            <CheckCircle2 className="size-4" aria-hidden="true" /> Decision saved.
          </span>
        )}
      </p>
    </form>
  );
}
