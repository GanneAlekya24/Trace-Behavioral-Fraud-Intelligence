"use client";

import { Printer } from "lucide-react";

/** Opens the browser's print window, where the case can be saved as a PDF. */
export function PrintButton() {
  return (
    <button
      type="button"
      onClick={() => window.print()}
      className="flex items-center gap-2 self-start rounded-lg bg-sidebar-accent px-3 py-2 text-sm font-medium outline-none hover:bg-sidebar-border focus-visible:ring-2 focus-visible:ring-sidebar-ring print:hidden"
    >
      <Printer className="size-4" aria-hidden="true" /> Print or save as PDF
    </button>
  );
}
