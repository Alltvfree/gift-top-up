import { cookies } from "next/headers";
import Link from "next/link";
import { redirect } from "next/navigation";
import { ArrowLeft } from "lucide-react";
import SecurityPanel from "@/components/SecurityPanel";
import { COOKIE, currentUser } from "@/lib/server";

export const dynamic = "force-dynamic";
export const metadata = { title: "Security · KB Trader AI" };

export default async function SecurityPage() {
  const user = await currentUser((await cookies()).get(COOKIE)?.value);
  if (!user) redirect("/login");
  return (
    <main style={{ maxWidth: 520, margin: "0 auto", padding: "28px 20px 64px" }}>
      <Link href="/" className="pill" style={{ marginBottom: 22 }}><ArrowLeft size={14} /> Dashboard</Link>
      <h1 style={{ margin: "0 0 4px", fontSize: 26, letterSpacing: -0.5 }}>Security</h1>
      <p className="muted" style={{ margin: "0 0 20px", fontSize: 13 }}>Signed in as {user.email}</p>
      <SecurityPanel mfaEnabled={user.mfa_enabled} />
    </main>
  );
}
