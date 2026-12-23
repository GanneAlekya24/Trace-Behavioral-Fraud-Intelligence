import type { HourPoint, RatioPoint } from "@/components/behavior-charts";
import { BAND_COLOR, bandOf, inr } from "./format";
import type { Profile, Txn } from "./types";

/** Each alerted transaction as a multiple of what the customer normally spends on that channel. */
export function ratioData(alerts: Txn[], profile: Profile | null): RatioPoint[] {
  if (!profile) return [];
  return alerts.flatMap((t) => {
    const typical = profile.typical_amount[t.channel];
    if (!typical) return [];
    return [{
      label: `${t.ts.slice(11, 16)} ${t.channel}`,
      ratio: Math.round((t.amount / typical) * 10) / 10,
      color: BAND_COLOR[bandOf(t.score?.risk_score ?? 0)],
      detail: `${inr(t.amount)} vs ${inr(typical)}`,
    }];
  });
}

export function hoursData(profile: Profile | null, alerts: Txn[] = []): HourPoint[] {
  if (!profile) return [];
  const total = profile.hours.reduce((a, b) => a + b, 0) || 1;
  const hit = new Set(alerts.map((t) => Number(t.ts.slice(11, 13))));
  return profile.hours.map((n, h) => ({ hour: `${String(h).padStart(2, "0")}h`, share: Math.round((n / total) * 1000) / 10, alert: hit.has(h) }));
}
