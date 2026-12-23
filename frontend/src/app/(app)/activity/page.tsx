import type { Metadata } from "next";
import { Bot, CheckCircle2, FlaskConical, ArrowUpCircle, RefreshCw, Settings, Sparkles, Trash2, XCircle, CircleDot, type LucideIcon } from "lucide-react";
import Link from "next/link";
import { notFound } from "next/navigation";
import { Card } from "@/components/ui/card";
import { apiGet, requireUser } from "@/lib/api";
import { dateTime, titleCase } from "@/lib/format";
import { ROLE_LABEL, type AuditPage, type AuditRow } from "@/lib/types";
import { cn } from "@/lib/utils";

export const metadata: Metadata = { title: "Activity log" };

const PER_PAGE = 50;
const FILTERS = [["", "Everything"], ["case.confirm", "Confirmed"], ["case.dismiss", "Dismissed"], ["case.escalate", "Escalated"], ["case.report", "AI reports"], ["pattern", "Patterns"], ["settings.", "Settings"], ["model.", "Retraining"], ["demo.", "Demo attacks"]] as const;

const LOOK: Record<string, { icon: LucideIcon; tone: string }> = {
  "case.confirm": { icon: CheckCircle2, tone: "bg-red-100 text-red-700" },
  "case.dismiss": { icon: XCircle, tone: "bg-slate-100 text-slate-700" },
  "case.escalate": { icon: ArrowUpCircle, tone: "bg-amber-100 text-amber-800" },
  "case.report": { icon: Bot, tone: "bg-violet-100 text-violet-700" },
  "cases.rebuild": { icon: RefreshCw, tone: "bg-sky-100 text-sky-700" },
  "demo.send": { icon: FlaskConical, tone: "bg-orange-100 text-orange-700" },
  "demo.remove": { icon: Trash2, tone: "bg-slate-100 text-slate-700" },
  "pattern.approve": { icon: Sparkles, tone: "bg-emerald-100 text-emerald-700" },
  "pattern.reject": { icon: XCircle, tone: "bg-slate-100 text-slate-700" },
  "patterns.discover": { icon: Sparkles, tone: "bg-violet-100 text-violet-700" },
  "settings.update": { icon: Settings, tone: "bg-sky-100 text-sky-700" },
  "model.retrain": { icon: RefreshCw, tone: "bg-amber-100 text-amber-800" },
};

/** One line in plain words, with a link to what it was about. */
function describe(r: AuditRow): { text: string; href?: string; extra?: string } {
  const d = r.details;
  const kase = r.object_type === "case" ? `case #${r.object_id}` : "";
  const href = r.object_type === "case" ? `/cases/${r.object_id}` : r.object_type === "customer" ? `/customers/${r.object_id}` : undefined;
  switch (r.action) {
    case "case.confirm": return { text: `confirmed ${kase} as fraud`, href, extra: d.note ? `“${d.note}”` : undefined };
    case "case.dismiss": return { text: `dismissed ${kase}`, href, extra: d.note ? `“${d.note}”` : undefined };
    case "case.escalate": return { text: `escalated ${kase} to a senior investigator`, href, extra: d.note ? `“${d.note}”` : undefined };
    case "case.report": return { text: `asked the AI about ${kase}`, href, extra: d.recommendation ? `It suggested: ${titleCase(String(d.recommendation))}` : undefined };
    case "cases.rebuild": return { text: "rebuilt the case list from new alerts" };
    case "demo.send": return { text: `sent a demo ${titleCase(String(d.kind ?? "attack")).toLowerCase()} for customer ${r.object_id}`, href, extra: d.payments ? `${d.payments} payment${d.payments === 1 ? "" : "s"}` : undefined };
    case "demo.remove": return { text: "removed all demo payments" };
    case "pattern.approve": return { text: `approved emerging pattern #${r.object_id} as a new signal`, href: `/patterns/${r.object_id}`, extra: d.note ? `“${d.note}”` : undefined };
    case "pattern.reject": return { text: `rejected emerging pattern #${r.object_id}`, href: `/patterns/${r.object_id}`, extra: d.note ? `“${d.note}”` : undefined };
    case "patterns.discover": return { text: "looked for new emerging patterns", href: "/patterns", extra: `${d.patterns ?? 0} found among ${d.candidates ?? 0} unexplained payments` };
    case "settings.update": return { text: "changed detection settings", href: "/settings", extra: `Alert at ${d.alert_threshold}, retraining ${d.retrain_schedule === "weekly" ? "weekly" : "on request"}` };
    case "model.retrain": return { text: "asked TRACE to retrain the model", href: "/settings" };
    default: return { text: `${r.action} ${r.object_type ?? ""} ${r.object_id ?? ""}`.trim(), href };
  }
}

export default async function ActivityPage({ searchParams }: { searchParams: Promise<{ action?: string; page?: string }> }) {
  if ((await requireUser()).role !== "admin") notFound(); // the API refuses too; this is just a clearer page
  const sp = await searchParams;
  const action = FILTERS.find(([k]) => k === sp.action)?.[0] ?? "";
  const n = Math.max(1, Math.floor(Number(sp.page)) || 1);
  const log = await apiGet<AuditPage>(`/api/audit?${new URLSearchParams({ action, limit: String(PER_PAGE), offset: String((n - 1) * PER_PAGE) })}`);
  const pages = Math.max(1, Math.ceil(log.total / PER_PAGE));
  const link = (change: { action?: string; page?: number }) => {
    const next = { action, page: 1, ...change };
    const p = new URLSearchParams();
    if (next.action) p.set("action", next.action);
    if (next.page > 1) p.set("page", String(next.page));
    return p.size ? `/activity?${p}` : "/activity";
  };

  return (
    <div className="mx-auto max-w-4xl space-y-6">
      <header className="space-y-1">
        <h1 className="text-3xl font-semibold">Activity log</h1>
        <p className="text-sm text-muted-foreground">Who did what, and when. Entries are only ever added, never changed, so this is a trustworthy record.</p>
      </header>

      <nav aria-label="Filter activity" className="flex flex-wrap gap-2">
        {FILTERS.map(([key, label]) => (
          <Link key={key || "all"} href={link({ action: key })} aria-current={key === action ? "page" : undefined}
            className={cn("rounded-full border px-3 py-1 text-sm", key === action ? "border-primary bg-primary text-primary-foreground" : "hover:bg-muted")}>{label}</Link>
        ))}
      </nav>

      <p className="text-sm text-muted-foreground">{log.total} entr{log.total === 1 ? "y" : "ies"}, newest first.</p>

      <Card className="p-0">
        <ol>
          {log.items.length === 0 && <li className="p-6 text-center text-muted-foreground">Nothing recorded here yet.</li>}
          {log.items.map((r) => {
            const look = LOOK[r.action] ?? { icon: CircleDot, tone: "bg-muted text-foreground" };
            const Icon = look.icon;
            const { text, href, extra } = describe(r);
            return (
              <li key={r.audit_id} className="flex items-start gap-4 border-b px-4 py-3 text-sm last:border-0">
                <span className={cn("mt-0.5 rounded-lg p-2", look.tone)}><Icon className="size-4" aria-hidden="true" /></span>
                <div className="min-w-0 flex-1">
                  <p>
                    <span className="font-medium">{r.who ?? "System"}</span>
                    {r.role && <span className="ml-1.5 rounded bg-muted px-1.5 py-0.5 text-xs text-muted-foreground">{ROLE_LABEL[r.role] ?? r.role}</span>}{" "}
                    {href ? <Link href={href} className="text-primary underline-offset-4 hover:underline">{text}</Link> : text}
                  </p>
                  {extra && <p className="mt-0.5 text-muted-foreground">{extra}</p>}
                </div>
                <time dateTime={`${r.ts}Z`} className="shrink-0 text-xs text-muted-foreground tabular-nums">{dateTime(r.ts)}</time>
              </li>
            );
          })}
        </ol>
      </Card>

      {pages > 1 && (
        <nav aria-label="Pages" className="flex items-center justify-between text-sm">
          {n > 1 ? <Link href={link({ page: n - 1 })} className="font-medium text-primary underline-offset-4 hover:underline">Newer</Link> : <span />}
          <span className="text-muted-foreground">Page {n} of {pages}</span>
          {n < pages ? <Link href={link({ page: n + 1 })} className="font-medium text-primary underline-offset-4 hover:underline">Older</Link> : <span />}
        </nav>
      )}
      <p className="text-xs text-muted-foreground">&quot;System&quot; means a command run from the terminal, such as a demo attack, rather than someone signed in.</p>
    </div>
  );
}
