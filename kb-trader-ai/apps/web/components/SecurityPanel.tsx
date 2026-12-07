"use client";
import { useState } from "react";
import QRCode from "qrcode";
import { KeyRound, LogOut, ShieldCheck, Smartphone } from "lucide-react";

async function call(path: string, body?: unknown) {
  const res = await fetch(`/api/account/${path}`, {
    method: "POST", headers: { "content-type": "application/json" }, body: body ? JSON.stringify(body) : undefined,
  });
  const json = await res.json().catch(() => ({}));
  if (res.status === 401 && path !== "mfa/disable") { window.location.href = "/login"; }
  return { ok: res.ok, json };
}

export default function SecurityPanel({ mfaEnabled }: { mfaEnabled: boolean }) {
  // --- two-factor
  const [setup, setSetup] = useState<{ secret: string; qr: string } | null>(null);
  const [code, setCode] = useState("");
  const [recovery, setRecovery] = useState<string[] | null>(null);
  const [mfaMsg, setMfaMsg] = useState("");
  const [dpw, setDpw] = useState(""); const [dcode, setDcode] = useState("");
  // --- password
  const [cur, setCur] = useState(""); const [nw, setNw] = useState(""); const [nw2, setNw2] = useState("");
  const [pwMsg, setPwMsg] = useState<{ ok: boolean; text: string } | null>(null);

  async function startSetup() {
    setMfaMsg("");
    const r = await call("mfa/setup");
    if (!r.ok) return setMfaMsg(r.json.error ?? "Could not start setup.");
    setSetup({ secret: r.json.secret, qr: await QRCode.toDataURL(r.json.otpauth_uri, { margin: 1, width: 220 }) });
  }
  async function enable(e: React.FormEvent) {
    e.preventDefault(); setMfaMsg("");
    const r = await call("mfa/enable", { code });
    if (!r.ok) return setMfaMsg(r.json.error ?? "Invalid code.");
    setSetup(null); setRecovery(r.json.recovery_codes);
  }
  async function disable(e: React.FormEvent) {
    e.preventDefault(); setMfaMsg("");
    const r = await call("mfa/disable", { password: dpw, code: dcode });
    if (!r.ok) return setMfaMsg(r.json.error ?? "Could not disable.");
    window.location.reload();
  }
  async function changePassword(e: React.FormEvent) {
    e.preventDefault(); setPwMsg(null);
    if (nw.length < 12) return setPwMsg({ ok: false, text: "Use at least 12 characters." });
    if (nw !== nw2) return setPwMsg({ ok: false, text: "The new passwords do not match." });
    const r = await call("change-password", { current_password: cur, new_password: nw });
    if (!r.ok) return setPwMsg({ ok: false, text: r.json.error ?? "Could not change password." });
    setCur(""); setNw(""); setNw2("");
    setPwMsg({ ok: true, text: "Password changed. Your other devices were signed out." });
  }
  async function signOutEverywhere() {
    if (!confirm("Sign out on every device, including this one?")) return;
    await call("logout-all");
    window.location.href = "/login";
  }

  return (
    <div style={{ display: "grid", gap: 18 }}>
      <section className="panel authcard" style={{ width: "100%" }}>
        <div style={{ display: "flex", alignItems: "center", gap: 10 }}><Smartphone size={18} /><h3 style={{ margin: 0 }}>Two-factor authentication</h3>
          <span className={`badge ${mfaEnabled || recovery ? "ok" : "warn"}`} style={{ marginLeft: "auto" }}>{mfaEnabled || recovery ? "● ON" : "● OFF"}</span></div>

        {recovery && (
          <div className="banner" style={{ margin: 0 }}>
            <strong>Save these recovery codes now. They are shown only once.</strong>
            <p className="muted" style={{ margin: "6px 0" }}>Each works a single time if you lose your phone.</p>
            <pre style={{ margin: 0, fontSize: 15, lineHeight: 1.7, userSelect: "all" }}>{recovery.join("\n")}</pre>
            <button className="ghost" style={{ marginTop: 10 }} onClick={() => window.location.reload()}>I have saved them</button>
          </div>
        )}

        {!mfaEnabled && !setup && !recovery && (<>
          <p className="muted">Adds a 6-digit code from an authenticator app (Google Authenticator, Aegis, 1Password…) to sign-in. Recommended before exposing this beyond your home network.</p>
          <button type="button" className="ghost" onClick={startSetup}><ShieldCheck size={14} /> Set up two-factor</button>
        </>)}

        {setup && (
          <form onSubmit={enable} style={{ display: "grid", gap: 12 }}>
            <p className="muted">1. Scan this with your authenticator app, or type the key in manually.</p>
            <img src={setup.qr} alt="Authenticator QR code" width={220} height={220} style={{ background: "#fff", borderRadius: 12, justifySelf: "center" }} />
            <code style={{ wordBreak: "break-all", userSelect: "all" }}>{setup.secret}</code>
            <label>2. Enter the 6-digit code it shows
              <input inputMode="numeric" autoComplete="one-time-code" required value={code} onChange={(e) => setCode(e.target.value)} />
            </label>
            <button type="submit">Turn on two-factor</button>
          </form>
        )}

        {mfaEnabled && !recovery && (
          <form onSubmit={disable} style={{ display: "grid", gap: 12 }}>
            <p className="muted">To turn it off, confirm with your password and a current code (or a recovery code).</p>
            <label>Password<input type="password" required autoComplete="current-password" value={dpw} onChange={(e) => setDpw(e.target.value)} /></label>
            <label>Code<input inputMode="numeric" required value={dcode} onChange={(e) => setDcode(e.target.value)} /></label>
            <button type="submit" className="ghost" style={{ justifySelf: "start" }}>Turn off two-factor</button>
          </form>
        )}
        {mfaMsg && <div role="alert" className="autherr">{mfaMsg}</div>}
      </section>

      <form onSubmit={changePassword} className="panel authcard" style={{ width: "100%" }}>
        <div style={{ display: "flex", alignItems: "center", gap: 10 }}><KeyRound size={18} /><h3 style={{ margin: 0 }}>Change password</h3></div>
        <label>Current password<input type="password" required autoComplete="current-password" value={cur} onChange={(e) => setCur(e.target.value)} /></label>
        <label>New password (12+ characters)<input type="password" required autoComplete="new-password" value={nw} onChange={(e) => setNw(e.target.value)} /></label>
        <label>Confirm new password<input type="password" required autoComplete="new-password" value={nw2} onChange={(e) => setNw2(e.target.value)} /></label>
        {pwMsg && <div className={pwMsg.ok ? "okmsg" : "autherr"} role="status">{pwMsg.text}</div>}
        <button type="submit">Change password</button>
      </form>

      <section className="panel authcard" style={{ width: "100%" }}>
        <div style={{ display: "flex", alignItems: "center", gap: 10 }}><LogOut size={18} /><h3 style={{ margin: 0 }}>Sessions</h3></div>
        <p className="muted">Sessions last up to 12 hours and are revoked on the server when you sign out. If a device is lost or you are unsure, sign out everywhere.</p>
        <button type="button" className="ghost" style={{ justifySelf: "start" }} onClick={signOutEverywhere}>Sign out of all devices</button>
      </section>
    </div>
  );
}
