import type { Metadata } from "next";
import { notFound } from "next/navigation";
import { RetrainButton, SettingsForm } from "@/components/settings-forms";
import { Card, CardContent, CardHeader, CardTitle } from "@/components/ui/card";
import { apiGet, requireUser } from "@/lib/api";
import { dateOnly, dateTime, pct } from "@/lib/format";
import type { AdminSettings, TrainingRun } from "@/lib/types";
import { cn } from "@/lib/utils";

export const metadata: Metadata = { title: "Settings" };

const number = new Intl.NumberFormat("en-IN");
const RUN_STYLE: Record<TrainingRun["status"], string> = {
  queued: "bg-sky-100 text-sky-900", running: "bg-amber-100 text-amber-900", done: "bg-emerald-100 text-emerald-900", failed: "bg-red-100 text-red-900",
};

export default async function SettingsPage() {
  if ((await requireUser()).role !== "admin") notFound(); // the API refuses too; this is just a clearer page
  const s = await apiGet<AdminSettings>("/api/admin/settings");
  const t = s.threshold_table;
  const busy = s.runs.some((r) => r.status === "queued" || r.status === "running");

  return (
    <div className="mx-auto max-w-6xl space-y-6">
      <header className="space-y-1">
        <h1 className="text-3xl font-semibold">Settings</h1>
        <p className="text-sm text-muted-foreground">Detection settings for the whole bank. Every change is recorded in the Activity log.</p>
      </header>

      <div className="grid gap-6 lg:grid-cols-[22rem_minmax(0,1fr)]">
        <Card className="lg:self-start">
          <CardHeader><CardTitle>Alerts and retraining</CardTitle></CardHeader>
          <CardContent className="space-y-3">
            <SettingsForm threshold={s.alert_threshold} schedule={s.retrain_schedule} choices={t.rows.map((r) => r.threshold)} />
            <p className="text-xs text-muted-foreground">Changes apply to new payments only. Past alerts and cases stay as they are.</p>
          </CardContent>
        </Card>

        <Card className="overflow-x-auto p-0">
          <table className="w-full text-sm">
            <caption className="p-4 text-left">
              <span className="block font-heading text-base font-medium">What each threshold would have meant</span>
              <span className="text-xs text-muted-foreground">
                Payments {t.since ? `since ${dateOnly(t.since)}, which the current model never trained on` : "so far"}, checked against {number.format(t.confirmed_fraud)} confirmed frauds.
                A lower threshold catches more fraud but sends more false alerts to investigators.
              </span>
            </caption>
            <thead className="border-y text-left text-xs text-muted-foreground">
              <tr>
                <th scope="col" className="p-3">Alert at</th><th scope="col" className="p-3 text-right">Alerts</th><th scope="col" className="p-3 text-right">Fraud caught</th>
                <th scope="col" className="p-3 text-right">False alerts</th><th scope="col" className="p-3 text-right">Alerts that were fraud</th><th scope="col" className="p-3 text-right">Share of fraud caught</th>
              </tr>
            </thead>
            <tbody>
              {t.rows.map((r) => (
                <tr key={r.threshold} className={cn("border-b last:border-0", r.threshold === s.alert_threshold && "bg-brand-teal/10 font-medium")}>
                  <td className="p-3">{r.threshold}{r.threshold === s.alert_threshold && <span className="ml-2 rounded bg-primary px-1.5 py-0.5 text-xs text-primary-foreground">in use</span>}</td>
                  <td className="p-3 text-right tabular-nums">{number.format(r.alerts)}</td>
                  <td className="p-3 text-right tabular-nums">{number.format(r.fraud_caught)}</td>
                  <td className="p-3 text-right tabular-nums">{number.format(r.false_alerts)}</td>
                  <td className="p-3 text-right tabular-nums">{r.precision === null ? "—" : pct(r.precision)}</td>
                  <td className="p-3 text-right tabular-nums">{r.share_of_fraud_caught === null ? "—" : pct(r.share_of_fraud_caught)}</td>
                </tr>
              ))}
            </tbody>
          </table>
        </Card>
      </div>

      <Card>
        <CardHeader><CardTitle>Retraining</CardTitle></CardHeader>
        <CardContent className="space-y-4 text-sm">
          <p className="max-w-3xl text-muted-foreground">
            Retraining teaches TRACE from every case investigators confirmed as fraud, saves a new model version and then looks for new
            emerging patterns. The new model scores new payments as soon as it is ready. In use now: <span className="font-mono text-foreground">{s.model_version ?? "none"}</span>.
          </p>
          <RetrainButton busy={busy} />
          <div className="overflow-x-auto">
            <table className="w-full">
              <caption className="sr-only">Recent retraining runs</caption>
              <thead className="border-b text-left text-xs text-muted-foreground">
                <tr><th scope="col" className="py-2">Run</th><th scope="col">Started by</th><th scope="col">Requested</th><th scope="col">Finished</th><th scope="col">Status</th><th scope="col">Result</th></tr>
              </thead>
              <tbody>
                {s.runs.length === 0 && <tr><td colSpan={6} className="py-3 text-muted-foreground">No retraining has been run from here yet.</td></tr>}
                {s.runs.map((r) => (
                  <tr key={r.run_id} className="border-b align-top last:border-0">
                    <td className="py-2">#{r.run_id}</td>
                    <td>{r.reason === "schedule" ? "Weekly schedule" : r.requested_by ?? "—"}</td>
                    <td className="whitespace-nowrap">{dateTime(r.requested_at)}</td>
                    <td className="whitespace-nowrap">{r.finished_at ? dateTime(r.finished_at) : "—"}</td>
                    <td><span className={cn("rounded-full px-2 py-0.5 text-xs font-medium capitalize", RUN_STYLE[r.status])}>{r.status}</span></td>
                    <td className="max-w-md text-xs text-muted-foreground">
                      {r.version && <div className="font-mono text-foreground">{r.version}</div>}
                      {r.message.split("\n")[0]}
                    </td>
                  </tr>
                ))}
              </tbody>
            </table>
          </div>
        </CardContent>
      </Card>
    </div>
  );
}
