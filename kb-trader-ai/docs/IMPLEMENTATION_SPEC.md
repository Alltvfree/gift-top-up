# KB Trader AI — Implementation Specification

## 1. Product definition
A self-hosted multi-market AI research, paper-trading, and eventually controlled execution platform. Supported markets are Forex and crypto. The selected configuration is:
- Hybrid AI: local models plus optional cloud providers.
- Ubuntu is the primary application host.
- Forex uses multiple MT5 broker/account gateways.
- Crypto supports spot and futures adapter architecture.
- Initial operation is MT5 demo plus crypto demo/paper.
- Live execution is disabled by default.

## 2. System boundaries
The AI layer produces structured analysis and candidate signals. It cannot access broker credentials or submit orders. The risk service independently authorizes or rejects any candidate. Execution adapters accept only approved, expiring, idempotent execution intents. Each adapter reports broker/exchange acknowledgements and fills; a reconciliation service compares internal state with provider state.

## 3. Services
1. Web UI: Next.js/TypeScript; dashboard, accounts, markets, AI explanations, risk, reports.
2. API: FastAPI; authentication, authorization, configuration, read models, WebSocket.
3. Market data: provider adapters, normalization, validation, timestamp alignment, candle/tick storage.
4. AI analyst: model-provider abstraction; local inference and optional cloud provider; structured outputs.
5. Feature engine: indicators, market structure, volatility, liquidity and regime features.
6. ML engine: training, inference, model registry, evaluation, drift monitoring.
7. Signal engine: combines strategy evidence and model outputs; can return HOLD.
8. Risk engine: position sizing, exposure, margin, daily loss, drawdown, spread, stale-data and circuit-breaker checks.
9. Execution manager: idempotency, order lifecycle, provider routing and reconciliation.
10. MT5 gateway: Windows agent connected outbound to Ubuntu; isolated per broker terminal/account.
11. Crypto adapters: exchange-specific spot and derivatives adapters; futures disabled until separately validated.
12. Backtester: event-driven simulation with fees, spread, slippage, funding, swaps and latency assumptions.
13. Portfolio/reporting: account equity, realized/unrealized P&L, exposure and performance.
14. Observability: structured logs, metrics, alerts, audit trail.

## 4. Standard event contracts
All events include `event_id`, `event_type`, `occurred_at` (UTC), `schema_version`, `source`, `correlation_id`, and payload.
- MarketCandle: venue, instrument_id, timeframe, OHLCV, closed flag.
- MarketTick: venue, instrument_id, bid, ask, last, volume, provider timestamp.
- AnalysisResult: instrument, timeframe, regime, evidence, model versions, expiry.
- CandidateSignal: side or HOLD, entry type, invalidation, stop, targets, score, rationale, expiry.
- RiskDecision: approved/rejected, reason codes, risk amount, max quantity, limits snapshot.
- ExecutionIntent: unique idempotency key, account, instrument, side, quantity, order type, stop, target, expiry, risk decision id.
- ExecutionReport: provider order id, status, fills, fees, timestamps, error code.
Never interpret a model confidence score as a calibrated probability unless independently calibrated.

## 5. Trading safety invariants
- No order without a valid, unexpired risk approval.
- No duplicate submission for the same idempotency key.
- No new order on stale/missing market data.
- No new order if risk service is unavailable.
- Enforce daily loss and exposure limits server-side and persist them across restarts.
- Reconcile broker/exchange positions before enabling new orders after restart.
- Kill switch blocks new orders and supports controlled cancellation/close workflows.
- Secrets are never returned to the frontend or logged.
- Futures use separate permission, leverage, margin and liquidation checks.
- Live mode requires an explicit future release gate and is not implemented in Phase 1.

## 6. Multi-broker model
A provider account is distinct from a user. Each MT5 gateway has a stable agent identity, broker label, terminal/account identity, health heartbeat and capability profile. Gateway communication is outbound mTLS or equivalent signed, short-lived authentication. The Ubuntu backend stores no terminal master password. Per-account routing and symbol metadata are explicit; symbol aliases and contract specifications are broker-specific.

## 7. Hybrid AI model
Provider interface supports local inference (e.g. Ollama or a dedicated model server) and cloud providers behind an allowlisted adapter. Sensitive account data and credentials are never sent to model providers. Model output is schema-validated, bounded, versioned and logged. LLMs explain and synthesize; deterministic code calculates indicators, prices, sizing and risk. Model unavailability degrades to HOLD, not execution.

## 8. Database domains
Identity: users, roles, sessions, api_credentials.
Connectivity: provider_connections, gateway_agents, trading_accounts, account_capabilities.
Market: venues, instruments, symbol_mappings, market_candles, market_ticks.
Intelligence: strategies, strategy_versions, model_registry, model_runs, features, analysis_results, candidate_signals.
Risk: risk_profiles, risk_limits, risk_decisions, circuit_breaker_events.
Execution: execution_intents, orders, fills, positions, trade_ledger, reconciliation_runs.
Research: backtest_runs, backtest_trades, datasets, experiment_runs, model_metrics.
Operations: audit_events, system_events, service_heartbeats, notifications.

Financial quantities use exact decimal/numeric types. All timestamps are UTC. Provider identifiers are retained. Ledger-like fills and audit records are append-only. High-volume market tables are time-partitioned/retained by policy.

## 9. Security
- Argon2id password hashing; short-lived access tokens and refresh-token rotation.
- RBAC and MFA before account management/live capability.
- Secret manager or encrypted-at-rest credential vault; key rotation.
- Private database/cache networks; no public database ports.
- TLS, signed gateway requests, replay protection and rate limits.
- Strict CORS, CSRF protections where cookie auth is used, secure headers.
- Audit events for authentication, configuration, risk and execution.
- Backups encrypted and restore-tested.
- Separate demo and live environments and credentials.
- Exchange keys have withdrawals disabled; futures permissions off until approved.
- No secrets in source control, logs, prompts or browser bundles.

## 10. Deployment topology
Ubuntu Docker host: reverse proxy, web, API, PostgreSQL, Redis, worker services, observability. MT5 terminals run on dedicated Windows machines/VMs with one isolated gateway process per terminal/account. Gateways establish outbound authenticated connections. Crypto adapters run on Ubuntu and connect to exchange APIs. Persistent volumes and off-host encrypted backups are required. Deployments use pinned image versions, health checks and staged migrations.

## 11. Non-functional requirements
- UTC everywhere; deterministic event ordering and idempotency.
- Clear degraded states and fail-closed behavior.
- Metrics for data freshness, queue lag, signal latency, rejected orders, execution latency, reconciliation drift and drawdown.
- Unit, integration, contract, security and simulation tests.
- Reproducible model and strategy versions.
- Documented recovery and restore procedures.

## 12. Phase plan
Phase 1: repository, Docker, API, DB, Redis, auth foundation, dashboard shell.
Phase 2: market-data adapters and normalized instrument/candle schema.
Phase 3: deterministic indicator and feature engine.
Phase 4: AI provider abstraction and ML baseline.
Phase 5: signal contracts and independent risk engine.
Phase 6: MT5 gateway and crypto paper adapters.
Phase 7: event-driven backtesting and walk-forward validation.
Phase 8: dashboard integration, observability and reporting.
Phase 9: demo acceptance testing and failure drills.
Phase 10: security review and production readiness. Live trading is a separate future approval, not part of this build.

## 13. Acceptance gates
No stage is complete without tests. Before demo execution: provider contract tests, symbol/contract validation, duplicate-order tests, restart reconciliation, stale-data tests, risk-limit persistence, kill-switch tests, paper-vs-provider comparison and audit review. Before any live release: independent security review, documented strategy evidence, operational runbooks, explicit user approval and jurisdiction/provider compliance review.
