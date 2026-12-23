import type { Band, CaseStatus, PatternStatus } from "./types";

const inr0 = new Intl.NumberFormat("en-IN", { style: "currency", currency: "INR", maximumFractionDigits: 0 });
const inr2 = new Intl.NumberFormat("en-IN", { style: "currency", currency: "INR", maximumFractionDigits: 2 });
const when = new Intl.DateTimeFormat("en-IN", { dateStyle: "medium", timeStyle: "short", timeZone: "UTC" });
const day = new Intl.DateTimeFormat("en-IN", { dateStyle: "medium", timeZone: "UTC" });

export const inr = (x: number) => (x >= 1000 ? inr0 : inr2).format(x);
/** The API sends simulated clock times with no time zone; we show them exactly as sent. */
export const dateTime = (s: string) => when.format(new Date(`${s}Z`));
export const dateOnly = (s: string) => day.format(new Date(`${s}Z`));
export const pct = (x: number, digits = 1) => `${(x * 100).toFixed(digits)}%`;
/** Older saved reasons say "1 hours ago". */
export const tidy = (s: string) => s.replace(/\b1 (hour|day)s\b/g, "1 $1");
export const titleCase = (s: string) => s.replace(/_/g, " ").replace(/^\w/, (c) => c.toUpperCase());
export const entityName = (type: string) => (type === "ip" ? "IP address" : titleCase(type));

export const BAND_STYLE: Record<Band, string> = {
  critical: "bg-red-600 text-white",
  high: "bg-orange-500 text-white",
  medium: "bg-amber-200 text-amber-950",
  low: "bg-slate-200 text-slate-800",
};
export const STATUS_STYLE: Record<CaseStatus, string> = {
  open: "bg-sky-100 text-sky-900",
  escalated: "bg-amber-100 text-amber-900",
  confirmed: "bg-red-100 text-red-900",
  dismissed: "bg-slate-200 text-slate-700",
};
export const PATTERN_STATUS_STYLE: Record<PatternStatus, string> = {
  pending: "bg-sky-100 text-sky-900",
  approved: "bg-emerald-100 text-emerald-900",
  rejected: "bg-slate-200 text-slate-700",
};
export const bandOf = (score: number): Band => (score >= 85 ? "critical" : score >= 60 ? "high" : score >= 35 ? "medium" : "low");

/** Colours for charts. The number is always shown too, so colour is never the only clue. */
export const BAND_COLOR: Record<Band, string> = { critical: "#dc2626", high: "#f97316", medium: "#f59e0b", low: "#94a3b8" };

/** "1 h 57 min", "3 days" */
export function duration(from: string, to: string): string {
  const min = Math.round((Date.parse(`${to}Z`) - Date.parse(`${from}Z`)) / 60000);
  if (min < 60) return `${Math.max(min, 1)} min`;
  if (min < 48 * 60) return `${Math.floor(min / 60)} h ${min % 60} min`;
  return `${Math.round(min / 1440)} days`;
}
