"use client";

import { ArrowDownLeft, ArrowUpRight, Globe, Landmark, Network, Smartphone, User, X } from "lucide-react";
import Link from "next/link";
import { useEffect, useRef, useState } from "react";
import { Button } from "@/components/ui/button";
import { dateOnly, entityName, inr } from "@/lib/format";
import type { EntityLinks, LinkedAccount } from "@/lib/types";
import { cn } from "@/lib/utils";

export type Picked = { type: "account" | "device" | "ip"; id: string };

const ICON = { account: Landmark, device: Smartphone, ip: Globe };

/** Side panel for one dot of the network graph: everyone linked to that account, device or IP address. */
export function EntityPanel({ picked, onClose }: { picked: Picked; onClose: () => void }) {
  const dialog = useRef<HTMLDialogElement>(null);
  const [data, setData] = useState<EntityLinks | null>(null);
  const [error, setError] = useState("");

  useEffect(() => {
    dialog.current?.showModal();
    const ask = new AbortController();
    fetch(`/network/entity?${new URLSearchParams({ type: picked.type, id: picked.id })}`, { signal: ask.signal })
      .then(async (r) => (r.ok ? setData(await r.json()) : setError("Could not load the links for this dot.")))
      .catch((e) => e.name !== "AbortError" && setError("Could not reach TRACE. Try again."));
    return () => ask.abort();
  }, [picked]);

  const Icon = ICON[picked.type];
  const owner = data?.accounts.find((a) => a.relation === "owner");
  const others = data?.accounts.filter((a) => a.relation !== "owner") ?? [];
  return (
    <dialog
      ref={dialog}
      aria-labelledby="entity-title"
      onClose={onClose}
      onClick={(e) => (e.target === dialog.current || (e.target as HTMLElement).closest("a")) && dialog.current?.close()}
      className="fixed inset-y-0 right-0 left-auto m-0 h-dvh max-h-none w-full max-w-md overflow-y-auto bg-card p-0 text-card-foreground shadow-2xl backdrop:bg-black/40 open:animate-in open:slide-in-from-right"
    >
      <div className="space-y-5 p-6">
        <header className="flex items-start gap-3">
          <span className={cn("rounded-xl p-3", data?.confirmed_fraud ? "bg-red-100 text-red-700" : "bg-muted text-foreground")}><Icon className="size-5" aria-hidden="true" /></span>
          <div className="min-w-0 flex-1">
            <p className="text-sm text-muted-foreground">{entityName(picked.type)}</p>
            <h2 id="entity-title" className="font-mono text-lg font-semibold break-all">{picked.id}</h2>
          </div>
          <Button type="button" variant="ghost" size="icon" aria-label="Close" onClick={() => dialog.current?.close()}><X /></Button>
        </header>

        {error && <p role="alert" className="text-sm text-destructive">{error}</p>}
        {!data && !error && <p role="status" className="animate-pulse text-sm text-muted-foreground">Finding everyone linked to this {entityName(picked.type).toLowerCase()}…</p>}

        {data && (
          <>
            <FraudLink data={data} />

            <dl className="grid grid-cols-2 gap-3 text-sm">
              <div className="rounded-lg border p-3">
                <dt className="text-muted-foreground">{picked.type === "account" ? "Money links" : "Accounts that used it"}</dt>
                <dd className="text-2xl font-semibold tabular-nums">{picked.type === "account" ? data.total - (owner ? 1 : 0) : data.total}</dd>
              </div>
              {data.community_accounts !== null && (
                <div className="rounded-lg border p-3">
                  <dt className="text-muted-foreground">Its wider group</dt>
                  <dd className="text-2xl font-semibold tabular-nums">{data.community_accounts}</dd>
                  <dd className={cn("text-xs", data.community_confirmed ? "font-medium text-red-700" : "text-muted-foreground")}>
                    accounts, {data.community_confirmed} confirmed fraud
                  </dd>
                </div>
              )}
            </dl>
            {picked.type !== "account" && data.total > 1 && (
              <p className="rounded-lg bg-amber-50 p-3 text-sm text-amber-900">
                {data.total} different accounts used this {entityName(picked.type).toLowerCase()}. Honest customers rarely share one, so look at them together.
              </p>
            )}

            {owner && (
              <section className="space-y-2">
                <h3 className="font-semibold">Owner</h3>
                <AccountRow a={owner} />
              </section>
            )}

            <section className="space-y-2">
              <h3 className="font-semibold">{picked.type === "account" ? "Sent money to, or received from" : "Used by"}</h3>
              {others.length === 0 ? <p className="text-sm text-muted-foreground">No one else.</p> : (
                <ul className="space-y-2">{others.map((a) => <li key={a.relation + a.account_id}><AccountRow a={a} /></li>)}</ul>
              )}
              {data.total > data.accounts.length && <p className="text-xs text-muted-foreground">Showing the {data.accounts.length} most active of {data.total}.</p>}
            </section>
          </>
        )}
      </div>
    </dialog>
  );
}

function FraudLink({ data }: { data: EntityLinks }) {
  if (data.confirmed_fraud) return <p className="rounded-lg bg-red-600 p-3 text-sm font-medium text-white">Confirmed fraud. This {entityName(data.entity_type).toLowerCase()} was used in fraud the bank already knows about.</p>;
  if (data.hops_to_fraud !== null) return <p className="rounded-lg bg-orange-100 p-3 text-sm font-medium text-orange-900">{data.hops_to_fraud} link{data.hops_to_fraud === 1 ? "" : "s"} away from confirmed fraud.</p>;
  return <p className="rounded-lg bg-muted p-3 text-sm text-muted-foreground">No link to known fraud within two steps.</p>;
}

function AccountRow({ a }: { a: LinkedAccount }) {
  const what =
    a.relation === "used" ? `${a.txns} payment${a.txns === 1 ? "" : "s"} from it`
    : a.relation === "paid" ? `Received ${a.amount !== null ? inr(a.amount) : "money"} in ${a.txns} payment${a.txns === 1 ? "" : "s"}`
    : a.relation === "paid_by" ? `Sent ${a.amount !== null ? inr(a.amount) : "money"} in ${a.txns} payment${a.txns === 1 ? "" : "s"}`
    : null;
  const Arrow = a.relation === "paid" ? ArrowUpRight : a.relation === "paid_by" ? ArrowDownLeft : User;
  return (
    <div className={cn("rounded-lg border p-3 text-sm", a.confirmed_fraud && "border-red-300 bg-red-50/60")}>
      <div className="flex items-start gap-2">
        <Arrow className="mt-0.5 size-4 shrink-0 text-muted-foreground" aria-hidden="true" />
        <div className="min-w-0 flex-1">
          <p className="font-medium">{a.customer_name ?? (a.customer_id ? a.customer_id : "Account at another bank")}</p>
          <p className="font-mono text-xs text-muted-foreground">{a.account_id}{a.city ? <span className="font-sans"> · {a.city}</span> : null}</p>
        </div>
        <div className="flex flex-col items-end gap-1">
          {a.confirmed_fraud && <span className="rounded-full bg-red-600 px-2 py-0.5 text-xs font-medium text-white">Fraud</span>}
          {a.alerts > 0 && <span className="rounded-full bg-orange-100 px-2 py-0.5 text-xs font-medium text-orange-800">{a.alerts} alert{a.alerts === 1 ? "" : "s"}</span>}
        </div>
      </div>
      {(what || a.first_ts) && (
        <p className="mt-1.5 pl-6 text-xs text-muted-foreground">
          {what}{a.first_ts && a.last_ts ? ` · ${dateOnly(a.first_ts)}${a.first_ts.slice(0, 10) !== a.last_ts.slice(0, 10) ? ` to ${dateOnly(a.last_ts)}` : ""}` : ""}
        </p>
      )}
      {a.customer_id && (
        <div className="mt-2 flex gap-2 pl-6">
          <Link href={`/customers/${a.customer_id}`} className="inline-flex items-center gap-1 rounded-md border px-2 py-1 text-xs font-medium hover:bg-muted"><User className="size-3" aria-hidden="true" /> Customer</Link>
          <Link href={`/network?customer=${a.customer_id}`} className="inline-flex items-center gap-1 rounded-md border px-2 py-1 text-xs font-medium hover:bg-muted"><Network className="size-3" aria-hidden="true" /> Their network</Link>
        </div>
      )}
    </div>
  );
}
