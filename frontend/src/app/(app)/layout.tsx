import { LogOut } from "lucide-react";
import { logout } from "@/app/login/actions";
import { Logo } from "@/components/logo";
import { Nav } from "@/components/nav";
import { NewCaseAlert } from "@/components/new-case-alert";
import { apiGet, requireUser } from "@/lib/api";
import { dateOnly } from "@/lib/format";
import { ROLE_LABEL, type CaseStats, type Summary } from "@/lib/types";

const orNull = <T,>(p: Promise<T>) => p.catch(() => null);

export default async function AppLayout({ children }: { children: React.ReactNode }) {
  const user = await requireUser();
  // The sidebar still works if these fail: it just leaves out the counts and status.
  const [stats, summary] = await Promise.all([orNull(apiGet<CaseStats>("/api/cases/stats")), orNull(apiGet<Summary>("/api/summary"))]);
  const initials = user.name.split(/\s+/).map((w) => w[0]).join("").slice(0, 2).toUpperCase();
  return (
    <div className="flex flex-1 flex-col md:flex-row">
      <aside className="relative isolate overflow-x-hidden md:overflow-y-auto print:hidden flex flex-wrap items-center gap-4 bg-sidebar bg-gradient-to-b from-[#0e2a44] via-sidebar to-[#081626] p-4 text-sidebar-foreground md:sticky md:top-0 md:h-screen md:w-64 md:flex-col md:flex-nowrap md:items-stretch md:gap-5 md:border-r md:border-sidebar-border">
        {/* Faint network-dot pattern and glow, purely decorative. */}
        <div aria-hidden="true" className="pointer-events-none absolute inset-0 -z-10 opacity-[0.07] [background-image:radial-gradient(circle,#fff_1px,transparent_1.5px)] [background-size:18px_18px]" />
        <div aria-hidden="true" className="pointer-events-none absolute -top-24 -left-16 -z-10 size-64 rounded-full bg-brand-teal/20 blur-3xl" />
        <div aria-hidden="true" className="pointer-events-none absolute -bottom-24 -right-20 -z-10 hidden size-56 rounded-full bg-brand-lime/10 blur-3xl md:block" />

        <div className="md:px-3 md:pt-2">
          <Logo />
          <p className="hidden pl-[2.125rem] text-xs text-sidebar-foreground/55 md:block">Behavioral fraud intelligence</p>
        </div>

        <Nav role={user.role} toReview={stats ? stats.open + stats.escalated : null} escalated={stats?.escalated ?? 0} />

        {summary && (
          <div className="hidden rounded-xl border border-sidebar-border bg-white/[0.04] p-3 text-xs backdrop-blur md:mt-auto md:block [@media(max-height:820px)]:md:hidden">
            <p className="flex items-center gap-2 font-medium text-sidebar-foreground">
              <span className="relative flex size-2">
                <span className="absolute inline-flex size-full animate-ping rounded-full bg-emerald-400 opacity-75" />
                <span className="relative inline-flex size-2 rounded-full bg-emerald-400" />
              </span>
              Monitoring live
            </p>
            <dl className="mt-2 grid grid-cols-[auto_1fr] gap-x-3 gap-y-0.5 text-sidebar-foreground/60">
              <dt>Alerts, 7 days</dt><dd className="text-right font-medium text-sidebar-foreground tabular-nums">{summary.alerts_last_7_days.toLocaleString("en-IN")}</dd>
              {summary.data_until && <><dt>Data up to</dt><dd className="text-right text-sidebar-foreground/80">{dateOnly(summary.data_until)}</dd></>}
              {summary.model_version && <><dt>Model</dt><dd className="truncate text-right font-mono text-sidebar-foreground/80" title={summary.model_version}>{summary.model_version}</dd></>}
            </dl>
          </div>
        )}

        <div className={`ml-auto flex items-center gap-3 md:sticky md:bottom-0 md:ml-0 md:rounded-xl md:border md:border-sidebar-border md:bg-[#0b1f33] md:p-2.5 md:shadow-lg ${summary ? "[@media(max-height:820px)]:md:mt-auto" : "md:mt-auto"}`}>
          <span aria-hidden="true" className="flex size-9 shrink-0 items-center justify-center rounded-full bg-gradient-to-br from-brand-teal to-brand-lime text-sm font-bold text-sidebar">
            {initials}
          </span>
          <div className="min-w-0 flex-1 text-sm">
            <p className="truncate font-medium">{user.name}</p>
            <p className="truncate text-xs text-brand-teal/90">{ROLE_LABEL[user.role]}</p>
          </div>
          <form action={logout}>
            <button
              type="submit"
              title="Sign out"
              className="flex items-center gap-1.5 rounded-lg px-2 py-1.5 text-xs font-medium text-sidebar-foreground/80 outline-none transition-colors hover:bg-red-500/15 hover:text-red-300 focus-visible:ring-2 focus-visible:ring-sidebar-ring"
            >
              <LogOut className="size-4" aria-hidden="true" />
              Sign out
            </button>
          </form>
        </div>
      </aside>
      <main className="min-w-0 flex-1 p-6 md:p-10 print:p-0">{children}</main>
      <NewCaseAlert />
    </div>
  );
}
