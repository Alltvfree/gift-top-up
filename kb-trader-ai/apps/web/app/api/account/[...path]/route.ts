import { cookies } from "next/headers";
import { NextResponse } from "next/server";
import { API_URL, COOKIE, cookieOptions, currentUser, forgetToken, getJson } from "@/lib/server";

export const dynamic = "force-dynamic";

// Signed-in account actions, forwarded to the API with the session token from the cookie.
// Anything not listed here is not reachable from the browser.
const ALLOWED = new Set(["mfa/setup", "mfa/enable", "mfa/disable", "change-password", "logout-all"]);

export async function POST(req: Request, { params }: { params: Promise<{ path: string[] }> }) {
  const path = (await params).path.join("/");
  if (!ALLOWED.has(path)) return NextResponse.json({ error: "Not found." }, { status: 404 });
  const token = (await cookies()).get(COOKIE)?.value;
  if (!(await currentUser(token))) return NextResponse.json({ error: "Not authenticated." }, { status: 401 });

  let body: unknown = undefined;
  try { body = await req.json(); } catch { /* actions without a body */ }
  try {
    const r = await getJson(`${API_URL}/auth/${path}`, {
      method: "POST",
      headers: { "content-type": "application/json", Authorization: `Bearer ${token}` },
      body: body === undefined ? undefined : JSON.stringify(body),
    });
    if (!r.ok) {
      const d = r.body?.detail;
      return NextResponse.json({ error: typeof d === "string" ? d : "Request failed." }, { status: r.status });
    }
    forgetToken(token!); // the account changed: never serve the cached copy of the user
    const res = NextResponse.json(r.body ?? { ok: true });
    if (path === "logout-all") res.cookies.set(COOKIE, "", cookieOptions(req, 0));
    return res;
  } catch {
    return NextResponse.json({ error: "Server is unavailable. Try again shortly." }, { status: 503 });
  }
}
