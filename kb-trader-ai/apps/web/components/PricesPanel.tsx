"use client";
import { useEffect, useRef, useState } from "react";
import { Activity } from "lucide-react";

type Quote = { venue: string; instrument_id: string; bid: string; ask: string; spread: string;
               bid_size: string | null; ask_size: string | null; age_ms: number; fresh: boolean };
type Payload = { marketUp: boolean; quotes: Quote[]; busConnected: boolean | null; droppedStale: number;
                 feed: { connected: boolean; reconnects: number; last_error: string | null } | null;
                 latency: { count: number; p50_ms?: number; p95_ms?: number; p99_ms?: number } | null };

// Prices stay strings end to end (no float rounding). Display only: group digits and drop trailing
// zeros ("47762.18000000" -> "47,762.18"), keeping at least 2 decimals.
const fmt = (s: string) => {
  const [i, d = ""] = s.split(".");
  const dec = d.replace(/0+$/, "").padEnd(2, "0");
  return i.replace(/\B(?=(\d{3})+(?!\d))/g, ",") + "." + dec;
};

export default function PricesPanel() {
  const [data, setData] = useState<Payload | null>(null);
  const [lastOk, setLastOk] = useState(0);
  const [now, setNow] = useState(Date.now());
  const [dir, setDir] = useState<Record<string, "up" | "down">>({});
  const prev = useRef<Record<string, string>>({});

  useEffect(() => {
    let stop = false, timer: ReturnType<typeof setTimeout>;
    async function tick() {
      if (!document.hidden) {
        try {
          const res = await fetch("/api/quotes", { cache: "no-store" });
          if (res.status === 401) { window.location.href = "/login"; return; }
          if (res.ok) {
            const p: Payload = await res.json();
            const d: Record<string, "up" | "down"> = {};
            for (const q of p.quotes) {
              const before = prev.current[q.instrument_id];
              if (before && before !== q.bid) d[q.instrument_id] = Number(q.bid) > Number(before) ? "up" : "down";
              prev.current[q.instrument_id] = q.bid;
            }
            setDir((o) => ({ ...o, ...d }));
            setData(p); setLastOk(Date.now());
          }
        } catch { /* keep last data; the stale banner below takes over */ }
      }
      setNow(Date.now());
      if (!stop) timer = setTimeout(tick, 1000);
    }
    tick();
    return () => { stop = true; clearTimeout(timer); };
  }, []);

  const lost = data !== null && now - lastOk > 5000;
  const live = data?.feed?.connected && data.marketUp && !lost;

  return (
    <section className="panel" style={{ marginBottom: 24 }}>
      <div style={{ display: "flex", justifyContent: "space-between", alignItems: "center", gap: 12, flexWrap: "wrap" }}>
        <div style={{ display: "flex", alignItems: "center", gap: 10 }}><Activity size={18} /><h3 style={{ margin: 0 }}>Live prices</h3></div>
        <span className={`badge ${live ? "ok" : "warn"}`}>{live ? "● LIVE" : data === null ? "● CONNECTING" : "● NOT LIVE"}</span>
      </div>

      {lost && <div className="banner">Lost contact with the server. Showing the last prices received; do not rely on them.</div>}
      {data && !lost && !data.marketUp && <div className="banner">The market service is not responding.</div>}
      {data && !lost && data.marketUp && data.feed && !data.feed.connected && (
        <div className="banner">
          Price feed disconnected{data.feed.last_error ? ` (${data.feed.last_error})` : ""}. The server may be unable to reach the exchange; it keeps retrying.
        </div>
      )}

      <div className="pricegrid">
        {data === null && <div className="muted">Loading…</div>}
        {data && data.quotes.length === 0 && !lost && <div className="muted">Waiting for the first quote…</div>}
        {data?.quotes.map((q) => {
          const fresh = q.fresh && !lost;
          return (
            <article key={`${q.venue}:${q.instrument_id}`} className={`quote ${fresh ? "" : "stale"}`}>
              <div style={{ display: "flex", justifyContent: "space-between", alignItems: "baseline" }}>
                <strong>{q.instrument_id}</strong>
                <span className="muted small">{q.venue.startsWith("mt5:") ? "MT5 demo" : `${q.venue} · spot`}</span>
              </div>
              <div className="muted small" style={{ marginBottom: -4 }}>Bid</div>
              <div className={`big ${fresh ? dir[q.instrument_id] ?? "" : ""}`}>{fmt(q.bid)}</div>
              <div className="rows">
                <span><span className="muted">Ask</span> {fmt(q.ask)}</span>
                <span><span className="muted">Spread</span> {fmt(q.spread)}</span>
              </div>
              <div className="muted small">{fresh ? `updated ${Math.round(q.age_ms)} ms ago` : "STALE: not tradable"}</div>
            </article>
          );
        })}
      </div>

      {data && (
        <div className="muted small" style={{ marginTop: 14 }}>
          Feed {data.feed?.connected ? "connected" : "down"} · event bus {data.busConnected ? "connected" : "down"}
          {data.latency?.p95_ms !== undefined && <> · receive→cache p50 {data.latency.p50_ms} ms, p95 {data.latency.p95_ms} ms</>}
          {data.droppedStale > 0 && <> · {data.droppedStale} stale frames dropped</>}
          {data.feed && data.feed.reconnects > 0 && <> · {data.feed.reconnects} reconnects</>}
          {" "}· Display only; no orders can be placed.
        </div>
      )}
    </section>
  );
}
