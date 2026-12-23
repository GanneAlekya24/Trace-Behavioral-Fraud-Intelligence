import { apiGet } from "@/lib/api";
import type { NewCases } from "@/lib/types";

/** The browser asks this every few seconds, to tell the investigator about new cases. */
export async function GET(request: Request) {
  const after = Number(new URL(request.url).searchParams.get("after"));
  return Response.json(await apiGet<NewCases>(`/api/cases/latest${after > 0 ? `?after=${after}` : ""}`));
}
