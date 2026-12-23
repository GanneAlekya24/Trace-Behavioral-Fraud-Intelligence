import type { Metadata } from "next";
import Link from "next/link";
import { RiskBadge, StatusBadge } from "@/components/badges";
import { HoursChart } from "@/components/behavior-charts";
import { NetworkGraph } from "@/components/network-graph";
import { Card, CardContent, CardHeader, CardTitle } from "@/components/ui/card";
import { apiGet } from "@/lib/api";
import { hoursData } from "@/lib/charts";
import { dateOnly, dateTime, inr, titleCase } from "@/lib/format";
import type { CasePage, Customer, Graph, TxnPage } from "@/lib/types";

export async function generateMetadata({ params }: { params: Promise<{ id: string }> }): Promise<Metadata> {
  return { title: `Customer ${(await params).id}` };
}

export default async function CustomerPage({ params }: { params: Promise<{ id: string }> }) {
  const id = encodeURIComponent((await params).id);
  const [c, txns, cases, graph] = await Promise.all([
    apiGet<Customer>(`/api/customers/${id}`),
    apiGet<TxnPage>(`/api/customers/${id}/transactions?limit=15`),
    apiGet<CasePage>(`/api/cases?status=all&customer_id=${id}&limit=20`),
    apiGet<Graph>(`/api/network/customers/${id}`),
  ]);
  const p = c.profile;
  return (
    <div className="mx-auto max-w-6xl space-y-6">
      <header className="space-y-1">
        <h1 className="text-3xl font-semibold">{c.name}</h1>
        <p className="text-sm text-muted-foreground">
          {c.customer_id} · {titleCase(c.segment)}, {c.age} · {c.city}, {c.state} · {titleCase(c.account_type)} account {c.account_id} since {dateOnly(c.account_opened)}
          {c.phone && <> · Phone <span className="font-mono">{c.phone}</span></>}
        </p>
        {c.pii_masked && <p className="text-xs text-muted-foreground">Personal details (phone number, income) are partly hidden for your role.</p>}
      </header>

      <div className="grid gap-4 sm:grid-cols-2 xl:grid-cols-4">
        <Tile label="Monthly income" value={c.monthly_income === null ? "Hidden for your role" : inr(c.monthly_income)} />
        <Tile label="Alerts so far" value={String(c.alerts)} />
        <Tile label="Highest risk seen" value={c.highest_risk === null ? "—" : String(Math.round(c.highest_risk))} />
        <Tile label="Usual activity" value={p ? `${p.txns_per_week} txns / week` : "Not enough history"} />
      </div>

      {p && (
        <div className="grid gap-6 lg:grid-cols-2">
          <Card>
            <CardHeader><CardTitle>What is normal for them</CardTitle></CardHeader>
            <CardContent className="space-y-4 text-sm">
              <table className="w-full">
                <caption className="sr-only">Typical amount per channel</caption>
                <thead className="border-b text-left text-xs text-muted-foreground"><tr><th scope="col" className="py-1">Channel</th><th scope="col" className="text-right">Transactions</th><th scope="col" className="text-right">Typical</th><th scope="col" className="text-right">Usual range</th></tr></thead>
                <tbody>
                  {Object.keys(p.typical_amount).map((ch) => (
                    <tr key={ch} className="border-b last:border-0">
                      <td className="py-1.5">{ch}</td><td className="text-right tabular-nums">{p.channels[ch] ?? 0}</td>
                      <td className="text-right tabular-nums">{inr(p.typical_amount[ch])}</td>
                      <td className="text-right tabular-nums">{inr(p.usual_range[ch][0])} – {inr(p.usual_range[ch][1])}</td>
                    </tr>
                  ))}
                </tbody>
              </table>
              <p className="text-muted-foreground">
                Mostly in {Object.entries(p.cities).sort((a, b) => b[1] - a[1]).slice(0, 2).map(([k]) => k).join(" and ") || "—"} · {p.known_payees} regular payees · {p.known_merchants} regular merchants · biggest payment {inr(p.max_amount)}
              </p>
            </CardContent>
          </Card>
          <Card>
            <CardHeader><CardTitle>When they are usually active</CardTitle></CardHeader>
            <CardContent><HoursChart data={hoursData(p)} /></CardContent>
          </Card>
          <Card className="lg:col-span-2">
            <CardHeader><CardTitle>Devices and IP addresses</CardTitle></CardHeader>
            <CardContent className="overflow-x-auto">
              <table className="w-full text-sm">
                <caption className="sr-only">Devices and IP addresses used by this customer</caption>
                <thead className="border-b text-left text-xs text-muted-foreground"><tr><th scope="col" className="py-1">Kind</th><th scope="col">Id</th><th scope="col">First seen</th><th scope="col" className="text-right">Accounts using it</th><th scope="col">Flag</th></tr></thead>
                <tbody>
                  {[...p.devices.map((d) => ({ kind: "Device", id: d.device_id, ...d })), ...p.ips.map((i) => ({ kind: "IP address", id: i.ip_address, ...i }))].map((e) => (
                    <tr key={e.kind + e.id} className="border-b last:border-0">
                      <td className="py-1.5">{e.kind}</td><td className="font-mono text-xs">{e.id}</td><td>{dateOnly(e.first_seen)}</td>
                      <td className="text-right tabular-nums">{e.linked_accounts}</td>
                      <td>{e.flagged ? <span className="font-medium text-red-700">Linked to fraud</span> : "—"}</td>
                    </tr>
                  ))}
                </tbody>
              </table>
            </CardContent>
          </Card>
        </div>
      )}

      <Card>
        <CardHeader><CardTitle>Cases</CardTitle></CardHeader>
        <CardContent>
          {cases.items.length === 0 ? <p className="text-sm text-muted-foreground">No cases for this customer.</p> : (
            <ul className="space-y-2 text-sm">
              {cases.items.map((k) => (
                <li key={k.case_id} className="flex flex-wrap items-center gap-2">
                  <Link href={`/cases/${k.case_id}`} className="font-medium text-primary underline-offset-4 hover:underline">Case #{k.case_id}</Link>
                  <StatusBadge status={k.status} /><RiskBadge score={k.priority} />
                  <span className="text-muted-foreground">{k.n_alerts} alerts · {dateTime(k.last_alert_ts)}</span>
                </li>
              ))}
            </ul>
          )}
        </CardContent>
      </Card>

      <Card className="overflow-x-auto p-0">
        <table className="w-full text-sm">
          <caption className="p-4 text-left font-medium">Recent transactions</caption>
          <thead className="border-y text-left text-xs text-muted-foreground"><tr><th scope="col" className="p-3">When</th><th scope="col" className="p-3">Channel</th><th scope="col" className="p-3 text-right">Amount</th><th scope="col" className="p-3">Where</th><th scope="col" className="p-3">Risk</th></tr></thead>
          <tbody>
            {txns.items.map((t) => (
              <tr key={t.txn_id} className="border-b last:border-0">
                <td className="p-3 whitespace-nowrap">{dateTime(t.ts)}</td><td className="p-3">{t.channel}</td>
                <td className="p-3 text-right tabular-nums">{inr(t.amount)}</td><td className="p-3">{t.city ?? "—"}</td>
                <td className="p-3">{t.score ? <RiskBadge score={t.score.risk_score} /> : "—"}</td>
              </tr>
            ))}
          </tbody>
        </table>
      </Card>

      <Card>
        <CardHeader><CardTitle>Network</CardTitle></CardHeader>
        <CardContent><NetworkGraph graph={graph} height={380} /></CardContent>
      </Card>
    </div>
  );
}

function Tile({ label, value }: { label: string; value: string }) {
  return (
    <Card>
      <CardHeader><CardTitle className="text-sm font-normal text-muted-foreground">{label}</CardTitle></CardHeader>
      <CardContent className="text-xl font-semibold">{value}</CardContent>
    </Card>
  );
}
