import { NextResponse } from "next/server";
import { API_URL, COOKIE, clientIp, cookieOptions, getJson } from "@/lib/server";

export const dynamic = "force-dynamic";

export async function POST(req: Request) {
  let creds: { email?: string; password?: string };
  try { creds = await req.json(); } catch { return NextResponse.json({ error: "Invalid request." }, { status: 400 }); }
  if (!creds.email || !creds.password) return NextResponse.json({ error: "Email and password are required." }, { status: 400 });
  try {
    const r = await getJson(`${API_URL}/auth/login`, {
      method: "POST",
      headers: { "content-type": "application/json", "x-forwarded-for": clientIp(req) },
      body: JSON.stringify({ email: creds.email, password: creds.password }),
    });
    if (r.status === 429) return NextResponse.json({ error: "Too many failed attempts. Try again in 15 minutes." }, { status: 429 });
    if (!r.ok) return NextResponse.json({ error: "Invalid email or password." }, { status: 401 });
    const res = NextResponse.json({ ok: true });
    res.cookies.set(COOKIE, r.body.access_token, cookieOptions(req, r.body.expires_in));
    return res;
  } catch {
    return NextResponse.json({ error: "Server is unavailable. Try again shortly." }, { status: 503 });
  }
}
