"use client";

import { CheckCircle2, Search, ShieldCheck, XCircle } from "lucide-react";
import { useActionState } from "react";
import { decidePattern, findPatterns, type ActionState } from "@/app/(app)/patterns/actions";
import { Button } from "@/components/ui/button";
import { Label } from "@/components/ui/label";

function Status({ state }: { state: ActionState }) {
  return (
    <p role="status" aria-live="polite" className="min-h-5 text-sm">
      {state.error && <span className="text-destructive">{state.error}</span>}
      {state.done && <span className="inline-flex items-center gap-1 text-primary"><CheckCircle2 className="size-4" aria-hidden="true" /> {state.done}</span>}
    </p>
  );
}

/** Approve / reject with a note. Approving turns the pattern into a detection signal. */
export function PatternDecision({ patternId }: { patternId: number }) {
  const [state, action, pending] = useActionState<ActionState, FormData>(decidePattern.bind(null, patternId), {});
  return (
    <form action={action} className="space-y-3">
      <Label htmlFor="note">Note <span className="font-normal text-muted-foreground">(required to reject)</span></Label>
      <textarea id="note" name="note" rows={3} maxLength={2000}
        className="w-full rounded-lg border border-input bg-background px-3 py-2 text-sm outline-none focus-visible:ring-3 focus-visible:ring-ring/50"
        placeholder="e.g. Matches the SIM-swap scam reported by other banks this month." />
      <div className="flex flex-wrap gap-2">
        <Button type="submit" name="decision" value="approve" disabled={pending}><ShieldCheck aria-hidden="true" /> Approve as a new signal</Button>
        <Button type="submit" name="decision" value="reject" variant="outline" disabled={pending}><XCircle aria-hidden="true" /> Reject</Button>
      </div>
      <Status state={state} />
    </form>
  );
}

/** Runs the pattern discovery agent now. */
export function FindPatterns() {
  const [state, action, pending] = useActionState<ActionState>(findPatterns, {});
  return (
    <form action={action} className="flex flex-wrap items-center gap-3">
      <Button type="submit" variant="outline" disabled={pending}><Search aria-hidden="true" /> {pending ? "Looking…" : "Look for new patterns"}</Button>
      <Status state={state} />
    </form>
  );
}
