import type { Metadata } from "next";
import { Sparkles } from "lucide-react";
import Link from "next/link";
import { FindPatterns } from "@/components/pattern-forms";
import { Card } from "@/components/ui/card";
import { apiGet, requireUser } from "@/lib/api";
import { dateOnly, inr, PATTERN_STATUS_STYLE } from "@/lib/format";
import type { Pattern } from "@/lib/types";
import { cn } from "@/lib/utils";

export const metadata: Metadata = { title: "Emerging patterns" };

const TABS = [["pending", "To review"], ["approved", "Approved"], ["rejected", "Rejected"]] as const;

export default async function PatternsPage({ searchParams }: { searchParams: Promise<{ status?: string }> }) {
  const user = await requireUser();
  const raw = (await searchParams).status;
  const status = TABS.find(([k]) => k === raw)?.[0] ?? "pending";
  const patterns = await apiGet<Pattern[]>(`/api/patterns?status=${status}`);
  const canDecide = user.role !== "analyst";

  return (
    <div className="mx-auto max-w-6xl space-y-6">
      <header className="space-y-1">
        <h1 className="text-3xl font-semibold">Emerging patterns</h1>
        <p className="max-w-3xl text-sm text-muted-foreground">
          The pattern discovery agent groups suspicious payments that no known fraud type explains: payments TRACE found risky
          but the fraud model does not recognise. {canDecide ? "Approve a pattern and TRACE adds risk to new payments that look like it." : "A senior investigator decides whether each one becomes a new detection signal."}
        </p>
      </header>

      <div className="flex flex-wrap items-center justify-between gap-4">
        <nav aria-label="Pattern filter" className="flex flex-wrap gap-2">
          {TABS.map(([key, label]) => (
            <Link key={key} href={key === "pending" ? "/patterns" : `/patterns?status=${key}`} aria-current={key === status ? "page" : undefined}
              className={cn("rounded-full border px-3 py-1 text-sm", key === status ? "border-primary bg-primary text-primary-foreground" : "hover:bg-muted")}>{label}</Link>
          ))}
        </nav>
        {canDecide && <FindPatterns />}
      </div>

      {patterns.length === 0 && (
        <Card className="items-center p-10 text-center text-muted-foreground">
          <Sparkles className="size-6" aria-hidden="true" />
          {status === "pending" ? "No patterns waiting for review." : `No ${status} patterns yet.`}
        </Card>
      )}

      <div className="grid gap-4 md:grid-cols-2">
        {patterns.map((p) => (
          <Link key={p.pattern_id} href={`/patterns/${p.pattern_id}`} className="group rounded-xl outline-none focus-visible:ring-2 focus-visible:ring-ring">
            <Card className="h-full gap-3 p-5 transition-shadow group-hover:shadow-md">
              <div className="flex items-start justify-between gap-3">
                <h2 className="font-heading text-lg leading-snug font-semibold text-primary group-hover:underline">#{p.pattern_id} · {p.title}</h2>
                <span className={cn("shrink-0 rounded-full px-2 py-0.5 text-xs font-medium capitalize", PATTERN_STATUS_STYLE[p.status])}>{p.status}</span>
              </div>
              <p className="text-sm text-muted-foreground">{p.description}</p>
              <dl className="mt-auto grid grid-cols-3 gap-2 border-t pt-3 text-sm">
                <div><dt className="text-xs text-muted-foreground">Payments</dt><dd className="font-semibold tabular-nums">{p.facts.payments}</dd></div>
                <div><dt className="text-xs text-muted-foreground">Customers</dt><dd className="font-semibold tabular-nums">{p.facts.customers}</dd></div>
                <div><dt className="text-xs text-muted-foreground">Total</dt><dd className="font-semibold tabular-nums">{inr(p.facts.total_amount)}</dd></div>
              </dl>
              <p className="text-xs text-muted-foreground">
                {dateOnly(p.facts.first_seen)} to {dateOnly(p.facts.last_seen)}
                {p.status === "approved" && ` · ${p.new_matches} new payment${p.new_matches === 1 ? "" : "s"} matched since approval`}
              </p>
            </Card>
          </Link>
        ))}
      </div>
    </div>
  );
}
