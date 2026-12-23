"use client";

import { Activity, Brain, Network, X } from "lucide-react";
import { useRef } from "react";
import { RiskBadge } from "@/components/badges";
import { Button } from "@/components/ui/button";
import { BAND_COLOR, bandOf, dateTime, inr, tidy, titleCase } from "@/lib/format";
import type { Txn } from "@/lib/types";

export type Weights = { behavior: number; graph: number; model: number };

// Training tunes the real weights for each model version; these are only used if they can't be read.
const FALLBACK: Weights = { behavior: 0.15, graph: 0.15, model: 0.7 };

const PARTS = [
  { key: "behavior_score", w: "behavior", label: "Unusual behaviour", help: "How rare this payment is compared with normal activity", icon: Activity },
  { key: "graph_score", w: "graph", label: "Network links", help: "Touches confirmed fraud or devices shared by many accounts", icon: Network },
  { key: "model_score", w: "model", label: "Looks like past fraud", help: "How closely it matches fraud confirmed before", icon: Brain },
] as const;

/** "Explain" button for one alerted payment. Opens a side panel showing why it scored what it did. */
export function PaymentExplainer({ txn, weights }: { txn: Txn; weights?: Weights | null }) {
  const dialog = useRef<HTMLDialogElement>(null);
  const s = txn.score;
  if (!s) return null;

  const wt = weights ?? FALLBACK;
  const blend = PARTS.reduce((sum, p) => sum + wt[p.w] * s[p.key], 0) || 1;
  const reasons = [...s.reasons].sort((a, b) => b.impact - a.impact);
  const maxImpact = Math.max(...reasons.map((r) => r.impact), 0.001);
  const details: [string, string | null][] = [
    ["Payment id", txn.txn_id],
    ["Channel", txn.channel + (txn.status === "declined" ? " (declined)" : "")],
    [txn.merchant_category ? "Merchant" : "Paid to", txn.merchant_category ? titleCase(txn.merchant_category) : txn.recipient_account],
    ["Device", txn.device_id],
    ["IP address", txn.ip_address],
    ["Place", [txn.city, txn.country].filter(Boolean).join(", ") || null],
  ];

  return (
    <>
      <Button type="button" variant="outline" size="sm" onClick={() => dialog.current?.showModal()} className="print:hidden">
        Why?
      </Button>
      <dialog
        ref={dialog}
        aria-labelledby={`explain-${txn.txn_id}`}
        onClick={(e) => e.target === dialog.current && dialog.current?.close()}
        className="fixed inset-y-0 right-0 left-auto m-0 h-dvh max-h-none w-full max-w-md overflow-y-auto bg-card p-0 text-card-foreground shadow-2xl backdrop:bg-black/40 open:animate-in open:slide-in-from-right"
      >
        <div className="space-y-6 p-6">
          <header className="flex items-start justify-between gap-4">
            <div className="space-y-1">
              <p className="text-sm text-muted-foreground">{dateTime(txn.ts)}</p>
              <h2 id={`explain-${txn.txn_id}`} className="text-2xl font-semibold">{inr(txn.amount)} · {txn.channel}</h2>
            </div>
            <Button type="button" variant="ghost" size="icon" aria-label="Close" onClick={() => dialog.current?.close()}><X /></Button>
          </header>

          <section className="flex items-center gap-4 rounded-xl bg-muted p-4">
            <span className="text-5xl font-bold tabular-nums" style={{ color: BAND_COLOR[bandOf(s.risk_score)] }}>{Math.round(s.risk_score)}</span>
            <div className="space-y-1 text-sm">
              <RiskBadge score={s.risk_score} />
              <p className="text-muted-foreground">Risk score out of 100. TRACE raises an alert at 60.</p>
            </div>
          </section>

          <section aria-labelledby={`parts-${txn.txn_id}`} className="space-y-3">
            <h3 id={`parts-${txn.txn_id}`} className="font-semibold">How the score was built</h3>
            <p className="text-sm text-muted-foreground">Three checks, each scored 0–100, blended together.</p>
            {PARTS.map(({ key, w, label, help, icon: Icon }) => {
              const value = s[key];
              const weight = wt[w];
              const share = (weight * value) / blend;
              return (
                <div key={key} className="space-y-1">
                  <div className="flex items-center gap-2 text-sm">
                    <Icon className="size-4 text-muted-foreground" aria-hidden="true" />
                    <span className="font-medium">{label}</span>
                    <span className="ml-auto tabular-nums">{Math.round(value)}/100</span>
                  </div>
                  <div className="h-2 overflow-hidden rounded-full bg-muted" role="meter" aria-label={label} aria-valuemin={0} aria-valuemax={100} aria-valuenow={Math.round(value)}>
                    <div className="h-full rounded-full" style={{ width: `${Math.min(100, value)}%`, background: BAND_COLOR[bandOf(value)] }} />
                  </div>
                  <p className="text-xs text-muted-foreground">{help}. Counts {Math.round(weight * 100)}% · gave {Math.round(share * 100)}% of this score.</p>
                </div>
              );
            })}
          </section>

          <section aria-labelledby={`why-${txn.txn_id}`} className="space-y-3">
            <h3 id={`why-${txn.txn_id}`} className="font-semibold">What pushed the score up</h3>
            {reasons.length === 0 ? (
              <p className="text-sm text-muted-foreground">No single reason stood out. The combined pattern raised the score.</p>
            ) : (
              <ol className="space-y-3">
                {reasons.map((r) => (
                  <li key={r.code + r.text} className="space-y-1">
                    <div className="flex items-start gap-2 text-sm">
                      <span className="flex-1">{tidy(r.text)}</span>
                      <span className={r.source === "network" ? "rounded bg-violet-100 px-1.5 text-xs text-violet-800" : "rounded bg-sky-100 px-1.5 text-xs text-sky-800"}>
                        {r.source === "network" ? "Network" : "Pattern"}
                      </span>
                    </div>
                    <div className="h-1.5 rounded-full bg-muted">
                      <div className="h-full rounded-full bg-red-500" style={{ width: `${Math.max(4, (Math.max(0, r.impact) / maxImpact) * 100)}%` }} />
                    </div>
                  </li>
                ))}
              </ol>
            )}
            <p className="text-xs text-muted-foreground">Longer bar = bigger effect on the model&apos;s score (SHAP values).</p>
          </section>

          <section aria-labelledby={`det-${txn.txn_id}`} className="space-y-2">
            <h3 id={`det-${txn.txn_id}`} className="font-semibold">Payment details</h3>
            <dl className="grid grid-cols-[auto_1fr] gap-x-4 gap-y-1 text-sm">
              {details.filter(([, v]) => v).map(([k, v]) => (
                <div key={k} className="contents"><dt className="text-muted-foreground">{k}</dt><dd className="font-mono text-xs leading-5 break-all">{v}</dd></div>
              ))}
            </dl>
            <p className="text-sm">
              <span className="font-medium">Legacy rules: </span>
              {txn.rule_hits.length ? txn.rule_hits.join(", ") : <span className="text-muted-foreground">none fired. Only TRACE caught this.</span>}
            </p>
          </section>

          <p className="text-xs text-muted-foreground">Model {s.model_version}. TRACE advises; you decide.</p>
        </div>
      </dialog>
    </>
  );
}
