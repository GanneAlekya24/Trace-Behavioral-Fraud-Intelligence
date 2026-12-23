import { NextResponse, type NextRequest } from "next/server";

// A quick first check only: no cookie, no app. The API verifies the token itself on every request.
export function proxy(request: NextRequest) {
  if (!request.cookies.has("trace_session")) return NextResponse.redirect(new URL("/login", request.url));
}

export const config = { matcher: ["/((?!login|_next/|favicon.ico).*)"] };
