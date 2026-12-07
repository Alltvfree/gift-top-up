import { cookies } from "next/headers";
import { NextResponse } from "next/server";
import { API_URL, COOKIE, cookieOptions, forgetToken, getJson } from "@/lib/server";

export const dynamic = "force-dynamic";

export async function POST(req: Request) {
  const token = (await cookies()).get(COOKIE)?.value;
  if (token) {
    forgetToken(token);
    // Revoke the session on the server so the token is dead everywhere, not just forgotten by this browser.
    await getJson(`${API_URL}/auth/logout`, { method: "POST", headers: { Authorization: `Bearer ${token}` } }).catch(() => {});
  }
  const res = NextResponse.json({ ok: true });
  res.cookies.set(COOKIE, "", cookieOptions(req, 0));
  return res;
}
