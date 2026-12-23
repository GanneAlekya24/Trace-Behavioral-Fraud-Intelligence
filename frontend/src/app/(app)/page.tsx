import type { Metadata } from "next";
import { BellRing, CheckCheck, CreditCard, FolderSearch, Handshake, ShieldAlert, Timer, type LucideIcon } from "lucide-react";
import Link from "next/link";
import { RiskBadge } from "@/components/badges";
import { Card } from "@/components/ui/card";
import { apiGet } from "@/lib/api";
import { dateOnly, inr, pct, tidy, titleCase } from "@/lib/format";
import type { CasePage, CaseStats, Evaluation, Summary } from "@/lib/types";
import { cn } from "@/lib/utils";

export const metadata: Metadata = { title: "Overview" };

const number = new Intl.NumberFormat("en-IN");
const orNull = <T,>(p: Promise<T>) => p.catch(() => null);

export default async function OverviewPage() {
  const [s, stats, ev, top] = await Promise.all([
    apiGet<Summary>("/api/summary"),
    apiGet<CaseStats>("/api/cases/stats"),
    orNull(apiGet<Evaluation>("/api/evaluation")),
    apiGet<CasePage>("/api/cases?limit=5"),
  ]);
  const tiles: TileProps[] = [
    { label: "Transactions scored", value: number.format(s.transactions), note: s.data_until ? `up to ${dateOnly(s.data_until)}` : "", icon: CreditCard, color: "bg-sky-100 text-sky-700" },
    { label: "TRACE alerts", value: number.format(s.alerts), note: `${number.format(s.alerts_last_7_days)} in the last 7 days`, icon: BellRing, color: "bg-orange-100 text-orange-700", href: "/cases?sort=newest", action: "See newest cases" },
    { label: "Cases to review", value: number.format(stats.open + stats.escalated), note: `${stats.escalated} escalated`, icon: FolderSearch, color: "bg-red-100 text-red-700", href: "/cases", action: "Start reviewing" },
    { label: "Confirmed fraud", value: number.format(s.confirmed_frauds), note: "payments, from all sources", icon: ShieldAlert, color: "bg-violet-100 text-violet-700", href: "/network", action: "Explore fraud links" },
  ];
  const decided = stats.confirmed + stats.dismissed;
  return (
    <div className="mx-auto max-w-6xl space-y-8">
      <header className="space-y-1">
        <h1 className="text-3xl font-semibold">Overview</h1>
      </header>

      <div className="grid gap-4 sm:grid-cols-2 xl:grid-cols-4">{tiles.map((t) => <Tile key={t.label} {...t} />)}</div>

      <section aria-labelledby="team" className="space-y-3">
        <h2 id="team" className="text-lg font-semibold">Investigations</h2>
        <div className="grid gap-4 sm:grid-cols-3">
          <Tile icon={CheckCheck} color="bg-teal-100 text-teal-800" href="/cases?status=confirmed" action="See confirmed cases" label="Cases decided" value={number.format(decided)} note={`${stats.confirmed} confirmed, ${stats.dismissed} dismissed`} />
          <Tile icon={Handshake} color="bg-emerald-100 text-emerald-800" label="Investigators agreed with TRACE" value={stats.analyst_agreement === null ? "—" : pct(stats.analyst_agreement, 0)} note={decided ? "of decided cases" : "No decisions yet"} />
          <Tile icon={Timer} color="bg-amber-100 text-amber-800" label="Average time to decision" value={stats.avg_minutes_to_decision === null ? "—" : `${stats.avg_minutes_to_decision} min`} note="from case creation" />
        </div>
      </section>

      {ev && (
        <section aria-labelledby="quality" className="space-y-3">
          <h2 id="quality" className="text-lg font-semibold">TRACE vs the legacy rules</h2>
          <p className="text-sm text-muted-foreground">
            Measured on {number.format(ev.transactions)} unseen transactions ({dateOnly(ev.test_from)} to {dateOnly(ev.test_to)}) containing {ev.fraud} fraudulent ones. Simulated data.
          </p>
          <Card className="overflow-x-auto p-0">
            <table className="w-full text-sm">
              <caption className="sr-only">Detection quality, TRACE compared with the legacy rules</caption>
              <thead className="border-b text-left text-xs text-muted-foreground"><tr><th scope="col" className="p-3">Measure</th><th scope="col" className="p-3 text-right">TRACE</th><th scope="col" className="p-3 text-right">Legacy rules</th></tr></thead>
              <tbody>
                {([
                  ["Precision (alerts that were fraud)", pct(ev.trace.precision), pct(ev.rules.precision)],
                  ["Precision in the top 100 alerts", pct(ev.trace.precision_at_k["100"], 0), pct(ev.rules.precision_at_k["100"], 0)],
                  ["Fraud caught (recall)", pct(ev.trace.recall), pct(ev.rules.recall)],
                  ["False-positive rate", pct(ev.trace.false_positive_rate, 3), pct(ev.rules.false_positive_rate, 2)],
                  ["False alerts to review", number.format(ev.trace.false_alerts), number.format(ev.rules.false_alerts)],
                ] as const).map(([m, a, b]) => (
                  <tr key={m} className="border-b last:border-0"><td className="p-3">{m}</td><td className="p-3 text-right font-medium tabular-nums">{a}</td><td className="p-3 text-right tabular-nums text-muted-foreground">{b}</td></tr>
                ))}
              </tbody>
            </table>
          </Card>
          <Card className="overflow-x-auto p-0">
            <table className="w-full text-sm">
              <caption className="p-4 text-left font-medium">Fraud caught by scenario</caption>
              <thead className="border-y text-left text-xs text-muted-foreground"><tr><th scope="col" className="p-3">Scenario</th><th scope="col" className="p-3 text-right">Fraud transactions</th><th scope="col" className="p-3 text-right">TRACE</th><th scope="col" className="p-3 text-right">Legacy rules</th></tr></thead>
              <tbody>
                {Object.entries(ev.scenarios).map(([k, v]) => (
                  <tr key={k} className="border-b last:border-0"><td className="p-3">{titleCase(k)}</td><td className="p-3 text-right tabular-nums">{v.transactions}</td><td className="p-3 text-right font-medium tabular-nums">{pct(v.trace_recall, 0)}</td><td className="p-3 text-right tabular-nums text-muted-foreground">{pct(v.rules_recall, 0)}</td></tr>
                ))}
              </tbody>
            </table>
          </Card>
        </section>
      )}

      <section aria-labelledby="top" className="space-y-3">
        <div className="flex items-baseline justify-between"><h2 id="top" className="text-lg font-semibold">Highest-priority cases</h2><Link href="/cases" className="text-sm text-primary underline-offset-4 hover:underline">Open the case queue</Link></div>
        <Card className="p-0">
          <ul>
            {top.items.length === 0 && <li className="p-4 text-sm text-muted-foreground">No open cases. Run the case builder to group new alerts.</li>}
            {top.items.map((c) => (
              <li key={c.case_id} className="flex flex-wrap items-center gap-3 border-b p-3 text-sm last:border-0">
                <RiskBadge score={c.priority} />
                <Link href={`/cases/${c.case_id}`} className="font-medium text-primary underline-offset-4 hover:underline">#{c.case_id} · {c.customer_name ?? c.customer_id}</Link>
                <span className="text-muted-foreground">{tidy(c.top_reasons[0] ?? "—")}</span>
                <span className="ml-auto tabular-nums">{inr(c.total_amount)}</span>
              </li>
            ))}
          </ul>
        </Card>
      </section>
    </div>
  );
}

type TileProps = { label: string; value: string; note?: string; icon: LucideIcon; color: string; href?: string; action?: string };

/** A summary card. With an href, the whole card opens that page. */
function Tile({ label, value, note, icon: Icon, color, href, action }: TileProps) {
  const card = (
    <Card className={cn("h-full flex-row gap-4 px-4", href && "transition-shadow group-hover:shadow-md group-hover:ring-primary/50")}>
      <span className={cn("self-start rounded-xl p-3", color)}><Icon className="size-6" aria-hidden="true" /></span>
      <span className="min-w-0">
        <span className="block text-muted-foreground">{label}</span>
        <span className="block text-3xl font-semibold">{value}</span>
        {note && <span className="block text-xs text-muted-foreground">{note}</span>}
        {action && <span className="mt-2 block font-medium text-primary underline-offset-4 group-hover:underline">{action}</span>}
      </span>
    </Card>
  );
  return href ? <Link href={href} className="group rounded-xl outline-none focus-visible:ring-2 focus-visible:ring-ring">{card}</Link> : card;
}
