# Fast Execution Implementation Roadmap

| Stage | Work | Exit criteria |
|---|---|---|
| F0 | Freeze event contracts, instruments, provider shortlist and host baseline | Reviewed architecture and measurable baseline |
| F1 | NATS JetStream, normalized market events, in-memory quote state | Replayable event stream; feed health metrics |
| F2 | Crypto WebSocket feeds/paper adapter; MT5 Windows demo gateway | Stable demo data and account heartbeat |
| F3 | Incremental feature runtime | Bounded p95 feature latency; sequence/stale tests |
| F4 | Risk authority, order state machine, idempotency, reconciliation | Fail-closed risk and duplicate/timeout tests pass |
| F5 | Scalping and ultra-fast strategy runtimes | Shadow signals reproducible in replay |
| F6 | Demo/paper execution | Demo fills reconciled; kill switch verified |
| F7 | Local fast ML + asynchronous cloud/local analyst | Model versioning and safe degradation |
| F8 | Tick replay, backtests, latency/quality dashboards | Cost-aware walk-forward results |
| F9 | Sustained demo operation and failure drills | Signed demo acceptance report |
| F10 | Separate future live-readiness review | Explicit authorization and independent review |

## First instruments
Forex: XAUUSD, EURUSD, GBPUSD (broker symbol aliases must be discovered from each demo terminal).
Crypto: BTC/USDT and ETH/USDT spot; futures market data can be observed in demo/test mode but order submission remains disabled until separate approval.

## Engineering rule
Do not prematurely rewrite everything in Rust. Start with Python for orchestration/research and benchmark real workloads. Optimize only proven hot components.

## Status
- **F1 (partial):** canonical `Quote` contract (Decimal-safe, schema v1), NATS JetStream stream `MARKET`, in-memory quote cache with fail-closed freshness, data-quality validation (crossed/non-positive/out-of-order/sequence regression), feed health + p50/p95/p99 receive-to-cache latency, deterministic replay test. Persistence is off the price path (own bounded queue, no per-message disk ack): a 4,000 msg/s burst against real JetStream gives 0 drops and p95 1.1 ms receive-to-cache. Still open: `Trade`, `OrderBookSnapshot/Delta`, `Candle` contracts and a durable-consumer replay tool.
- **F2 (mostly done, read-only):** Binance spot public `bookTicker` adapter (BTC/USDT, ETH/USDT); MT5 gateway hub + Windows agent (demo accounts only, heartbeat, account state, positions, ticks into the quote pipeline); Binance Spot Testnet account status. Nothing can place orders. Still open: exchange/MT5 demo order submission (needs F4 risk authority + order state machine first), paper broker.
- F3 onward: not started.
