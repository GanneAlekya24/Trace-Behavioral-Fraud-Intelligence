import { BAND_STYLE, STATUS_STYLE, bandOf, titleCase } from "@/lib/format";
import { cn } from "@/lib/utils";
import type { CaseStatus } from "@/lib/types";

const base = "inline-flex items-center rounded-full px-2 py-0.5 text-xs font-medium whitespace-nowrap";

export function RiskBadge({ score }: { score: number }) {
  const band = bandOf(score);
  return <span className={cn(base, BAND_STYLE[band])}>{Math.round(score)} · {titleCase(band)}</span>;
}

export function StatusBadge({ status }: { status: CaseStatus }) {
  return <span className={cn(base, STATUS_STYLE[status])}>{titleCase(status)}</span>;
}
