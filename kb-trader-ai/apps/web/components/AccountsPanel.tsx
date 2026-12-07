"use client";
import { useEffect, useState } from "react";
import { Wallet } from "lucide-react";

type Agent = { agent_id: string; connected: boolean; blocked: string | null; broker: string | null; server: string | null;
  login: string | null; last_seen_age_s: number | null; ticks: number;
  account: { currency?: string; leverage?: number; balance?: string; equity?: string; margin?: string; free_margin?: string; profit?: string };
  positions: { ticket: string; symbol: string; side: string; volume?: string; price_open?: string; profit?: string }[] };
type Binance = { configured: boolean; connected?: boolean; error?: string | null; can_trade?: boolean;
  balances?: { asset: string; free: string; locked: string }[] };
type Data = { binance_testnet: Binance; mt5_agents: Agent[] };

const trim = (s?: string) => {
  if (!s) return "–";
  const [i, d = ""] = s.split(".");
  return i.replace(/\B(?=(\d{3})+(?!\d))/g, ",") + "." + d.replace(/0+$/, "").padEnd(2, "0");
};

export default function AccountsPanel() {
  const [data, setData] = useState<Data | null>(null);
  const [failed, setFailed] = useState(false);

  useEffect(() => {
    let stop = false, timer: ReturnType<typeof setTimeout>;
    async function tick() {
      if (!document.hidden) {
        try {
          const res = await fetch("/api/accounts", { cache: "no-store" });
          if (res.status === 401) { window.location.href = "/login"; return; }
          if (res.ok) { setData(await res.json()); setFailed(false); } else setFailed(true);
        } catch { setFailed(true); }
      }
      if (!stop) timer = setTimeout(tick, 5000);
    }
    tick();
    return () => { stop = true; clearTimeout(timer); };
  }, []);

  const bn = data?.binance_testnet;
  const agents = data?.mt5_agents ?? [];
  const nothing = data && !bn?.configured && agents.length === 0;

  return (
    <section className="panel" style={{ marginBottom: 24 }}>
      <div style={{ display: "flex", justifyContent: "space-between", alignItems: "center", gap: 12, flexWrap: "wrap" }}>
        <div style={{ display: "flex", alignItems: "center", gap: 10 }}><Wallet size={18} /><h3 style={{ margin: 0 }}>Demo accounts</h3></div>
        <span className="badge ok">DEMO · READ-ONLY</span>
      </div>
      {failed && <div className="banner">Could not refresh account status.</div>}
      {data === null && !failed && <div className="muted" style={{ marginTop: 14 }}>Loading…</div>}
      {nothing && <div className="muted" style={{ marginTop: 14 }}>
        No demo accounts connected yet. See <code>docs/DEMO_ACCOUNTS.md</code> to connect MT5 and the Binance testnet.</div>}

      <div className="pricegrid">
        {agents.map((a) => (
          <article key={a.agent_id} className={`quote ${a.connected ? "" : "stale"}`}>
            <div style={{ display: "flex", justifyContent: "space-between", alignItems: "baseline" }}>
              <strong>MT5 · {a.broker || a.agent_id}</strong>
              <span className={`badge ${a.connected ? "ok" : "warn"}`}>{a.connected ? "● CONNECTED" : "● OFFLINE"}</span>
            </div>
            {a.blocked && <div className="autherr">{a.blocked}</div>}
            <div className="muted small">{a.server ?? "waiting for the agent"}{a.login ? ` · account ${a.login}` : ""}</div>
            {a.connected && <>
              <div className="muted small" style={{ marginBottom: -4 }}>Equity ({a.account.currency})</div>
              <div className="big" style={{ fontSize: 26 }}>{trim(a.account.equity)}</div>
              <div className="rows"><span><span className="muted">Balance</span> {trim(a.account.balance)}</span>
                <span><span className="muted">P/L</span> {trim(a.account.profit)}</span></div>
              <div className="rows"><span><span className="muted">Free margin</span> {trim(a.account.free_margin)}</span>
                <span><span className="muted">Lev.</span> 1:{a.account.leverage ?? "–"}</span></div>
              <div className="muted small">{a.positions.length} open position{a.positions.length === 1 ? "" : "s"} · {a.ticks.toLocaleString()} ticks
                {a.last_seen_age_s !== null && ` · seen ${Math.round(a.last_seen_age_s)} s ago`}</div>
              {a.positions.map((p) => (
                <div key={p.ticket} className="rows small"><span>{p.side.toUpperCase()} {p.volume} {p.symbol}</span><span>{trim(p.profit)}</span></div>
              ))}
            </>}
          </article>
        ))}

        {bn?.configured && (
          <article className={`quote ${bn.connected ? "" : "stale"}`}>
            <div style={{ display: "flex", justifyContent: "space-between", alignItems: "baseline" }}>
              <strong>Binance Spot Testnet</strong>
              <span className={`badge ${bn.connected ? "ok" : "warn"}`}>{bn.connected ? "● CONNECTED" : "● NOT CONNECTED"}</span>
            </div>
            {bn.error && <div className="autherr">{bn.error}</div>}
            {bn.connected && <>
              <div className="muted small">Test funds only. Order placement is switched off in this release.</div>
              {(bn.balances ?? []).slice(0, 8).map((b) => (
                <div key={b.asset} className="rows"><strong>{b.asset}</strong>
                  <span>{trim(b.free)}{b.locked !== "0" && <span className="muted"> + {trim(b.locked)} locked</span>}</span></div>
              ))}
              {(bn.balances ?? []).length === 0 && <div className="muted small">Account has no balances.</div>}
            </>}
          </article>
        )}
      </div>
    </section>
  );
}
