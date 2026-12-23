"use client";

import { Pause, Play } from "lucide-react";
import { useRouter } from "next/navigation";
import { useEffect, useState } from "react";
import { Button } from "@/components/ui/button";

/** Reloads the page's data every few seconds, with a pause button. Skips while the tab is hidden. */
export function AutoRefresh({ every = 5000 }: { every?: number }) {
  const router = useRouter();
  const [on, setOn] = useState(true);
  useEffect(() => {
    if (!on) return;
    const id = setInterval(() => !document.hidden && router.refresh(), every);
    return () => clearInterval(id);
  }, [on, every, router]);
  return (
    <div className="flex items-center gap-3">
      <span className="flex items-center gap-2 text-sm text-muted-foreground" role="status">
        <span className="relative flex size-2.5">
          {on && <span className="absolute inline-flex size-full animate-ping rounded-full bg-emerald-500 opacity-75 motion-reduce:hidden" />}
          <span className={`relative inline-flex size-2.5 rounded-full ${on ? "bg-emerald-500" : "bg-muted-foreground/50"}`} />
        </span>
        {on ? `Updating every ${every / 1000} seconds` : "Paused"}
      </span>
      <Button type="button" variant="outline" size="sm" onClick={() => setOn((v) => !v)} aria-pressed={!on}>
        {on ? <><Pause aria-hidden="true" /> Pause</> : <><Play aria-hidden="true" /> Resume</>}
      </Button>
    </div>
  );
}
