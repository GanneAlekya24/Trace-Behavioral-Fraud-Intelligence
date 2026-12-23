import type { Metadata } from "next";
import Link from "next/link";
import { RiskBadge } from "@/components/badges";
import { Card, CardContent, CardHeader, CardTitle } from "@/components/ui/card";
import { apiGet } from "@/lib/api";
import { dateOnly, dateTime, inr, pct, titleCase } from "@/lib/format";
import type { GapSide, RulesGap } from "@/lib/types";
import { cn } from "@/lib/utils";

export const metadata: Metadata = { title: "Rules gap" };

const number = new Intl.NumberFormat("en-IN");

export default async function RulesGapPage() {
  const g = await apiGet<RulesGap>("/api/rules-gap");
  const share = (n: number) => (g.confirmed_fraud ? pct(n / g.confirmed_fraud) : "—");
  const exam = g.exam;

  return (
    <div className="mx-auto max-w-6xl space-y-6">
      <header className="space-y-1">
        <h1 className="text-3xl font-semibold">Rules gap</h1>
        <p className="max-w-3xl text-sm text-muted-foreground">
          The bank&apos;s {g.rules.length} legacy rules run beside TRACE on every payment. This page shows the confirmed fraud each one caught
          and the other missed, so you can see where the old rules leave gaps.
        </p>
      </header>

      <section aria-labelledby="split" className="space-y-3">
        <h2 id="split" className="font-heading text-lg font-semibold">All {number.format(g.confirmed_fraud)} confirmed fraudulent payments</h2>
        <div className="grid gap-4 sm:grid-cols-2 lg:grid-cols-4">
          <Tile label="Caught by TRACE only" value={g.trace_only.total} note={`${share(g.trace_only.total)} · ${inr(g.trace_only.amount)}`} tone="border-t-brand-teal" />
          <Tile label="Caught by both" value={g.both} note={share(g.both)} tone="border-t-sky-400" />
          <Tile label="Caught by rules only" value={g.rules_only.total} note={`${share(g.rules_only.total)} · ${inr(g.rules_only.amount)}`} tone="border-t-orange-400" />
          <Tile label="Missed by both" value={g.neither} note={share(g.neither)} tone="border-t-slate-400" />
        </div>
        <p className="text-xs text-muted-foreground">Confirmed fraud is what the bank knows: earlier reports and investigators&apos; confirmations.</p>
      </section>

      {exam && (
        <Card>
          <CardHeader><CardTitle>The fair test: a period neither had seen</CardTitle></CardHeader>
          <CardContent className="space-y-4 text-sm">
            <p className="text-muted-foreground">
              {dateOnly(exam.test_from)} to {dateOnly(exam.test_to)}: {number.format(exam.transactions)} payments, {number.format(exam.fraud)} of them fraud,
              marked against the simulator&apos;s full answers (including fraud nobody reported).
            </p>
            <div className="overflow-x-auto">
              <table className="w-full">
                <caption className="sr-only">Share of fraud caught per fraud type</caption>
                <thead className="border-b text-left text-xs text-muted-foreground">
                  <tr><th scope="col" className="py-2">Fraud type</th><th scope="col" className="text-right">Fraud payments</th><th scope="col" className="text-right">Rules caught</th><th scope="col" className="text-right">TRACE caught</th></tr>
                </thead>
                <tbody>
                  {Object.entries(exam.scenarios).map(([name, s]) => (
                    <tr key={name} className="border-b last:border-0">
                      <td className="py-2 font-medium">{titleCase(name)}</td>
                      <td className="text-right tabular-nums">{number.format(s.transactions)}</td>
                      <td className="text-right tabular-nums">{pct(s.rules_recall)}</td>
                      <td className={cn("text-right tabular-nums", s.trace_recall > s.rules_recall && "font-semibold text-emerald-700")}>{pct(s.trace_recall)}</td>
                    </tr>
                  ))}
                </tbody>
              </table>
            </div>
            <p className="text-muted-foreground">
              In that period TRACE alone caught {number.format(exam.overlap.trace_only.transactions)} fraud payments ({inr(exam.overlap.trace_only.amount)});
              the rules alone caught {number.format(exam.overlap.rules_only.transactions)} ({inr(exam.overlap.rules_only.amount)}).
            </p>
          </CardContent>
        </Card>
      )}

      <div className="grid gap-6 lg:grid-cols-2">
        <Examples title="Fraud TRACE caught that the rules missed" side={g.trace_only} empty="None." />
        <Examples title="Fraud the rules caught that TRACE missed" side={g.rules_only} empty="None. TRACE also caught every fraud the rules caught." />
      </div>

      <Card className="overflow-x-auto p-0">
        <table className="w-full text-sm">
          <caption className="p-4 text-left font-heading text-base font-medium">How each legacy rule performs</caption>
          <thead className="border-y text-left text-xs text-muted-foreground">
            <tr>
              <th scope="col" className="p-3">Rule</th><th scope="col" className="p-3 text-right">Payments flagged</th><th scope="col" className="p-3 text-right">Confirmed fraud</th>
              <th scope="col" className="p-3 text-right">Right how often</th><th scope="col" className="p-3 text-right">TRACE also alerted</th>
            </tr>
          </thead>
          <tbody>
            {g.rules.map((r) => (
              <tr key={r.rule_id} className="border-b align-top last:border-0">
                <td className="p-3"><div className="font-medium">{r.rule_id} · {r.name}</div><div className="text-xs text-muted-foreground">{r.description}</div></td>
                <td className="p-3 text-right tabular-nums">{number.format(r.hits)}</td>
                <td className="p-3 text-right tabular-nums">{number.format(r.confirmed_fraud)}</td>
                <td className={cn("p-3 text-right tabular-nums", r.precision !== null && r.precision < 0.1 && "text-red-700")}>{r.precision === null ? "—" : pct(r.precision)}</td>
                <td className="p-3 text-right tabular-nums">{number.format(r.also_trace_alert)}</td>
              </tr>
            ))}
          </tbody>
        </table>
        <p className="px-4 pb-4 text-xs text-muted-foreground">&quot;Right how often&quot; is the share of a rule&apos;s flags that turned out to be confirmed fraud. Red: under 10%, so most of its alerts waste investigators&apos; time.</p>
      </Card>
    </div>
  );
}

function Tile({ label, value, note, tone }: { label: string; value: number; note: string; tone: string }) {
  return (
    <Card className={cn("gap-1 border-t-4 px-5", tone)}>
      <p className="text-sm text-muted-foreground">{label}</p>
      <p className="text-3xl font-semibold tabular-nums">{number.format(value)}</p>
      <p className="text-xs text-muted-foreground">{note}</p>
    </Card>
  );
}

function Examples({ title, side, empty }: { title: string; side: GapSide; empty: string }) {
  return (
    <Card className="overflow-x-auto p-0">
      <table className="w-full text-sm">
        <caption className="p-4 text-left">
          <span className="block font-heading text-base font-medium">{title}</span>
          <span className="text-xs text-muted-foreground">{number.format(side.total)} payments, {inr(side.amount)}. Largest first{side.total > side.examples.length ? `, showing ${side.examples.length}` : ""}.</span>
        </caption>
        <thead className="border-y text-left text-xs text-muted-foreground">
          <tr><th scope="col" className="p-3">Payment</th><th scope="col" className="p-3 text-right">Amount</th><th scope="col" className="p-3">TRACE risk</th><th scope="col" className="p-3">Case</th></tr>
        </thead>
        <tbody>
          {side.examples.length === 0 && <tr><td colSpan={4} className="p-4 text-muted-foreground">{empty}</td></tr>}
          {side.examples.map((t) => (
            <tr key={t.txn_id} className="border-b last:border-0">
              <td className="p-3">
                <div className="font-medium">{t.channel} · <Link href={`/customers/${t.customer_id}`} className="text-primary underline-offset-4 hover:underline">{t.customer_id}</Link></div>
                <div className="text-xs text-muted-foreground">{dateTime(t.ts)}{t.rule_hits.length ? ` · rules ${t.rule_hits.join(", ")}` : ""}</div>
              </td>
              <td className="p-3 text-right tabular-nums">{inr(t.amount)}</td>
              <td className="p-3">{t.score ? <RiskBadge score={t.score.risk_score} /> : "—"}</td>
              <td className="p-3">{t.case_id ? <Link href={`/cases/${t.case_id}`} className="text-primary underline-offset-4 hover:underline">#{t.case_id}</Link> : <span className="text-muted-foreground">—</span>}</td>
            </tr>
          ))}
        </tbody>
      </table>
    </Card>
  );
}
