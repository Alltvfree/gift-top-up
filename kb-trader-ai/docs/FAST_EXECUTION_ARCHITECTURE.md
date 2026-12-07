# KB Trader AI — Fast Execution Architecture (v0.2)

## 1. Approved configuration
- Markets: Forex and crypto.
- Forex: multiple MT5 brokers/accounts, each isolated behind its own Windows MT5 gateway.
- Crypto: spot and futures adapter architecture; futures remain disabled until venue-specific risk and demo tests pass.
- AI: hybrid local + cloud.
- Deployment: Ubuntu primary host, Docker-based services.
- Initial operation: MT5 demo and crypto paper/demo.
- Strategies: AI scalping and ultra-fast/tick-level strategies.
- Live execution: disabled; no live execution capability is enabled by this release.

## 2. Core architecture decision
Use two strategy/execution lanes that share a single portfolio-level risk authority:

### Lane A — AI Scalping
- Inputs: ticks, bid/ask, M1/M5 candles, volatility, session context, deterministic indicators and locally computed features.
- Strategies: momentum continuation, pullback, breakout, liquidity sweep/reclaim, FVG retest, volatility expansion.
- Holding horizon: seconds to minutes, depending on instrument and strategy.
- Models: lightweight local ML inference; optional deep-analysis context from the slower AI lane.
- Output: candidate signal with entry conditions, invalidation, stop, target, expiry, expected costs and rationale.

### Lane B — Ultra-Fast
- Inputs: normalized tick stream; crypto L2 order book/trades where supported; Forex bid/ask ticks from MT5.
- Strategies: spread-aware momentum, short-horizon imbalance, microprice/pressure, volatility burst, quote/trade flow features.
- Avoid strategies requiring queue-position assumptions unless venue data and execution reports support them.
- No LLM or cloud request in the tick-to-order critical path.
- Output: compact deterministic signal with strict expiry and explicit expected edge after estimated fees/spread/slippage.

### Shared control plane
- Portfolio risk authority, account allocation, exposure aggregation, strategy enablement, kill switch, audit, model/strategy versioning and observability.
- A signal is not an order. It must pass pre-trade risk and execution policy.

## 3. Fast data path
1. Provider adapters maintain persistent market-data connections.
2. Provider-specific messages are normalized to a canonical event schema.
3. Validate sequence/timestamps, symbol mapping, crossed/stale quotes and data gaps.
4. Update in-memory latest quote/order-book state and bounded ring buffers.
5. Compute deterministic features incrementally.
6. Run eligible local model/strategy inference.
7. Apply synchronous local risk checks.
8. Create an expiring idempotent execution intent.
9. Route through the account-specific execution adapter.
10. Process acknowledgements/fills and reconcile provider state.

PostgreSQL is not used as a synchronous dependency for every tick or order decision. Persist events, orders, fills, audit and snapshots asynchronously. Redis is for cache/coordination, not the sole source of truth. Use NATS JetStream (or equivalent durable event bus) for service fanout and replay; keep the hottest per-instrument state in process memory.

## 4. Proposed service topology
- `market-gateway-crypto`: exchange WebSocket market data, REST metadata, authenticated order adapter.
- `mt5-gateway-agent`: Windows service per terminal/account; receives commands over outbound authenticated connection and streams ticks/account/order updates.
- `normalizer`: canonical instruments, ticks, candles, trades and order-book snapshots/deltas.
- `feature-engine`: incremental indicators, spread, volatility, momentum and microstructure features.
- `fast-strategy-runtime`: deterministic low-latency strategy execution.
- `scalping-runtime`: multi-timeframe strategy and local ML inference.
- `ai-analyst`: slower local/cloud LLM analysis; never on critical path.
- `risk-authority`: synchronous deterministic authorization; fails closed.
- `execution-router`: idempotency, venue/account routing, order state machine.
- `reconciler`: provider vs internal positions/orders/balances.
- `portfolio-service`: aggregate exposure and P&L.
- `research/backtest`: historical replay, walk-forward, costs and strategy evaluation.
- `web/api`: UI, auth, configuration and read models.
- `observability`: metrics, traces, logs, alerting.

## 5. Canonical event and order contracts
All events include `event_id`, `schema_version`, `event_time_utc`, `received_time_utc`, `source`, `venue`, `instrument_id`, `correlation_id`.

### Market events
- `Quote`: bid, ask, bid_size, ask_size when available, provider timestamp, sequence.
- `Trade`: price, quantity, aggressor side if provided, trade ID.
- `OrderBookSnapshot/Delta`: sequence, price levels, side, quantity; only for venues with supported L2 feeds.
- `Candle`: timeframe, OHLCV, closed flag, source.

### Signal
- `signal_id`, strategy/version, account scope, instrument, side/HOLD, order intent type, entry constraints, stop/invalidation, target, expiry, expected holding horizon, estimated spread/fees/slippage, feature snapshot ID, model version, rationale codes.

### Risk decision
- `decision_id`, approved/rejected, reason codes, max quantity, risk budget, max slippage, expiry, limits snapshot version.
- Risk decision is short-lived and bound to signal, account, instrument and proposed order parameters.

### Execution intent/report
- Intent: idempotency key, account, venue, instrument, side, quantity, order type, limit/stop, reduce-only flag where supported, expiry, risk decision ID.
- Report: provider order ID, status, accepted/rejected, fills, fees, timestamps, reject reason.
- All quantity and monetary fields use decimal-safe representations.

## 6. Execution state machine
`CREATED -> RISK_PENDING -> REJECTED | AUTHORIZED -> SUBMITTED -> ACKNOWLEDGED -> PARTIALLY_FILLED -> FILLED`
Alternative terminal states: `CANCEL_PENDING`, `CANCELLED`, `EXPIRED`, `REJECTED_BY_VENUE`, `UNKNOWN_REQUIRES_RECONCILIATION`.
Never blindly retry an order after a timeout. Query provider state using client order ID/idempotency key before any retry.

## 7. Risk controls
The risk authority is deterministic and independent from strategy/AI. Checks include:
- Account and strategy enabled state.
- Demo/paper environment assertion.
- Fresh quote and data quality.
- Spread and slippage ceilings.
- Instrument trading status and contract metadata.
- Maximum order size and notional.
- Per-trade risk, total open risk, per-instrument exposure and correlated exposure.
- Daily realized + unrealized loss and max drawdown.
- Margin/free-margin constraints; futures leverage and liquidation distance.
- Maximum open orders/positions and order rate.
- Cooldowns after consecutive losses or abnormal execution.
- Market volatility circuit breakers and provider disconnect.
- Kill switch and manual pause.
- Account-level and portfolio-level limits.
Risk unavailable, stale state, uncertain order status, or reconciliation drift means no new orders.

## 8. Latency engineering
- Keep persistent connections; avoid reconnecting per order.
- No LLM/cloud API in tick-to-order path.
- Preload instrument metadata and strategy parameters.
- Incremental feature calculations; avoid full dataframe recomputation per tick.
- Bounded queues with backpressure; drop/mark stale noncritical analytics rather than allow unbounded lag.
- Use monotonic clocks for durations and UTC wall-clock timestamps for audit.
- Measure p50/p95/p99 for feed receive-to-feature, feature-to-signal, signal-to-risk, risk-to-submit, submit-to-ack and submit-to-fill.
- Co-locate services close to provider endpoints where feasible, based on measured latency and availability.
- Start with Python for strategy/research and adapter orchestration. Profile first; move only proven hot components (normalization, book updates, risk checks, routing) to Rust/Go if measurements justify it.
- Do not promise microsecond execution on MT5 or ordinary public exchange APIs. Network, broker, exchange, matching engine, and liquidity dominate.

## 9. Market-specific execution
### MT5 / Forex
- One isolated gateway process per broker terminal/account.
- Windows host/VM runs MT5 terminal and a small gateway agent.
- Agent initiates outbound mutually authenticated connection to Ubuntu.
- Maintain symbol aliases, digits, tick size/value, volume step/min/max, stops level, trading sessions and filling modes per broker.
- Measure tick-to-agent and command-to-ack latency per broker.
- Use broker-supported order types only; reconcile positions and pending orders after reconnect.
- XAUUSD is a priority instrument but contract specs are broker-specific.

### Crypto
- Separate market-data and execution adapters per exchange.
- Prefer WebSocket feeds for trades, quotes and L2 book; REST for metadata, snapshots, reconciliation and recovery.
- Sequence-check book deltas and resnapshot on gaps.
- Spot and futures use distinct account capabilities and risk policies.
- Futures remain disabled by default; enable only after demo testing of leverage, margin, funding, reduce-only, liquidation and contract rules.
- API keys must have withdrawals disabled; separate demo/test credentials from production credentials.

## 10. AI responsibilities
- Fast lane: deterministic features + small locally hosted model where inference latency is measured and bounded.
- Scalping lane: local ML models for scoring/regime classification; deeper AI context may be consumed asynchronously.
- Deep AI: local/cloud LLMs for research, explanations, strategy review and post-trade analysis.
- LLM output is untrusted input: schema validation, allowlisted fields, bounded values, expiry and risk checks.
- Cloud provider outages must not block the fast lane; they must never relax risk controls.
- Model confidence is not a calibrated probability unless validated and calibrated on out-of-sample data.

## 11. Persistence and data model additions
Add to the existing Phase 1 identity foundation:
- `venues`, `instruments`, `symbol_mappings`, `instrument_specs`
- `provider_connections`, `gateway_agents`, `trading_accounts`, `account_capabilities`
- `market_quotes`, `market_trades`, `orderbook_snapshots`, `orderbook_deltas`, `market_candles`
- `feature_snapshots`, `strategy_definitions`, `strategy_versions`, `strategy_runs`, `candidate_signals`
- `risk_profiles`, `risk_limits`, `risk_decisions`, `circuit_breaker_events`
- `execution_intents`, `orders`, `fills`, `positions`, `reconciliation_runs`
- `latency_measurements`, `service_heartbeats`, `audit_events`
Use UTC timestamps, decimal-safe prices/quantities, immutable provider IDs, and retention/partitioning for high-volume tables. Keep hot state in memory/cache; persist durable business events.

## 12. Performance objectives and measurement
These are initial internal engineering objectives, not broker fill guarantees:
- Feature update: p95 < 5 ms on the target host for a bounded workload.
- Local fast model inference: p95 < 20 ms, only if benchmarked on selected hardware.
- Risk decision: p95 < 5 ms for local deterministic checks.
- Internal signal-to-submit processing: p95 < 20 ms excluding provider/network latency.
- Track end-to-end provider feed-to-ack and feed-to-fill separately for each venue/account/instrument.
- Establish baselines before setting hard SLOs; report p50/p95/p99 and dropped/stale event counts.

## 13. Testing requirements
- Deterministic replay from recorded tick/order-book streams.
- Feed disconnect, sequence gap, stale data and out-of-order event tests.
- Duplicate signal and idempotent submission tests.
- Timeout with unknown provider order state; verify reconcile-before-retry.
- Spread widening, slippage, partial fill and rejection simulations.
- Broker symbol-spec mismatch and market-closed tests.
- Futures leverage/margin/funding/reduce-only tests in exchange demo.
- Risk service down, database down, Redis down and event bus down tests.
- Kill switch and restart recovery tests.
- Load tests with realistic multi-instrument feed rates.
- Backtest with fees, spread, slippage, funding, swaps and latency assumptions.
- Walk-forward/out-of-sample evaluation; paper/demo shadow operation before any live approval.

## 14. Implementation roadmap
### F0 — Architecture and baseline
Freeze canonical contracts, instrument list, provider shortlist and target-host measurements.
### F1 — Event/data foundation
Deploy NATS JetStream, market event schemas, provider health and in-memory quote cache.
### F2 — Market adapters
Crypto WebSocket market data + paper adapter; Windows MT5 gateway agent for demo accounts.
### F3 — Fast feature runtime
Incremental quotes, spread, volatility, momentum and (crypto) order-book features.
### F4 — Execution and risk foundation
Order state machine, idempotency, deterministic risk authority, account/portfolio limits, kill switch.
### F5 — Two strategy lanes
Scalping runtime and ultra-fast runtime; shadow signals first, no order submission.
### F6 — Paper/demo execution
Crypto paper/demo orders and MT5 demo orders; reconcile and compare expected vs actual execution.
### F7 — AI hybrid layer
Local fast ML inference; asynchronous local/cloud analyst; model registry and experiment tracking.
### F8 — Backtesting and observability
Tick replay, latency dashboards, execution quality, strategy evaluation and failure drills.
### F9 — Demo acceptance
Run sustained demo campaigns across both markets, verify limits, restart safety and operational runbooks.
### F10 — Separate live-readiness review
Not included in this version. Requires explicit future authorization, independent security review, compliance/provider review and formal acceptance.

## 15. Release gates
No strategy can move from shadow to demo execution without:
1. Correct symbol and contract specification.
2. Reproducible replay and out-of-sample results.
3. Fees/spread/slippage included.
4. Risk limits and kill switch tested.
5. Idempotency and reconciliation verified.
6. Latency and stale-data behavior measured.
7. Demo account test and signed-off operational checklist.

A profitable backtest is not proof of future profitability. The platform must be designed to reject uncertain trades rather than force activity.
