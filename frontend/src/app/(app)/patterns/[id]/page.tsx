import type { Metadata } from "next";
import Link from "next/link";
import { RiskBadge } from "@/components/badges";
import { PatternDecision } from "@/components/pattern-forms";
import { Card, CardContent, CardHeader, CardTitle } from "@/components/ui/card";
import { apiGet, requireUser } from "@/lib/api";
import { dateOnly, dateTime, inr, PATTERN_STATUS_STYLE, tidy, titleCase } from "@/lib/format";
import type { PatternDetail } from "@/lib/types";
import { cn } from "@/lib/utils";

export async function generateMetadata({ params }: { params: Promise<{ id: string }> }): Promise<Metadata> {
  return { title: `Pattern #${(await params).id}` };
}

export default async function PatternPage({ params }: { params: Promise<{ id: string }> }) {
  const { id } = await params;
  const user = await requireUser();
  const p = await apiGet<PatternDetail>(`/api/patterns/${encodeURIComponent(id)}`);
  const f = p.facts;
  const counted = (items: { value: string; payments: number }[]) =>
    items.length ? items.map((i) => `${titleCase(i.value)} (${i.payments})`).join(", ") : "—";

  return (
    <div className="mx-auto max-w-6xl space-y-6">
      <Link href="/patterns" className="text-sm font-medium text-primary underline-offset-4 hover:underline">← All patterns</Link>
      <header className="space-y-3 rounded-2xl bg-sidebar p-6 text-sidebar-foreground md:px-8">
        <div className="flex items-center gap-3 text-sm text-sidebar-foreground/75">
          Emerging pattern #{p.pattern_id}
          <span className={cn("rounded-full px-2 py-0.5 text-xs font-medium capitalize", PATTERN_STATUS_STYLE[p.status])}>{p.status}</span>
        </div>
        <h1 className="text-3xl leading-tight font-semibold text-balance">{p.title}</h1>
        <p className="max-w-3xl text-sidebar-foreground/80">{p.description}</p>
        <p className="text-xs text-sidebar-foreground/60">Found {dateTime(p.created_at)}. The title and description are written from the facts below.</p>
      </header>

      <div className="grid gap-6 lg:grid-cols-[minmax(0,1fr)_22rem]">
        <Card>
          <CardHeader><CardTitle>What these payments have in common</CardTitle></CardHeader>
          <CardContent className="space-y-5 text-sm">
            <dl className="grid gap-4 sm:grid-cols-4">
              <Fact label="Payments" value={String(f.payments)} />
              <Fact label="Customers" value={String(f.customers)} />
              <Fact label="Total" value={inr(f.total_amount)} />
              <Fact label="Typical amount" value={inr(f.median_amount)} />
              <Fact label="Period" value={`${dateOnly(f.first_seen)} – ${dateOnly(f.last_seen)}`} wide />
              <Fact label="Average TRACE risk" value={`${f.average_risk} / 100`} />
              <Fact label="Fraud model's score" value={`${f.average_model_score} / 100`} />
            </dl>
            <div>
              <h3 className="font-medium">Most common reasons</h3>
              {f.shared_reasons.length === 0 ? <p className="text-muted-foreground">No single reason is shared by most of them.</p> : (
                <ul className="mt-1 space-y-1">
                  {f.shared_reasons.map((r) => (
                    <li key={r.text} className="flex justify-between gap-4 border-b py-1 last:border-0">
                      <span>{tidy(r.text)}</span><span className="shrink-0 text-muted-foreground tabular-nums">{r.payments} of {f.payments}</span>
                    </li>
                  ))}
                </ul>
              )}
            </div>
            <dl className="grid gap-3 sm:grid-cols-3">
              <Fact label="Channels" value={counted(f.channels)} />
              <Fact label="Countries" value={counted(f.countries)} />
              <Fact label="Merchant types" value={counted(f.merchant_categories)} />
            </dl>
            <p className="text-xs text-muted-foreground">
              A low fraud-model score means these payments do not look like fraud TRACE has learned from, which is why they form a new pattern.
            </p>
          </CardContent>
        </Card>

        <Card className="lg:self-start">
          <CardHeader><CardTitle>Decision</CardTitle></CardHeader>
          <CardContent className="space-y-3 text-sm">
            {p.status === "pending" ? (
              user.role === "analyst"
                ? <p className="text-muted-foreground">A senior investigator or admin decides whether this becomes a new detection signal.</p>
                : <>
                    <p className="text-muted-foreground">If you approve, new payments that look like these get +20 risk and the reason “Looks like approved emerging pattern #{p.pattern_id}”.</p>
                    <PatternDecision patternId={p.pattern_id} />
                  </>
            ) : (
              <>
                <p><span className="font-medium capitalize">{p.status}</span>{p.decided_by ? ` by ${p.decided_by}` : ""}{p.decided_at ? `, ${dateTime(p.decided_at)}` : ""}.</p>
                {p.note && <p className="text-muted-foreground">“{p.note}”</p>}
                {p.status === "approved" && <p>{p.new_matches} new payment{p.new_matches === 1 ? "" : "s"} matched it since.</p>}
              </>
            )}
          </CardContent>
        </Card>
      </div>

      <Card className="overflow-x-auto p-0">
        <table className="w-full text-sm">
          <caption className="p-4 text-left font-heading text-base font-medium">The payments in this pattern, riskiest first</caption>
          <thead className="border-y text-left text-xs text-muted-foreground">
            <tr><th scope="col" className="p-3">When</th><th scope="col" className="p-3">Customer</th><th scope="col" className="p-3">What</th><th scope="col" className="p-3 text-right">Amount</th><th scope="col" className="p-3">Risk</th><th scope="col" className="p-3">Reasons</th></tr>
          </thead>
          <tbody>
            {p.payments.map((t) => (
              <tr key={t.txn_id} className="border-b align-top last:border-0">
                <td className="p-3 whitespace-nowrap">{dateTime(t.ts)}</td>
                <td className="p-3"><Link href={`/customers/${t.customer_id}`} className="font-medium text-primary underline-offset-4 hover:underline">{t.customer_id}</Link></td>
                <td className="p-3">
                  <div className="font-medium">{t.channel}</div>
                  <div className="text-xs text-muted-foreground">{t.merchant_category ? titleCase(t.merchant_category) : t.recipient_account ? `To ${t.recipient_account}` : "—"}{t.country ? ` · ${t.country}` : ""}</div>
                </td>
                <td className="p-3 text-right tabular-nums">{inr(t.amount)}</td>
                <td className="p-3">{t.score && <RiskBadge score={t.score.risk_score} />}</td>
                <td className="p-3 text-xs text-muted-foreground">{t.score?.reasons.slice(0, 3).map((r) => <div key={r.code + r.text}>{tidy(r.text)}</div>)}</td>
              </tr>
            ))}
          </tbody>
        </table>
      </Card>
    </div>
  );
}

function Fact({ label, value, wide }: { label: string; value: string; wide?: boolean }) {
  return (
    <div className={wide ? "sm:col-span-2" : undefined}>
      <dt className="text-xs text-muted-foreground">{label}</dt>
      <dd className="font-medium">{value}</dd>
    </div>
  );
}
