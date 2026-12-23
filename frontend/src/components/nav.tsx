"use client";

import { Briefcase, GitCompareArrows, LayoutDashboard, Network, Radio, ScrollText, Settings, Sparkles, UserSearch, Users, type LucideIcon } from "lucide-react";
import Link from "next/link";
import { usePathname } from "next/navigation";
import { cn } from "@/lib/utils";
import type { Role } from "@/lib/types";

type Item = { href: string; label: string; icon: LucideIcon; only?: Role; count?: "cases" };

const SECTIONS: { title: string; items: Item[] }[] = [
  {
    title: "Monitor",
    items: [
      { href: "/", label: "Overview", icon: LayoutDashboard },
      { href: "/feed", label: "Live feed", icon: Radio },
      { href: "/rules-gap", label: "Rules gap", icon: GitCompareArrows },
    ],
  },
  {
    title: "Investigate",
    items: [
      { href: "/cases", label: "Cases", icon: Briefcase, count: "cases" },
      { href: "/customers", label: "Customers", icon: UserSearch },
      { href: "/network", label: "Network", icon: Network },
      { href: "/patterns", label: "Patterns", icon: Sparkles },
    ],
  },
  {
    title: "Admin",
    items: [
      { href: "/settings", label: "Settings", icon: Settings, only: "admin" },
      { href: "/activity", label: "Activity log", icon: ScrollText, only: "admin" },
      { href: "/users", label: "Users", icon: Users, only: "admin" },
    ],
  },
];

/** Main menu. `toReview` is the number of open and escalated cases, shown beside Cases. */
export function Nav({ role, toReview, escalated }: { role: Role; toReview: number | null; escalated: number }) {
  const path = usePathname();
  return (
    <nav aria-label="Main" className="flex flex-wrap gap-1 md:flex-col md:flex-nowrap md:gap-3">
      {SECTIONS.map(({ title, items }) => {
        const shown = items.filter((l) => !l.only || l.only === role);
        if (shown.length === 0) return null;
        return (
          <div key={title} className="flex gap-1 md:flex-col">
            <p className="hidden px-3 pb-1 text-[0.65rem] font-semibold tracking-[0.14em] text-sidebar-foreground/45 uppercase md:block">{title}</p>
            {shown.map(({ href, label, icon: Icon, count }) => {
              const active = href === "/" ? path === "/" : path.startsWith(href);
              const n = count === "cases" ? toReview : null;
              return (
                <Link
                  key={href}
                  href={href}
                  aria-current={active ? "page" : undefined}
                  className={cn(
                    "group relative flex items-center gap-3 rounded-lg px-3 py-2 text-sm outline-none transition-all focus-visible:ring-2 focus-visible:ring-sidebar-ring",
                    active
                      ? "bg-gradient-to-r from-brand-teal/20 to-sidebar-accent/40 font-medium text-sidebar-accent-foreground shadow-[inset_0_0_0_1px_rgb(45_212_191/0.25)]"
                      : "text-sidebar-foreground/75 hover:translate-x-0.5 hover:bg-sidebar-accent/60 hover:text-sidebar-foreground",
                  )}
                >
                  {active && <span aria-hidden="true" className="absolute top-1.5 bottom-1.5 left-0 hidden w-1 rounded-r-full bg-brand-lime shadow-[0_0_10px_var(--brand-lime)] md:block" />}
                  <span className={cn("rounded-md p-1 transition-colors", active ? "bg-brand-teal/20 text-brand-lime" : "text-sidebar-foreground/70 group-hover:text-brand-teal")}>
                    <Icon className="size-4" aria-hidden="true" />
                  </span>
                  {label}
                  {n !== null && n > 0 && (
                    <span
                      className={cn("ml-auto rounded-full px-2 py-0.5 text-xs font-semibold tabular-nums", escalated > 0 ? "bg-red-500/90 text-white" : "bg-brand-teal/25 text-brand-teal")}
                      title={`${n} case${n === 1 ? "" : "s"} to review${escalated ? `, ${escalated} escalated` : ""}`}
                    >
                      {n > 999 ? "999+" : n}
                      <span className="sr-only"> to review</span>
                    </span>
                  )}
                </Link>
              );
            })}
          </div>
        );
      })}
    </nav>
  );
}
