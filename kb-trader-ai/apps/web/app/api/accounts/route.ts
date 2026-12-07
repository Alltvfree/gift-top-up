import { cookies } from "next/headers";
import { NextResponse } from "next/server";
import { COOKIE, MARKET_URL, currentUser, getJson } from "@/lib/server";

export const dynamic = "force-dynamic";

// Read-only status of the demo connections, for signed-in users only.
export async function GET() {
  if (!(await currentUser((await cookies()).get(COOKIE)?.value))) {
    return NextResponse.json({ error: "Not authenticated." }, { status: 401 });
  }
  try {
    const r = await getJson(`${MARKET_URL}/accounts`, {}, 2000);
    return NextResponse.json(r.ok ? r.body : { error: "unavailable" }, { status: r.ok ? 200 : 502 });
  } catch {
    return NextResponse.json({ error: "unavailable" }, { status: 502 });
  }
}
