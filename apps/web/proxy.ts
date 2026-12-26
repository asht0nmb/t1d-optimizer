import { NextResponse, type NextRequest } from "next/server";
import { isLoopbackHost, reviewMode } from "@/lib/review/mode";
import { updateSession } from "@/lib/supabase/middleware";

export function shouldBypassProxy(pathname: string): boolean {
  return pathname.startsWith("/api/");
}

export async function proxy(request: NextRequest) {
  if (shouldBypassProxy(request.nextUrl.pathname)) {
    return NextResponse.next();
  }
  // Review mode has no login: demo data is synthetic, and a personal review is
  // answered only when the request is addressed to this computer.
  const mode = reviewMode();
  if (mode === "demo") return NextResponse.next();
  if (mode === "personal") {
    return isLoopbackHost(request.headers.get("host"))
      ? NextResponse.next()
      : new NextResponse("This review is only available on this computer.", { status: 403 });
  }
  return updateSession(request);
}

export const config = {
  matcher: [
    "/((?!api|_next/static|_next/image|favicon.ico|.*\\.(?:svg|png|jpg|jpeg|gif|webp)$).*)",
  ],
};
