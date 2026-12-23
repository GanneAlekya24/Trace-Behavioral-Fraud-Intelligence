import type { Metadata } from "next";
import { Globe, Landmark, Smartphone } from "lucide-react";
import Link from "next/link";
import { AutoRefresh } from "@/components/auto-refresh";
import { RiskBadge } from "@/components/badges";
import { Card } from "@/components/ui/card";
import { apiGet } from "@/lib/api";
import { BAND_COLOR, bandOf, dateTime, inr, tidy, titleCase } from "@/lib/format";
import type { FeedItem } from "@/lib/types";
import { cn } from "@/lib/utils";

export const metadata: Metadata = { title: "Live feed" };

const SHOW = 40;

export default async function FeedPage() {
  const items = await apiGet<FeedItem[]>(`/api/feed?limit=${SHOW}`);
  const alerts = items.filter((t) => t.score?.is_alert).length;
  return (
    <div className="mx-auto max-w-6xl space-y-6">
      <header className="flex flex-wrap items-end justify-between gap-4">
        <div className="space-y-1">
          <h1 className="text-3xl font-semibold">Live feed</h1>
          <p className="text-sm text-muted-foreground">Every payment TRACE scores, newest first. Most are normal; alerts are highlighted.</p>
        </div>
        <AutoRefresh />
      </header>

      <div className="grid gap-4 sm:grid-cols-3">
        <Card className="gap-1 px-4"><span className="text-sm text-muted-foreground">Payments shown</span><span className="text-3xl font-semibold tabular-nums">{items.length}</span></Card>
        <Card className="gap-1 px-4"><span className="text-sm text-muted-foreground">Alerts among them</span><span className={cn("text-3xl font-semibold tabular-nums", alerts > 0 && "text-red-600")}>{alerts}</span></Card>
        <Card className="gap-1 px-4"><span className="text-sm text-muted-foreground">Latest payment</span><span className="text-xl font-semibold">{items[0] ? dateTime(items[0].ts) : "—"}</span><span className="text-xs text-muted-foreground">simulated bank time</span></Card>
      </div>

      <Card className="p-0">
        <ul>
          {items.length === 0 && <li className="p-6 text-center text-muted-foreground">Nothing scored yet. Start the scorer and send some payments.</li>}
          {items.map((t) => {
            const s = t.score;
            const alert = Boolean(s?.is_alert);
            const what = t.merchant_category ? titleCase(t.merchant_category) : t.recipient_account ? `To ${t.recipient_account}` : t.channel;
            return (
              <li key={t.txn_id} className={cn("flex flex-wrap items-center gap-x-4 gap-y-1 border-b border-l-4 px-4 py-3 text-sm last:border-b-0", alert ? "bg-red-50/70 dark:bg-red-950/30" : "")}
                style={{ borderLeftColor: s ? BAND_COLOR[bandOf(s.risk_score)] : "transparent" }}>
                <span className="w-36 shrink-0 text-xs text-muted-foreground tabular-nums">{dateTime(t.ts)}</span>
                <span className="w-24 shrink-0">{s ? <RiskBadge score={s.risk_score} /> : <span className="text-xs text-muted-foreground">not scored</span>}</span>
                <span className="min-w-40 flex-1">
                  <Link href={`/customers/${t.customer_id}`} className="font-medium text-primary underline-offset-4 hover:underline">{t.customer_name ?? t.customer_id}</Link>
                  <span className="block text-xs text-muted-foreground">
                    {t.channel}{t.status === "declined" ? " (declined)" : ""} · {what}{t.city ? ` · ${t.city}` : ""}{t.country && t.country !== "IN" ? `, ${t.country}` : ""}
                  </span>
                  {alert && s?.reasons[0] && <span className="mt-0.5 block text-xs font-medium text-red-700 dark:text-red-300">{tidy(s.reasons[0].text)}</span>}
                </span>
                <span className="hidden items-center gap-2 text-muted-foreground md:flex" aria-hidden="true">
                  {t.device_id && <Smartphone className="size-3.5" />}
                  {t.ip_address && <Globe className="size-3.5" />}
                  {t.recipient_account && <Landmark className="size-3.5" />}
                </span>
                <span className="w-28 shrink-0 text-right font-medium tabular-nums">{inr(t.amount)}</span>
                {alert && (
                  <Link href={`/cases?q=${encodeURIComponent(t.customer_id)}&status=all`} className="rounded-full bg-red-600 px-2 py-0.5 text-xs font-medium text-white hover:bg-red-700">Alert · see case</Link>
                )}
              </li>
            );
          })}
        </ul>
      </Card>
      <p className="text-xs text-muted-foreground">
        Times are the simulated bank&apos;s clock. To watch a new attack arrive, run <code>docker compose exec api python -m app.simulator.cli attack</code>.
      </p>
    </div>
  );
}
