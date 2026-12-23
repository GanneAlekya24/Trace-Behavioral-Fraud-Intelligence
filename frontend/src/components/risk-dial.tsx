import { BAND_COLOR, bandOf, titleCase } from "@/lib/format";
import { cn } from "@/lib/utils";

/** Risk score from 0 to 100 as a dial. Used on the dark case header. */
export function RiskDial({ score, className }: { score: number; className?: string }) {
  const band = bandOf(score);
  const arc = "M 16 84 A 48 48 0 1 1 84 84"; // three quarters of a circle
  return (
    <div className={cn("relative size-36 shrink-0", className)} role="img" aria-label={`Risk ${Math.round(score)} out of 100, ${band}`}>
      <svg viewBox="-4 -4 108 108" className="size-full" aria-hidden="true">
        <path d={arc} pathLength={100} fill="none" stroke="#1f3d58" strokeWidth="8" strokeLinecap="round" />
        <path d={arc} pathLength={100} fill="none" stroke={BAND_COLOR[band]} strokeWidth="8" strokeLinecap="round" strokeDasharray={`${score} 100`} />
      </svg>
      <div className="absolute inset-0 flex flex-col items-center justify-center" aria-hidden="true">
        <span className="text-4xl leading-none font-semibold">{Math.round(score)}</span>
        <span className="mt-1 text-sm text-sidebar-foreground/75">{titleCase(band)}</span>
      </div>
    </div>
  );
}
