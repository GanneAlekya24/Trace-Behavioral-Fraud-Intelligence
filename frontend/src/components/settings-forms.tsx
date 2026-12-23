"use client";

import { CheckCircle2, RefreshCw, Save } from "lucide-react";
import { useActionState } from "react";
import { retrainNow, saveSettings, type SettingsState } from "@/app/(app)/settings/actions";
import { Button } from "@/components/ui/button";

function Status({ state }: { state: SettingsState }) {
  return (
    <p role="status" aria-live="polite" className="min-h-5 text-sm">
      {state.error && <span className="text-destructive">{state.error}</span>}
      {state.done && <span className="inline-flex items-center gap-1 text-primary"><CheckCircle2 className="size-4" aria-hidden="true" /> {state.done}</span>}
    </p>
  );
}

const SELECT = "h-9 rounded-lg border border-input bg-card px-2 text-sm outline-none focus-visible:ring-2 focus-visible:ring-ring";

export function SettingsForm({ threshold, schedule, choices }: { threshold: number; schedule: "off" | "weekly"; choices: number[] }) {
  const [state, action, pending] = useActionState<SettingsState, FormData>(saveSettings, {});
  return (
    <form action={action} className="space-y-4">
      <label className="block space-y-1 text-sm">
        <span className="font-medium">Raise an alert when the risk score is at least</span>
        <select name="alert_threshold" defaultValue={String(threshold)} className={`${SELECT} block`}>
          {choices.map((t) => <option key={t} value={t}>{t}{t === 60 ? " (recommended)" : ""}</option>)}
        </select>
      </label>
      <fieldset className="space-y-1 text-sm">
        <legend className="font-medium">Retrain the model automatically</legend>
        <label className="flex items-center gap-2"><input type="radio" name="retrain_schedule" value="off" defaultChecked={schedule === "off"} /> Only when I press the button</label>
        <label className="flex items-center gap-2"><input type="radio" name="retrain_schedule" value="weekly" defaultChecked={schedule === "weekly"} /> Every week</label>
      </fieldset>
      <Button type="submit" disabled={pending}><Save aria-hidden="true" /> Save settings</Button>
      <Status state={state} />
    </form>
  );
}

export function RetrainButton({ busy }: { busy: boolean }) {
  const [state, action, pending] = useActionState<SettingsState>(retrainNow, {});
  return (
    <form action={action} className="space-y-2">
      <Button type="submit" variant="outline" disabled={pending || busy}><RefreshCw aria-hidden="true" /> {busy ? "Retraining is running…" : "Retrain now"}</Button>
      <Status state={state} />
    </form>
  );
}
