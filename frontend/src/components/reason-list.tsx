import { ArrowLeftRight, CircleAlert, Globe, IndianRupee, MapPin, Smartphone, Sparkles, Timer, type LucideIcon } from "lucide-react";
import { tidy } from "@/lib/format";

// The first match wins, so the order matters.
const ICONS: [RegExp, LucideIcon][] = [
  [/emerging pattern/i, Sparkles],
  [/internet address|\bIP\b/i, Globe],
  [/recipient|payee|account/i, ArrowLeftRight],
  [/device|phone/i, Smartphone],
  [/₹|amount|income|limit|spend/i, IndianRupee],
  [/city|country|travel|km|abroad|location/i, MapPin],
  [/within|hour|minute|night|time/i, Timer],
];

/** Why TRACE flagged the case, one line per reason. */
export function ReasonList({ reasons }: { reasons: string[] }) {
  if (reasons.length === 0) return <p className="text-muted-foreground">No single reason stood out. The combined pattern raised the score.</p>;
  return (
    <ul className="space-y-3 text-base">
      {reasons.map((r) => {
        const Icon = ICONS.find(([words]) => words.test(r))?.[1] ?? CircleAlert;
        return (
          <li key={r} className="flex items-start gap-3">
            <span className="rounded-lg bg-red-50 p-2 text-red-700"><Icon className="size-4" aria-hidden="true" /></span>
            <span className="pt-1">{tidy(r)}</span>
          </li>
        );
      })}
    </ul>
  );
}
