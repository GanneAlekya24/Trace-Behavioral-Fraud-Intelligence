"use client";

import { BellRing, X } from "lucide-react";
import Link from "next/link";
import { useRouter } from "next/navigation";
import { useEffect, useRef, useState } from "react";
import { RiskBadge } from "@/components/badges";
import { inr } from "@/lib/format";
import type { CaseSummary, NewCases } from "@/lib/types";

const EVERY = 5000; // milliseconds

/** Tells the investigator when TRACE opens a new case, on whichever page they are. */
export function NewCaseAlert() {
  const [cases, setCases] = useState<CaseSummary[]>([]);
  const last = useRef<number | null>(null);
  const router = useRouter();

  useEffect(() => {
    let stopped = false;
    const check = async () => {
      if (document.hidden && last.current !== null) return;
      const res = await fetch(`/cases/latest${last.current === null ? "" : `?after=${last.current}`}`).catch(() => null);
      const found: NewCases | null = res?.ok ? await res.json().catch(() => null) : null;
      if (stopped || !found) return;
      last.current = found.last_id;
      if (found.items.length > 0) {
        setCases((old) => [...found.items, ...old].slice(0, 3));
        router.refresh(); // update the lists and numbers on the page as well
      }
    };
    check();
    const timer = setInterval(check, EVERY);
    return () => {
      stopped = true;
      clearInterval(timer);
    };
  }, [router]);

  const close = (id: number) => setCases((old) => old.filter((c) => c.case_id !== id));
  return (
    <div role="status" aria-live="polite" className="fixed right-4 bottom-4 z-50 w-80 max-w-[calc(100vw-2rem)] space-y-3 print:hidden">
      {cases.map((c) => (
        <div key={c.case_id} className="flex gap-3 rounded-xl bg-sidebar p-4 text-sm text-sidebar-foreground shadow-xl motion-safe:animate-in motion-safe:slide-in-from-right-8">
          <BellRing className="mt-0.5 size-5 shrink-0 text-brand-lime" aria-hidden="true" />
          <div className="min-w-0 flex-1 space-y-1">
            <p className="flex flex-wrap items-center gap-2 font-medium">New case <RiskBadge score={c.priority} /></p>
            <p className="text-sidebar-foreground/80">{c.customer_name ?? c.customer_id}, {inr(c.total_amount)}</p>
            <Link href={`/cases/${c.case_id}`} onClick={() => close(c.case_id)} className="inline-block font-medium text-brand-teal underline-offset-4 hover:underline">Open case #{c.case_id}</Link>
          </div>
          <button type="button" onClick={() => close(c.case_id)} aria-label="Close" className="self-start rounded p-1 outline-none hover:bg-sidebar-accent focus-visible:ring-2 focus-visible:ring-sidebar-ring"><X className="size-4" aria-hidden="true" /></button>
        </div>
      ))}
    </div>
  );
}
