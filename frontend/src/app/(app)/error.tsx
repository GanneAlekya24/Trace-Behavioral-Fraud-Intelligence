"use client";

import { Button } from "@/components/ui/button";

export default function ErrorPage() {
  return (
    <div role="alert" className="mx-auto max-w-md space-y-4 py-20 text-center">
      <h1 className="text-xl font-semibold">This page couldn&apos;t load</h1>
      <p className="text-sm text-muted-foreground">TRACE didn&apos;t get an answer from its API. Check that it is running, then try again.</p>
      <Button onClick={() => window.location.reload()}>Try again</Button>
    </div>
  );
}
