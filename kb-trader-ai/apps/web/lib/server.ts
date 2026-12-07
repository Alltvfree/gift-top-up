import "server-only";

export const API_URL = process.env.API_INTERNAL_URL ?? "http://api:8000";
export const MARKET_URL = process.env.MARKET_INTERNAL_URL ?? "http://market:8100";
export const COOKIE = "kbt_token";

export type User = { id: number; email: string; is_active: boolean; is_admin: boolean; mfa_enabled: boolean };

export async function getJson(url: string, init: RequestInit = {}, timeoutMs = 4000) {
  const res = await fetch(url, { ...init, cache: "no-store", signal: AbortSignal.timeout(timeoutMs) });
  let body: any = null;
  try { body = await res.json(); } catch { /* non-JSON body */ }
  return { status: res.status, ok: res.ok, body };
}

// Token validity is checked against the API (the web tier never holds the signing secret).
// A short cache keeps 1-second price polling from hitting the database on every request.
const cache = new Map<string, { user: User | null; until: number }>();

export async function currentUser(token: string | undefined): Promise<User | null> {
  if (!token) return null;
  const hit = cache.get(token);
  if (hit && hit.until > Date.now()) return hit.user;
  let user: User | null = null;
  try {
    const r = await getJson(`${API_URL}/auth/me`, { headers: { Authorization: `Bearer ${token}` } });
    user = r.ok ? (r.body as User) : null;
  } catch {
    return null; // API unreachable: treat as signed out, do not cache
  }
  if (cache.size > 200) cache.clear();
  cache.set(token, { user, until: Date.now() + 5000 });
  return user;
}

// A client can set X-Forwarded-For to anything, so it is only believed when a trusted reverse proxy
// (Caddy, see deploy/) is known to sit in front and overwrite it. Otherwise return "" and the API
// throttles per account instead, which stops guessing without letting a spoofed header dodge it.
const TRUST_PROXY = process.env.TRUST_PROXY === "true";

export function clientIp(req: Request): string {
  if (!TRUST_PROXY) return "";
  const f = req.headers.get("x-forwarded-for");
  return f ? f.split(",")[0].trim() : "";
}

export function cookieOptions(req: Request, maxAge: number) {
  const secure = (req.headers.get("x-forwarded-proto") ?? new URL(req.url).protocol.replace(":", "")) === "https";
  return { httpOnly: true, sameSite: "strict" as const, secure, path: "/", maxAge };
}

export function forgetToken(token: string) { cache.delete(token); }

/** Seconds until the JWT expires. Reads the claim WITHOUT verifying; only used to schedule a refresh. */
export function secondsLeft(token: string): number {
  try {
    const exp = JSON.parse(Buffer.from(token.split(".")[1], "base64url").toString()).exp;
    return exp - Date.now() / 1000;
  } catch { return 0; }
}

/** Swap a token that is about to expire for a fresh one on the same server-side session. */
export async function refreshToken(token: string): Promise<{ token: string; maxAge: number } | null> {
  try {
    const r = await getJson(`${API_URL}/auth/refresh`, { method: "POST", headers: { Authorization: `Bearer ${token}` } });
    return r.ok ? { token: r.body.access_token, maxAge: r.body.expires_in } : null;
  } catch { return null; }
}
