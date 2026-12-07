import { cookies } from "next/headers";
import { NextResponse } from "next/server";
import { COOKIE, MARKET_URL, cookieOptions, currentUser, getJson, refreshToken, secondsLeft } from "@/lib/server";

export const dynamic = "force-dynamic";

// Auth-gated read-only proxy: the market service itself has no authentication and is never exposed.
export async function GET(req: Request) {
  const token = (await cookies()).get(COOKIE)?.value;
  const user = await currentUser(token);
  if (!user) return NextResponse.json({ error: "Not authenticated." }, { status: 401 });
  const [q, s] = await Promise.allSettled([
    getJson(`${MARKET_URL}/quotes`, {}, 2000),
    getJson(`${MARKET_URL}/stats`, {}, 2000),
  ]);
  const quotes = q.status === "fulfilled" && q.value.ok ? q.value.body : null;
  const st = s.status === "fulfilled" && s.value.ok ? s.value.body : null;
  // Sliding session: while the dashboard is open, renew the token before it expires (inside the 12 h cap).
  const renewed = token && secondsLeft(token) < 300 ? await refreshToken(token) : null;
  const res = NextResponse.json({
    marketUp: quotes !== null,
    quotes: quotes ?? [],
    feed: st?.feed ?? null,
    busConnected: st?.bus_connected ?? null,
    latency: st?.receive_to_cache_latency ?? null,
    rejected: st?.rejected ?? {},
    droppedStale: st?.dropped_stale ?? 0,
  });
  if (renewed) res.cookies.set(COOKIE, renewed.token, cookieOptions(req, renewed.maxAge));
  return res;
}
