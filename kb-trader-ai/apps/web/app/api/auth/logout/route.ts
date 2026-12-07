import { NextResponse } from "next/server";
import { COOKIE, cookieOptions } from "@/lib/server";

export const dynamic = "force-dynamic";

export async function POST(req: Request) {
  const res = NextResponse.json({ ok: true });
  res.cookies.set(COOKIE, "", cookieOptions(req, 0));
  return res;
}
