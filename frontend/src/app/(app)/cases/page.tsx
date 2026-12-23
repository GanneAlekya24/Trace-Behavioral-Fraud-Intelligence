import type { Metadata } from "next";
import { BellRing, Flame, FolderSearch, Link2, Search, SlidersHorizontal, X, type LucideIcon } from "lucide-react";
import Link from "next/link";
import { RiskBadge, StatusBadge } from "@/components/badges";
import { Button } from "@/components/ui/button";
import { Card } from "@/components/ui/card";
import { Input } from "@/components/ui/input";
import { apiGet } from "@/lib/api";
import { BAND_COLOR, bandOf, dateTime, inr, tidy } from "@/lib/format";
import type { CasePage, CaseStats, CaseSummary } from "@/lib/types";
import { cn } from "@/lib/utils";

export const metadata: Metadata = { title: "Cases" };

const TABS = [["active", "To review"], ["escalated", "Escalated"], ["confirmed", "Confirmed"], ["dismissed", "Dismissed"], ["all", "All"]] as const;

// Cases only form from alerts (risk 60+), so lower bands would always be empty.
const BANDS = [["critical", "Critical (85+)"], ["high", "High (60–84)"]] as const;
const AMOUNTS = [["10000", "₹10,000 or more"], ["50000", "₹50,000 or more"], ["100000", "₹1 lakh or more"], ["500000", "₹5 lakh or more"]] as const;
const SELECT = "h-9 rounded-lg border border-input bg-card px-2 text-sm outline-none focus-visible:ring-2 focus-visible:ring-ring";

const PER_PAGE = 50;
const number = new Intl.NumberFormat("en-IN");
const HOUR = 3_600_000;

/** This page renders on the server once per request, so reading the clock is safe here. */
const requestTime = () => Date.now();

/** How long an undecided case has been waiting, and how worried to be about it. */
function waiting(c: CaseSummary, now: number): { text: string; tone: string; isNew: boolean } | null {
  if (c.status !== "open" && c.status !== "escalated") return null;
  const ms = Math.max(0, now - new Date(`${c.created_at}Z`).getTime());
  const h = ms / HOUR;
  const text = h < 1 ? `${Math.max(1, Math.round(ms / 60_000))} min` : h < 48 ? `${Math.floor(h)} h` : `${Math.floor(h / 24)} days`;
  const tone = h >= 24 ? "bg-red-100 text-red-800" : h >= 4 ? "bg-amber-100 text-amber-800" : "bg-muted text-muted-foreground";
  return { text, tone, isNew: h < 1 && c.status === "open" };
}

type Params = { status?: string; q?: string; sort?: string; page?: string; band?: string; amount?: string; city?: string; ring?: string; rings?: string };

export default async function CasesPage({ searchParams }: { searchParams: Promise<Params> }) {
  const { status: raw, q: rawQ, sort: rawSort, page: rawPage, band: rawBand, amount: rawAmount, city: rawCity, ring: rawRing, rings: rawRings } = await searchParams;
  const ring = /^\d{1,9}$/.test(rawRing ?? "") ? rawRing! : "";
  const rings = rawRings === "1" ? "1" : "";
  const band = BANDS.find(([k]) => k === rawBand)?.[0] ?? "";
  const amount = AMOUNTS.find(([k]) => k === rawAmount)?.[0] ?? "";
  const city = (rawCity ?? "").trim().slice(0, 80);
  const status = TABS.some(([k]) => k === raw) ? raw! : "active";
  const q = (rawQ ?? "").trim().slice(0, 80);
  const sort = rawSort === "newest" ? "newest" : "priority";
  const n = Math.max(1, Math.floor(Number(rawPage)) || 1);
  const query = new URLSearchParams({ status, q, sort, limit: String(PER_PAGE), offset: String((n - 1) * PER_PAGE) });
  if (band) query.set("band", band);
  if (amount) query.set("min_amount", amount);
  if (city) query.set("city", city);
  if (ring) query.set("ring", ring);
  if (rings) query.set("in_ring", "true");
  const [page, stats, cities] = await Promise.all([
    apiGet<CasePage>(`/api/cases?${query}`),
    apiGet<CaseStats>("/api/cases/stats").catch(() => null),
    apiGet<string[]>("/api/cases/cities").catch(() => [] as string[]),
  ]);
  const now = requestTime();
  const counts: Record<string, number> | null = stats && {
    active: stats.open + stats.escalated, escalated: stats.escalated, confirmed: stats.confirmed, dismissed: stats.dismissed,
    all: stats.open + stats.escalated + stats.confirmed + stats.dismissed,
  };
  const pages = Math.max(1, Math.ceil(page.total / PER_PAGE));
  /** This page's address with some parts changed. Parts at their usual value are left out. */
  const link = (change: { status?: string; sort?: string; page?: number; band?: string; amount?: string; city?: string; ring?: string; rings?: string }) => {
    const next = { status, q, sort, page: 1, band, amount, city, ring, rings, ...change };
    const p = new URLSearchParams();
    if (next.status !== "active") p.set("status", next.status);
    if (next.q) p.set("q", next.q);
    if (next.sort !== "priority") p.set("sort", next.sort);
    if (next.band) p.set("band", next.band);
    if (next.amount) p.set("amount", next.amount);
    if (next.city) p.set("city", next.city);
    if (next.ring) p.set("ring", next.ring);
    if (next.rings) p.set("rings", next.rings);
    if (next.page > 1) p.set("page", String(next.page));
    return p.size ? `/cases?${p}` : "/cases";
  };
  const chips = [
    band && { label: BANDS.find(([k]) => k === band)![1], clear: link({ band: "" }) },
    amount && { label: AMOUNTS.find(([k]) => k === amount)![1], clear: link({ amount: "" }) },
    city && { label: city, clear: link({ city: "" }) },
    ring && { label: `Ring #${ring}`, clear: link({ ring: "" }) },
    rings && { label: "Fraud rings only", clear: link({ rings: "" }) },
  ].filter((c): c is { label: string; clear: string } => Boolean(c));
  return (
    <div className="mx-auto max-w-6xl space-y-6">
      <header className="space-y-1">
        <h1 className="text-3xl font-semibold">Case queue</h1>
        <p className="text-sm text-muted-foreground">Alerts on the same customer are grouped into one case. TRACE advises; you decide.</p>
      </header>
      {stats && (
        <div className="grid gap-4 sm:grid-cols-3">
          <StatCard icon={FolderSearch} label="To review" value={number.format(stats.open + stats.escalated)} note="open and escalated" color="from-sky-500/15 text-sky-700" href={link({ status: "active" })} />
          <StatCard icon={BellRing} label="Escalated" value={number.format(stats.escalated)} note="waiting for a senior investigator" color="from-red-500/15 text-red-700" href={link({ status: "escalated" })} alert={stats.escalated > 0} />
          <StatCard icon={Flame} label="Critical" value={number.format(stats.active_critical)} note="to review, priority 85 or more" color="from-orange-500/15 text-orange-700" href={link({ status: "active", sort: "priority", band: "critical" })} />
        </div>
      )}
      <div className="flex flex-wrap items-center justify-between gap-4">
      <nav aria-label="Case filter" className="flex flex-wrap gap-2">
        {TABS.map(([key, label]) => (
          <Link key={key} href={link({ status: key })} aria-current={key === status ? "page" : undefined}
            className={cn("rounded-full border px-3 py-1 text-sm", key === status ? "border-primary bg-primary text-primary-foreground" : "hover:bg-muted")}>
            {label}
            {counts && <span className={cn("ml-1.5 rounded-full px-1.5 text-xs tabular-nums", key === status ? "bg-primary-foreground/20" : "bg-muted text-muted-foreground")}>{number.format(counts[key])}</span>}
          </Link>
        ))}
      </nav>
        <form action="/cases" role="search" className="flex gap-2">
          {status !== "active" && <input type="hidden" name="status" value={status} />}
          {sort !== "priority" && <input type="hidden" name="sort" value={sort} />}
          {band && <input type="hidden" name="band" value={band} />}
          {amount && <input type="hidden" name="amount" value={amount} />}
          {city && <input type="hidden" name="city" value={city} />}
          {ring && <input type="hidden" name="ring" value={ring} />}
          {rings && <input type="hidden" name="rings" value={rings} />}
          <Input key={q} name="q" type="search" defaultValue={q} aria-label="Search cases" placeholder="Name, city or case number" className="h-9 w-60 bg-card" />
          <Button type="submit" variant="outline" className="h-9"><Search aria-hidden="true" /> Search</Button>
        </form>
      </div>
      <form action="/cases" aria-label="Filter cases" className="flex flex-wrap items-end gap-3 rounded-xl border bg-card p-3">
        {status !== "active" && <input type="hidden" name="status" value={status} />}
        {q && <input type="hidden" name="q" value={q} />}
        {sort !== "priority" && <input type="hidden" name="sort" value={sort} />}
        {ring && <input type="hidden" name="ring" value={ring} />}
        <span className="flex h-9 items-center gap-2 pr-1 text-sm font-medium"><SlidersHorizontal className="size-4 text-muted-foreground" aria-hidden="true" /> Filters</span>
        <label className="space-y-1 text-xs text-muted-foreground">
          <span className="block">Risk</span>
          <select key={`b${band}`} name="band" defaultValue={band} className={SELECT}>
            <option value="">Any risk</option>
            {BANDS.map(([k, l]) => <option key={k} value={k}>{l}</option>)}
          </select>
        </label>
        <label className="space-y-1 text-xs text-muted-foreground">
          <span className="block">Amount</span>
          <select key={`a${amount}`} name="amount" defaultValue={amount} className={SELECT}>
            <option value="">Any amount</option>
            {AMOUNTS.map(([k, l]) => <option key={k} value={k}>{l}</option>)}
          </select>
        </label>
        <label className="space-y-1 text-xs text-muted-foreground">
          <span className="block">City</span>
          <select key={`c${city}`} name="city" defaultValue={city} className={SELECT}>
            <option value="">Any city</option>
            {city && !cities.includes(city) && <option value={city}>{city}</option>}
            {cities.map((c) => <option key={c} value={c}>{c}</option>)}
          </select>
        </label>
        <label className="space-y-1 text-xs text-muted-foreground">
          <span className="block">Linked cases</span>
          <select key={`r${rings}`} name="rings" defaultValue={rings} className={SELECT}>
            <option value="">All cases</option>
            <option value="1">Fraud rings only</option>
          </select>
        </label>
        <Button type="submit" className="h-9">Apply</Button>
        {chips.length > 0 && (
          <div className="flex flex-wrap items-center gap-2 sm:ml-auto">
            {chips.map((c) => (
              <Link key={c.label} href={c.clear} aria-label={`Remove filter: ${c.label}`} className="inline-flex items-center gap-1 rounded-full bg-primary/10 px-2.5 py-1 text-xs font-medium text-primary hover:bg-primary/20">
                {c.label} <X className="size-3" aria-hidden="true" />
              </Link>
            ))}
            <Link href={link({ band: "", amount: "", city: "", ring: "", rings: "" })} className="text-xs font-medium text-muted-foreground underline-offset-4 hover:underline">Clear all</Link>
          </div>
        )}
      </form>
      <p className="text-sm text-muted-foreground">
        {page.total} case{page.total === 1 ? "" : "s"}{q ? ` matching “${q}”` : ""}{chips.length ? " with these filters" : ""}, {sort === "priority" ? "riskiest" : "newest"} first.{" "}
        <Link href={link({ sort: sort === "priority" ? "newest" : "priority" })} className="font-medium text-primary underline-offset-4 hover:underline">Show {sort === "priority" ? "newest" : "riskiest"} first</Link>
      </p>
      <Card className="overflow-x-auto p-0">
        <table className="w-full text-sm">
          <caption className="sr-only">Cases, highest priority first</caption>
          <thead className="border-b text-left text-xs text-muted-foreground">
            <tr>
              <th scope="col" className="p-3">Priority</th><th scope="col" className="p-3">Case</th><th scope="col" className="p-3">Why it was flagged</th>
              <th scope="col" className="p-3 text-right">Alerts</th><th scope="col" className="p-3 text-right">Amount</th><th scope="col" className="p-3">Last alert</th><th scope="col" className="p-3">Waiting</th><th scope="col" className="p-3">Status</th>
            </tr>
          </thead>
          <tbody>
            {page.items.length === 0 && <tr><td colSpan={8} className="p-6 text-center text-muted-foreground">{q || chips.length ? "No case matches that search and these filters." : "No cases here."}</td></tr>}
            {page.items.map((c) => {
              const wait = waiting(c, now);
              return (
              <tr key={c.case_id} className="border-b transition-colors last:border-0 hover:bg-muted/50">
                <td className="border-l-4 p-3" style={{ borderLeftColor: BAND_COLOR[bandOf(c.priority)] }}><RiskBadge score={c.priority} /></td>
                <td className="p-3">
                  <Link href={`/cases/${c.case_id}`} className="font-medium text-primary underline-offset-4 hover:underline">#{c.case_id} · {c.customer_name ?? c.customer_id}</Link>
                  {wait?.isNew && <span className="ml-2 rounded-full bg-emerald-100 px-1.5 py-0.5 text-[0.65rem] font-semibold tracking-wide text-emerald-800 uppercase">New</span>}
                  <div className="text-xs text-muted-foreground">{c.customer_id}{c.city ? ` · ${c.city}` : ""}</div>
                  {c.ring_id !== null && (
                    <Link href={`/cases?status=all&ring=${c.ring_id}`} title="Cases of other customers that used the same device or IP address"
                      className="mt-1 inline-flex items-center gap-1 rounded-full bg-violet-100 px-2 py-0.5 text-xs font-medium text-violet-800 hover:bg-violet-200">
                      <Link2 className="size-3" aria-hidden="true" /> Ring of {c.ring_size} cases
                    </Link>
                  )}
                </td>
                <td className="max-w-sm p-3 text-muted-foreground">{tidy(c.top_reasons[0] ?? "Unusual combined pattern")}{c.top_reasons.length > 1 && <span className="whitespace-nowrap text-foreground/80"> and {c.top_reasons.length - 1} more</span>}</td>
                <td className="p-3 text-right tabular-nums">{c.n_alerts}</td>
                <td className="p-3 text-right tabular-nums">{inr(c.total_amount)}</td>
                <td className="p-3 whitespace-nowrap">{dateTime(c.last_alert_ts)}</td>
                <td className="p-3 whitespace-nowrap">{wait ? <span className={cn("rounded-full px-2 py-0.5 text-xs font-medium tabular-nums", wait.tone)} title={`Case opened ${dateTime(c.created_at)}`}>{wait.text}</span> : <span className="text-muted-foreground">—</span>}</td>
                <td className="p-3"><StatusBadge status={c.status} /></td>
              </tr>
              );
            })}
          </tbody>
        </table>
      </Card>
      {pages > 1 && (
        <nav aria-label="Pages" className="flex items-center justify-between text-sm">
          {n > 1 ? <Link href={link({ page: n - 1 })} className="font-medium text-primary underline-offset-4 hover:underline">Previous page</Link> : <span />}
          <span className="text-muted-foreground">Page {n} of {pages}</span>
          {n < pages ? <Link href={link({ page: n + 1 })} className="font-medium text-primary underline-offset-4 hover:underline">Next page</Link> : <span />}
        </nav>
      )}
    </div>
  );
}

type StatCardProps = { icon: LucideIcon; label: string; value: string; note: string; color: string; href?: string; alert?: boolean };

/** A number at the top of the queue. With an href, clicking it filters the list. */
function StatCard({ icon: Icon, label, value, note, color, href, alert }: StatCardProps) {
  const body = (
    <Card className={cn("h-full flex-row items-center gap-4 bg-gradient-to-br to-transparent px-4", color.split(" ")[0], href && "transition-shadow group-hover:shadow-md")}>
      <span className={cn("relative rounded-xl bg-card p-3 shadow-sm", color.split(" ")[1])}>
        <Icon className="size-5" aria-hidden="true" />
        {alert && <span aria-hidden="true" className="absolute -top-0.5 -right-0.5 size-2.5 animate-pulse rounded-full bg-red-500" />}
      </span>
      <span className="min-w-0">
        <span className="block text-sm text-muted-foreground">{label}</span>
        <span className="block text-2xl font-semibold tabular-nums">{value}</span>
        <span className="block truncate text-xs text-muted-foreground">{note}</span>
      </span>
    </Card>
  );
  return href ? <Link href={href} className="group rounded-xl outline-none focus-visible:ring-2 focus-visible:ring-ring">{body}</Link> : body;
}
