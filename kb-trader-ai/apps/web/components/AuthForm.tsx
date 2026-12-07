"use client";
import { useState } from "react";
import { LockKeyhole, ShieldCheck } from "lucide-react";

export default function AuthForm({ needsSetup }: { needsSetup: boolean }) {
  const [email, setEmail] = useState("");
  const [password, setPassword] = useState("");
  const [confirm, setConfirm] = useState("");
  const [code, setCode] = useState("");
  const [needsCode, setNeedsCode] = useState(false);
  const [error, setError] = useState("");
  const [busy, setBusy] = useState(false);

  async function submit(e: React.FormEvent) {
    e.preventDefault();
    setError("");
    if (needsSetup) {
      if (password.length < 12) return setError("Use at least 12 characters for the password.");
      if (password !== confirm) return setError("The two passwords do not match.");
    }
    setBusy(true);
    try {
      const res = await fetch(needsSetup ? "/api/auth/setup" : "/api/auth/login", {
        method: "POST",
        headers: { "content-type": "application/json" },
        body: JSON.stringify({ email, password, code: needsCode ? code : undefined }),
      });
      const body = await res.json().catch(() => ({}));
      if (body.mfaRequired) { setNeedsCode(true); setBusy(false); return; }
      if (res.ok && body.signedIn !== false) { window.location.href = "/"; return; }
      if (res.ok) { window.location.href = "/login"; return; }
      setError(body.error ?? "Something went wrong.");
    } catch {
      setError("Cannot reach the server.");
    }
    setBusy(false);
  }

  return (
    <form onSubmit={submit} className="panel authcard" autoComplete="on">
      <div className="icon">{needsSetup ? <ShieldCheck size={21} /> : <LockKeyhole size={21} />}</div>
      <h1 className="authtitle">{needsSetup ? "Create the administrator" : "Sign in"}</h1>
      <p className="muted">
        {needsSetup
          ? "First-time setup. This account becomes the administrator; registration then closes."
          : "KB Trader AI · demo mode, live trading disabled."}
      </p>
      <label>Email
        <input type="email" name="email" autoComplete="username" required value={email}
               onChange={(e) => setEmail(e.target.value)} />
      </label>
      <label>Password
        <input type="password" name="password" required value={password}
               autoComplete={needsSetup ? "new-password" : "current-password"}
               onChange={(e) => setPassword(e.target.value)} />
      </label>
      {needsSetup && (
        <label>Confirm password
          <input type="password" name="confirm" required autoComplete="new-password" value={confirm}
                 onChange={(e) => setConfirm(e.target.value)} />
        </label>
      )}
      {needsCode && (
        <label>Authenticator code
          <input name="code" inputMode="numeric" autoComplete="one-time-code" autoFocus required value={code}
                 onChange={(e) => setCode(e.target.value)} placeholder="6-digit code or recovery code" />
          <span className="muted small">Open your authenticator app, or use one of your recovery codes.</span>
        </label>
      )}
      {error && <div role="alert" className="autherr">{error}</div>}
      <button type="submit" disabled={busy}>{busy ? "Please wait…" : needsSetup ? "Create administrator" : needsCode ? "Verify and sign in" : "Sign in"}</button>
    </form>
  );
}
