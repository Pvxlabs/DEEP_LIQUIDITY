# ADR 0004: Simulation and Live Execution Separation

- Status: Accepted
- Date: 2026-07-22
- Owners: Paper Trading Service for simulation; future Risk Engine, Execution Engine, and Exchange Adapter owners for live execution
- Related Linear issues: DLQ-060 through DLQ-071

## Context

Paper trading must be safe, deterministic, and independently evolvable. Live
execution has credential, safety, idempotency, risk, and external-venue
requirements that simulation does not satisfy.

## Decision

Paper Trading Service is the sole owner of virtual accounts, simulated order
execution, trades, positions, and PNL. `packages/exchange-adapter` remains a
contract-only external boundary with no simulation provider. A future live
request must flow through `Risk Engine -> Execution Engine -> Exchange Adapter
-> Exchange`; unknown risk state rejects execution and no live execution uses
the paper-trading authority.

## Consequences

No component may introduce exchange credentials, real orders, or a live adapter
without a dedicated approved issue, security review, durable audit design, and
execution verification. Simulation tests remain local and deterministic. This
separation costs explicit future integration work but prevents paper-trading
assumptions from becoming a real-money execution path.
