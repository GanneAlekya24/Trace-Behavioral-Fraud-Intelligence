import type { Metadata } from "next";
import Link from "next/link";
import { Search } from "lucide-react";
import { NetworkGraph } from "@/components/network-graph";
import { Button } from "@/components/ui/button";
import { Card, CardContent, CardHeader, CardTitle } from "@/components/ui/card";
import { Input } from "@/components/ui/input";
import { Label } from "@/components/ui/label";
import { apiGet } from "@/lib/api";
import { entityName } from "@/lib/format";
import type { CasePage, Graph } from "@/lib/types";
import { cn } from "@/lib/utils";

export const metadata: Metadata = { title: "Network explorer" };

export default async function NetworkPage({ searchParams }: { searchParams: Promise<{ customer?: string }> }) {
  const asked = (await searchParams).customer?.trim().toUpperCase();
  const top = await apiGet<CasePage>("/api/cases?limit=6");
  const customer = asked || top.items[0]?.customer_id; // nothing searched yet: start with the top case
  const graph = customer ? await apiGet<Graph>(`/api/network/customers/${encodeURIComponent(customer)}`) : null;
  const name = top.items.find((c) => c.customer_id === customer)?.customer_name;
  const risky = graph?.nodes.filter((n) => n.confirmed_fraud || n.alerts > 0 || (n.hops_to_fraud !== null && n.hops_to_fraud <= 2)) ?? [];
  return (
    <div className="mx-auto max-w-6xl space-y-6">
      <header className="space-y-1">
        <h1 className="text-3xl font-semibold">Network explorer</h1>
        <p className="text-sm text-muted-foreground">See who shares devices, IP addresses and payees with a customer. Point at a dot to see its links. Click any dot to see every account linked to it.</p>
      </header>
      <form action="/network" className="flex max-w-md items-end gap-2">
        <div className="flex-1 space-y-1.5">
          <Label htmlFor="customer">Customer id</Label>
          <Input id="customer" name="customer" key={asked} defaultValue={asked} placeholder="e.g. C000123" autoComplete="off" required />
        </div>
        <Button type="submit"><Search aria-hidden="true" /> Show network</Button>
      </form>
      {top.items.length > 0 && (
        <nav aria-label="High-priority customers" className="flex flex-wrap items-center gap-2 text-sm">
          <span className="text-muted-foreground">From your top cases:</span>
          {[...new Map(top.items.map((c) => [c.customer_id, c])).values()].map((c) => (
            <Link key={c.customer_id} href={`/network?customer=${c.customer_id}`} aria-current={c.customer_id === customer ? "page" : undefined}
              className={cn("rounded-full border px-3 py-1", c.customer_id === customer ? "border-primary bg-primary text-primary-foreground" : "bg-card hover:bg-muted")}>
              {c.customer_name ?? c.customer_id}
            </Link>
          ))}
        </nav>
      )}
      {graph && (
        <Card>
          <CardHeader><CardTitle>{name ? `${name}, ` : ""}{customer}: {graph.nodes.length - 1} linked accounts, devices and IP addresses</CardTitle></CardHeader>
          <CardContent className="space-y-4">
            <NetworkGraph graph={graph} height={600} />
            <table className="w-full text-sm">
              <caption className="mb-2 text-left text-sm text-muted-foreground">Accounts, devices and IP addresses with alerts or a link to confirmed fraud</caption>
              <thead className="border-b text-left text-xs text-muted-foreground"><tr><th scope="col" className="py-2">Type</th><th scope="col">Id</th><th scope="col">Why it stands out</th></tr></thead>
              <tbody>
                {risky.length === 0 && <tr><td colSpan={3} className="py-3 text-muted-foreground">Nothing stands out around this customer.</td></tr>}
                {risky.map((n) => (
                  <tr key={n.id} className="border-b last:border-0">
                    <td className="py-2">{entityName(n.type)}</td>
                    <td className="font-mono text-xs">{n.customer_id ? <Link href={`/customers/${n.customer_id}`} className="text-primary underline-offset-4 hover:underline">{n.label}</Link> : n.label}</td>
                    <td>{[n.confirmed_fraud && "Confirmed fraud", n.hops_to_fraud !== null && !n.confirmed_fraud && `${n.hops_to_fraud} link${n.hops_to_fraud === 1 ? "" : "s"} from fraud`, n.alerts > 0 && `${n.alerts} alert${n.alerts === 1 ? "" : "s"}`].filter(Boolean).join(", ")}</td>
                  </tr>
                ))}
              </tbody>
            </table>
          </CardContent>
        </Card>
      )}
    </div>
  );
}
