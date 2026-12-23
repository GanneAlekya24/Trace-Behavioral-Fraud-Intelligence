import type { Metadata } from "next";
import Link from "next/link";
import { AiReport } from "@/components/ai-report";
import { RiskBadge, StatusBadge } from "@/components/badges";
import { HoursChart, RatioChart } from "@/components/behavior-charts";
import { DecisionPanel } from "@/components/decision-panel";
import { NetworkGraph } from "@/components/network-graph";
import { PaymentExplainer, type Weights } from "@/components/payment-explainer";
import { PrintButton } from "@/components/print-button";
import { ReasonList } from "@/components/reason-list";
import { RiskDial } from "@/components/risk-dial";
import { Card, CardContent, CardHeader, CardTitle } from "@/components/ui/card";
import { apiGet, requireUser } from "@/lib/api";
import { hoursData, ratioData } from "@/lib/charts";
import { dateTime, duration, entityName, inr, tidy, titleCase } from "@/lib/format";
import type { CaseDetail, CaseReport, Customer, Graph } from "@/lib/types";

export async function generateMetadata({ params }: { params: Promise<{ id: string }> }): Promise<Metadata> {
  return { title: `Case #${(await params).id}` };
}

export default async function CasePage({ params }: { params: Promise<{ id: string }> }) {
  const { id } = await params;
  const user = await requireUser();
  const c = await apiGet<CaseDetail>(`/api/cases/${encodeURIComponent(id)}`);
  const [customer, graph, report] = await Promise.all([
    apiGet<Customer>(`/api/customers/${c.customer_id}`),
    apiGet<Graph>(`/api/network/customers/${c.customer_id}`),
    apiGet<CaseReport | null>(`/api/cases/${c.case_id}/report`),
  ]);
  // The blend weights are tuned per model version, so the "Why?" panel reads them from the model in use.
  const weights = await apiGet<{ weights?: Weights }>("/api/model").then((m) => m.weights ?? null).catch(() => null);
  const flagged = c.linked.filter((l) => l.confirmed_fraud || (l.hops_to_fraud !== null && l.hops_to_fraud <= 2));

  return (
    <div className="mx-auto max-w-6xl space-y-6">
      <header className="flex flex-wrap items-center gap-x-8 gap-y-5 rounded-2xl bg-sidebar p-6 text-sidebar-foreground md:px-8">
        <RiskDial score={c.priority} />
        <div className="min-w-0 flex-1 basis-80 space-y-2">
          <div className="flex items-center gap-3 text-sm text-sidebar-foreground/75">Case #{c.case_id} <StatusBadge status={c.status} /></div>
          <h1 className="text-3xl leading-tight font-semibold text-balance">
            {inr(c.total_amount)} in {c.n_alerts} suspicious payment{c.n_alerts === 1 ? "" : "s"}{c.n_alerts > 1 ? ` within ${duration(c.first_alert_ts, c.last_alert_ts)}` : ""}
          </h1>
          <p className="text-sidebar-foreground/80">
            <Link href={`/customers/${c.customer_id}`} className="font-medium text-brand-teal underline-offset-4 hover:underline">{c.customer_name ?? c.customer_id}</Link>
            {c.city ? ` from ${c.city}` : ""}, customer {c.customer_id}. Last alert {dateTime(c.last_alert_ts)}.
          </p>
        </div>
        <PrintButton />
      </header>

      <div className="grid gap-6 lg:grid-cols-[minmax(0,1fr)_22rem] print:block print:space-y-6">
        <div className="min-w-0 space-y-6">
          <Card>
            <CardHeader><CardTitle>Why TRACE flagged this</CardTitle></CardHeader>
            <CardContent><ReasonList reasons={c.top_reasons} /></CardContent>
          </Card>

          {c.ring.length > 0 && (
            <Card>
              <CardHeader><CardTitle>Part of a fraud ring: {c.ring_size} linked cases</CardTitle></CardHeader>
              <CardContent className="space-y-3 text-sm">
                <p className="text-muted-foreground">
                  The triage agent linked these cases because their payments used the same device or IP address as this one, from different customers.
                  Investigate them together.{" "}
                  <Link href={`/cases?status=all&ring=${c.ring_id}`} className="font-medium text-primary underline-offset-4 hover:underline">Show the whole ring in the queue</Link>
                </p>
                <div className="overflow-x-auto">
                  <table className="w-full">
                    <caption className="sr-only">Other cases in the same ring</caption>
                    <thead className="border-b text-left text-xs text-muted-foreground"><tr><th scope="col" className="py-2">Case</th><th scope="col">Shared with this case</th><th scope="col">Priority</th><th scope="col">Status</th></tr></thead>
                    <tbody>
                      {c.ring.slice(0, 10).map((k) => (
                        <tr key={k.case_id} className="border-b align-top last:border-0">
                          <td className="py-2"><Link href={`/cases/${k.case_id}`} className="font-medium text-primary underline-offset-4 hover:underline">#{k.case_id} · {k.customer_name ?? k.customer_id}</Link></td>
                          <td className="py-2 font-mono text-xs">{k.shared.length ? k.shared.join(", ") : <span className="font-sans text-muted-foreground">linked through another case in the ring</span>}</td>
                          <td className="py-2"><RiskBadge score={k.priority} /></td>
                          <td className="py-2"><StatusBadge status={k.status} /></td>
                        </tr>
                      ))}
                    </tbody>
                  </table>
                </div>
                {c.ring.length > 10 && <p className="text-xs text-muted-foreground">Showing 10 of {c.ring.length} other cases.</p>}
              </CardContent>
            </Card>
          )}

          <Card>
            <CardHeader><CardTitle>Who this customer is linked to</CardTitle></CardHeader>
            <CardContent><NetworkGraph graph={graph} /></CardContent>
          </Card>

          <Card>
            <CardHeader><CardTitle>AI investigation report</CardTitle></CardHeader>
            <CardContent><AiReport caseId={c.case_id} saved={report} /></CardContent>
          </Card>

          <Card className="min-w-0 overflow-x-auto p-0">
            <table className="w-full text-sm">
              <caption className="p-4 text-left font-heading text-base font-medium">Alerted payments, oldest first</caption>
              <thead className="border-y text-left text-xs text-muted-foreground">
                <tr><th scope="col" className="p-3">When</th><th scope="col" className="p-3">What</th><th scope="col" className="p-3 text-right">Amount</th><th scope="col" className="p-3">Risk</th><th scope="col" className="p-3">Evidence</th></tr>
              </thead>
              <tbody>
                {c.alerts.map((t) => (
                  <tr key={t.txn_id} className="border-b align-top last:border-0">
                    <td className="p-3 whitespace-nowrap">{dateTime(t.ts)}</td>
                    <td className="p-3">
                      <div className="font-medium">{t.channel}{t.status === "declined" ? " (declined)" : ""}</div>
                      <div className="text-xs text-muted-foreground">{t.merchant_category ? titleCase(t.merchant_category) : t.recipient_account ? `To ${t.recipient_account}` : "—"}{t.city ? ` · ${t.city}` : ""}</div>
                    </td>
                    <td className="p-3 text-right tabular-nums">{inr(t.amount)}</td>
                    <td className="p-3"><div className="flex flex-col items-start gap-2">{t.score && <RiskBadge score={t.score.risk_score} />}<PaymentExplainer txn={t} weights={weights} /></div></td>
                    <td className="p-3 text-xs text-muted-foreground">
                      {t.score?.reasons.slice(0, 3).map((r) => <div key={r.code + r.text}>{tidy(r.text)}</div>)}
                      {t.rule_hits.length > 0 && <div className="mt-1 font-medium text-foreground">Legacy rules: {t.rule_hits.join(", ")}</div>}
                    </td>
                  </tr>
                ))}
              </tbody>
            </table>
          </Card>
        </div>

        <div className="space-y-6 lg:sticky lg:top-6 lg:self-start">
          <Card className="print:hidden">
            <CardHeader><CardTitle>Your decision</CardTitle></CardHeader>
            <CardContent><DecisionPanel caseId={c.case_id} status={c.status} role={user.role} /></CardContent>
          </Card>
          <Card>
            <CardHeader><CardTitle>History</CardTitle></CardHeader>
            <CardContent>
              {c.decisions.length === 0 ? <p className="text-sm text-muted-foreground">No decisions yet.</p> : (
                <ol className="space-y-3 text-sm">
                  {c.decisions.map((d) => (
                    <li key={d.decision_id}>
                      <span className="font-medium">{titleCase(d.decision)}</span> by {d.by}
                      <div className="text-xs text-muted-foreground">{dateTime(d.created_at)}</div>
                      {d.note && <p className="mt-1 text-muted-foreground">“{d.note}”</p>}
                    </li>
                  ))}
                </ol>
              )}
            </CardContent>
          </Card>
        </div>
      </div>

      <div className="grid gap-6 lg:grid-cols-2">
        <Card>
          <CardHeader><CardTitle>How much bigger than usual</CardTitle></CardHeader>
          <CardContent>
            <p className="mb-2 text-sm text-muted-foreground">Each alerted payment, as a multiple of what this customer usually pays that way.</p>
            <RatioChart data={ratioData(c.alerts, customer.profile)} />
          </CardContent>
        </Card>
        <Card>
          <CardHeader><CardTitle>When they are usually active</CardTitle></CardHeader>
          <CardContent>
            <p className="mb-2 text-sm text-muted-foreground">Share of their payments by hour. The alerted payments happened in the red hours.</p>
            <HoursChart data={hoursData(customer.profile, c.alerts)} />
          </CardContent>
        </Card>
      </div>

      <Card>
        <CardHeader><CardTitle>Links to known fraud</CardTitle></CardHeader>
        <CardContent>
          <div className="overflow-x-auto">
            <table className="w-full text-sm">
              <caption className="mb-2 text-left text-sm text-muted-foreground">Accounts, devices and IP addresses in this case that are confirmed fraud, or within two links of it</caption>
              <thead className="border-b text-left text-xs text-muted-foreground"><tr><th scope="col" className="py-2">Type</th><th scope="col">Id</th><th scope="col">Link to confirmed fraud</th><th scope="col" className="text-right">Accounts sharing it</th></tr></thead>
              <tbody>
                {flagged.length === 0 && <tr><td colSpan={4} className="py-3 text-muted-foreground">None. No device, IP or account here is linked to known fraud.</td></tr>}
                {flagged.map((l) => (
                  <tr key={l.entity_type + l.entity_id} className="border-b last:border-0">
                    <td className="py-2">{entityName(l.entity_type)}</td><td className="font-mono text-xs">{l.entity_id}</td>
                    <td>{l.confirmed_fraud ? <span className="font-medium text-red-700">Confirmed fraud</span> : `${l.hops_to_fraud} link${l.hops_to_fraud === 1 ? "" : "s"} away`}</td>
                    <td className="text-right tabular-nums">{l.linked_accounts ?? "—"}</td>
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
