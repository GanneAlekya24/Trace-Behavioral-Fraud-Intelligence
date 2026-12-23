import type { Metadata } from "next";
import { Network, Search } from "lucide-react";
import Link from "next/link";
import { RiskBadge } from "@/components/badges";
import { Button } from "@/components/ui/button";
import { Card } from "@/components/ui/card";
import { Input } from "@/components/ui/input";
import { apiGet } from "@/lib/api";
import { BAND_COLOR, bandOf, titleCase } from "@/lib/format";
import type { CustomerList } from "@/lib/types";
import { cn } from "@/lib/utils";

export const metadata: Metadata = { title: "Customers" };

const PER_PAGE = 50;
const number = new Intl.NumberFormat("en-IN");

type Params = { q?: string; sort?: string; alerted?: string; page?: string };

export default async function CustomersPage({ searchParams }: { searchParams: Promise<Params> }) {
  const sp = await searchParams;
  const q = (sp.q ?? "").trim().slice(0, 80);
  const sort = sp.sort === "name" ? "name" : "risk";
  const alerted = sp.alerted === "1";
  const n = Math.max(1, Math.floor(Number(sp.page)) || 1);
  const query = new URLSearchParams({ q, sort, limit: String(PER_PAGE), offset: String((n - 1) * PER_PAGE) });
  if (alerted) query.set("only_alerted", "true");
  const list = await apiGet<CustomerList>(`/api/customers?${query}`);
  const pages = Math.max(1, Math.ceil(list.total / PER_PAGE));
  /** This page's address with some parts changed. Parts at their usual value are left out. */
  const link = (change: { sort?: string; alerted?: boolean; page?: number }) => {
    const next = { q, sort, alerted, page: 1, ...change };
    const p = new URLSearchParams();
    if (next.q) p.set("q", next.q);
    if (next.sort !== "risk") p.set("sort", next.sort);
    if (next.alerted) p.set("alerted", "1");
    if (next.page > 1) p.set("page", String(next.page));
    return p.size ? `/customers?${p}` : "/customers";
  };
  const chip = (active: boolean) => cn("rounded-full border px-3 py-1 text-sm", active ? "border-primary bg-primary text-primary-foreground" : "hover:bg-muted");

  return (
    <div className="mx-auto max-w-6xl space-y-6">
      <header className="space-y-1">
        <h1 className="text-3xl font-semibold">Customers</h1>
        <p className="text-sm text-muted-foreground">Find any customer, not just those with cases. Open one to see what is normal for them.</p>
      </header>

      <div className="flex flex-wrap items-center justify-between gap-4">
        <nav aria-label="Show" className="flex flex-wrap gap-2">
          <Link href={link({ sort: "risk" })} aria-current={sort === "risk" ? "page" : undefined} className={chip(sort === "risk")}>Riskiest first</Link>
          <Link href={link({ sort: "name" })} aria-current={sort === "name" ? "page" : undefined} className={chip(sort === "name")}>A to Z</Link>
          <Link href={link({ alerted: !alerted })} aria-pressed={alerted} className={chip(alerted)}>Only with alerts</Link>
        </nav>
        <form action="/customers" role="search" className="flex gap-2">
          {sort !== "risk" && <input type="hidden" name="sort" value={sort} />}
          {alerted && <input type="hidden" name="alerted" value="1" />}
          <Input key={q} name="q" type="search" defaultValue={q} aria-label="Search customers" placeholder="Name, customer id or city" className="h-9 w-60 bg-card" />
          <Button type="submit" variant="outline" className="h-9"><Search aria-hidden="true" /> Search</Button>
        </form>
      </div>

      <p className="text-sm text-muted-foreground">{number.format(list.total)} customer{list.total === 1 ? "" : "s"}{q ? ` matching “${q}”` : ""}{alerted ? " with alerts" : ""}.</p>

      <Card className="overflow-x-auto p-0">
        <table className="w-full text-sm">
          <caption className="sr-only">Customers</caption>
          <thead className="border-b text-left text-xs text-muted-foreground">
            <tr>
              <th scope="col" className="p-3">Customer</th><th scope="col" className="p-3">Segment</th><th scope="col" className="p-3">City</th>
              <th scope="col" className="p-3">Highest risk</th><th scope="col" className="p-3 text-right">Alerts</th><th scope="col" className="p-3 text-right">Open cases</th><th scope="col" className="p-3"><span className="sr-only">Links</span></th>
            </tr>
          </thead>
          <tbody>
            {list.items.length === 0 && <tr><td colSpan={7} className="p-6 text-center text-muted-foreground">No customer matches.</td></tr>}
            {list.items.map((c) => {
              const initials = c.name.split(/\s+/).map((w) => w[0]).join("").slice(0, 2).toUpperCase();
              return (
                <tr key={c.customer_id} className="border-b transition-colors last:border-0 hover:bg-muted/50">
                  <td className="border-l-4 p-3" style={{ borderLeftColor: c.highest_risk !== null ? BAND_COLOR[bandOf(c.highest_risk)] : "transparent" }}>
                    <div className="flex items-center gap-3">
                      <span aria-hidden="true" className="flex size-8 shrink-0 items-center justify-center rounded-full bg-muted text-xs font-semibold">{initials}</span>
                      <div>
                        <Link href={`/customers/${c.customer_id}`} className="font-medium text-primary underline-offset-4 hover:underline">{c.name}</Link>
                        <div className="font-mono text-xs text-muted-foreground">{c.customer_id}</div>
                      </div>
                    </div>
                  </td>
                  <td className="p-3">{titleCase(c.segment)}<div className="text-xs text-muted-foreground">age {c.age}</div></td>
                  <td className="p-3">{c.city}</td>
                  <td className="p-3">{c.highest_risk !== null ? <RiskBadge score={c.highest_risk} /> : <span className="text-muted-foreground">—</span>}</td>
                  <td className="p-3 text-right tabular-nums">{c.alerts || <span className="text-muted-foreground">0</span>}</td>
                  <td className="p-3 text-right tabular-nums">
                    {c.open_cases > 0
                      ? <Link href={`/cases?q=${encodeURIComponent(c.customer_id)}`} className="rounded-full bg-red-100 px-2 py-0.5 text-xs font-medium text-red-800 hover:bg-red-200">{c.open_cases} open</Link>
                      : <span className="text-muted-foreground">0</span>}
                  </td>
                  <td className="p-3 text-right">
                    <Link href={`/network?customer=${c.customer_id}`} aria-label={`Network of ${c.name}`} title="Network" className="inline-flex rounded-md p-1.5 text-muted-foreground hover:bg-muted hover:text-foreground"><Network className="size-4" aria-hidden="true" /></Link>
                  </td>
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
