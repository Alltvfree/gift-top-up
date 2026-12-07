import { NextResponse } from "next/server";
import { API_URL, COOKIE, clientIp, cookieOptions, getJson } from "@/lib/server";

export const dynamic = "force-dynamic";

// First-run only: the API itself refuses registration once an administrator exists.
export async function POST(req: Request) {
  let c: { email?: string; password?: string };
  try { c = await req.json(); } catch { return NextResponse.json({ error: "Invalid request." }, { status: 400 }); }
  if (!c.email || !c.password) return NextResponse.json({ error: "Email and password are required." }, { status: 400 });
  const headers = { "content-type": "application/json", "x-forwarded-for": clientIp(req) };
  try {
    const reg = await getJson(`${API_URL}/auth/register`, { method: "POST", headers, body: JSON.stringify(c) });
    if (!reg.ok) {
      const msg = reg.status === 401 || reg.status === 403 ? "Setup is already complete. Sign in instead."
        : reg.status === 422 ? "Enter a valid email and a password of at least 12 characters."
        : "Could not create the account.";
      return NextResponse.json({ error: msg }, { status: reg.status === 422 ? 422 : 400 });
    }
    const login = await getJson(`${API_URL}/auth/login`, { method: "POST", headers, body: JSON.stringify(c) });
    if (!login.ok) return NextResponse.json({ ok: true, signedIn: false });
    const res = NextResponse.json({ ok: true, signedIn: true });
    res.cookies.set(COOKIE, login.body.access_token, cookieOptions(req, login.body.expires_in));
    return res;
  } catch {
    return NextResponse.json({ error: "Server is unavailable. Try again shortly." }, { status: 503 });
  }
}
