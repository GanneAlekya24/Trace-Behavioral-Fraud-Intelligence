import type { Metadata } from "next";
import { redirect } from "next/navigation";
import { HiddenRing } from "@/components/hidden-ring";
import { Logo } from "@/components/logo";
import { getUser } from "@/lib/api";
import { LoginForm } from "./login-form";

export const metadata: Metadata = { title: "Sign in" };

export default async function LoginPage() {
  // If the API is down, still show the form; signing in then explains the problem.
  if (await getUser().catch(() => null)) redirect("/");
  return (
    <main className="grid flex-1 lg:grid-cols-[3fr_2fr]">
      <section className="hidden flex-col justify-between gap-8 bg-sidebar p-12 text-sidebar-foreground lg:flex">
        <Logo />
        <HiddenRing className="max-h-[52vh] w-full" />
        <div className="max-w-xl space-y-3">
          <h2 className="text-4xl font-semibold leading-tight text-balance">Each payment looks normal. The pattern doesn&apos;t.</h2>
          <p className="text-sidebar-foreground/70">
            TRACE compares every transaction with the customer&apos;s own behaviour and their network. It advises; investigators decide.
          </p>
        </div>
      </section>
      <section className="flex items-center justify-center p-6">
        <div className="w-full max-w-sm space-y-6">
          <div className="lg:hidden">
            <Logo />
          </div>
          <div className="space-y-1">
            <h1 className="text-3xl font-semibold">Sign in</h1>
            <p className="text-muted-foreground">For bank fraud investigators</p>
          </div>
          <LoginForm />
          <p className="text-sm text-muted-foreground">Built by Team TRIMITRA</p>
        </div>
      </section>
    </main>
  );
}
