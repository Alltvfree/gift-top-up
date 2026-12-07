import { cookies } from "next/headers";
import { redirect } from "next/navigation";
import AuthForm from "@/components/AuthForm";
import { API_URL, COOKIE, currentUser, getJson } from "@/lib/server";

export const dynamic = "force-dynamic";
export const metadata = { title: "Sign in · KB Trader AI" };

export default async function LoginPage() {
  if (await currentUser((await cookies()).get(COOKIE)?.value)) redirect("/");
  let needsSetup = false, down = false;
  try {
    const r = await getJson(`${API_URL}/auth/setup-status`);
    needsSetup = r.ok && r.body?.needs_setup === true;
    down = !r.ok;
  } catch { down = true; }
  return (
    <main className="authwrap">
      <div>
        <div className="brand">KB SYSTEMS</div>
        <div className="brandname">KB Trader <span style={{ color: "#8b7cff" }}>AI</span></div>
      </div>
      {down ? <div className="panel authcard"><h1 className="authtitle">Server unavailable</h1>
        <p className="muted">The API is not responding. Check the containers with <code>docker compose ps</code> and reload.</p></div>
        : <AuthForm needsSetup={needsSetup} />}
    </main>
  );
}
