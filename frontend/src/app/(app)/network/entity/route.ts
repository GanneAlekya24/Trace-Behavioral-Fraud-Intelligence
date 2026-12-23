import { apiGet } from "@/lib/api";
import type { EntityLinks } from "@/lib/types";

const TYPES = new Set(["account", "device", "ip"]);

/** The network graph asks this when a dot is clicked: every account linked to that account, device or IP address. */
export async function GET(request: Request) {
  const params = new URL(request.url).searchParams;
  const type = params.get("type") ?? "";
  const id = (params.get("id") ?? "").slice(0, 100);
  if (!TYPES.has(type) || !id) return Response.json({ error: "Unknown dot" }, { status: 400 });
  try {
    return Response.json(await apiGet<EntityLinks>(`/api/network/entities/${type}/${encodeURIComponent(id)}`));
  } catch {
    return Response.json({ error: "Could not load the links" }, { status: 502 });
  }
}
