import "server-only";
import { cookies } from "next/headers";
import { notFound, redirect } from "next/navigation";
import { cache } from "react";
import type { User } from "./types";

export const API_URL = process.env.API_URL ?? "http://127.0.0.1:8000";
export const SESSION_COOKIE = "trace_session";

/** Calls the TRACE API as the signed-in user. The token stays on the server; browser code never sees it. */
async function request(path: string): Promise<Response> {
  const token = (await cookies()).get(SESSION_COOKIE)?.value;
  return fetch(`${API_URL}${path}`, {
    headers: token ? { Authorization: `Bearer ${token}` } : {},
    cache: "no-store",
  });
}

export async function apiGet<T>(path: string): Promise<T> {
  const res = await request(path);
  if (res.status === 401) redirect("/login");
  if (res.status === 404) notFound();
  if (!res.ok) throw new Error(`TRACE API returned ${res.status} for ${path}`);
  return res.json();
}

/** The signed-in user, or null. Asked once per page load. */
export const getUser = cache(async (): Promise<User | null> => {
  const res = await request("/api/auth/me");
  if (res.status === 401) return null;
  if (!res.ok) throw new Error(`TRACE API returned ${res.status}`);
  return res.json();
});

export async function requireUser(): Promise<User> {
  return (await getUser()) ?? redirect("/login");
}

/** Sends a change (POST) to the TRACE API as the signed-in user. Used by server actions only. */
export async function apiPost(path: string, body: unknown): Promise<Response> {
  return send("POST", path, body);
}

/** Replaces a setting (PUT). Used by server actions only. */
export async function apiPut(path: string, body: unknown): Promise<Response> {
  return send("PUT", path, body);
}

async function send(method: "POST" | "PUT", path: string, body: unknown): Promise<Response> {
  const token = (await cookies()).get(SESSION_COOKIE)?.value;
  return fetch(`${API_URL}${path}`, {
    method,
    headers: { "Content-Type": "application/json", ...(token ? { Authorization: `Bearer ${token}` } : {}) },
    body: JSON.stringify(body),
    cache: "no-store",
  });
}
