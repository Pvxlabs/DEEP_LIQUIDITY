# DEEP//LIQUIDITY Verification Framework v1.0

## Status And Scope

**Status:** local verification foundation for `PVX-1321 / DLQ-080`.

**Owners:** every component owner tests its domain; `tests/verification` owns
only reusable deterministic harnesses and cross-domain scenario definitions.

**Source specifications:**

- `DEEP_LIQUIDITY_System_Architecture_v1.0.md`
- `DEEP_LIQUIDITY_Data_Architecture_v1.0.md`
- `DEEP_LIQUIDITY_API_Specification_v1.0.md`
- `DEEP_LIQUIDITY_Security_Risk_Specification_v1.0.md`
- `DEEP_LIQUIDITY_Database_Schema_ERD_v1.0.md`
- `DEEP_LIQUIDITY_Risk_Engine_Design_v1.0.md`

The platform relies on immutable events, server-authoritative state,
deterministic calculations, and replayable provenance. Verification therefore
tests state ownership, contract compatibility, event ordering, and replay
digests in addition to ordinary unit behavior.

This framework issue creates no CI/CD pipeline, cloud test environment,
production test, performance test, load test, exchange connection, or
real-fund workflow. M09 separately adds repository CI workflows documented in
`DEEP_LIQUIDITY_CI_Pipeline_v1.0.md`.

## 1. Verification Architecture

```text
Reusable Verification Harness
    -> Component Unit Tests
    -> Shared Contract Verification
    -> Local Service Integration Tests
    -> Deterministic Replay Verification
    -> Cross-Domain Regression Checklist
```

| Layer | Owner | Purpose | Required properties |
| --- | --- | --- | --- |
| Reusable harness | `tests/verification` | Clock, events, database naming, provider doubles, canonical digest helpers. | Local only, no network, explicit seed/time. |
| Component unit tests | Owning package/service | Business rules, models, state transitions, and input validation. | Fast, isolated, deterministic. |
| Contract verification | Contract package plus consumer tests | Verify structural protocols and validated model outputs across package boundaries. | Version-aware, no exchange-specific payload. |
| Integration tests | Owning service | Migrations, persistence, local dependencies, and authoritative flows. | Isolated disposable PostgreSQL database; opt-in through `TEST_DATABASE_URL`. |
| Replay verification | Owner of an immutable event stream | Fold identical ordered events twice and compare canonical state digests. | Event identity, contiguous ordering, timezone-aware timestamps, stable digest. |
| Regression scenarios | Component owners with this checklist | Coordinate existing focused suites across an approved cross-domain path. | Evidence-based; no claim of a production end-to-end environment. |

Component-owned tests remain in their package or service. This framework must
not import service internals into shared production packages or move domain
logic into `tests/`.

## 2. Fixture Design

The local harness provides these pytest fixtures:

| Fixture | Purpose | Constraint |
| --- | --- | --- |
| `deterministic_clock` | Monotonic UTC timestamps from a fixed start and step. | Never read the wall clock in deterministic tests. |
| `fixed_timestamp` | Shared fixed UTC instant for simple contract tests. | Reject naive timestamps in owner contracts. |
| `event_factory` | UUIDv5 identity, monotonically increasing sequence, immutable deep-frozen payload. | Event type and payload are canonicalized before identity generation. |
| `database_isolation` | Derives a disposable per-run database name and URL. | It never connects; each service still owns guarded create/drop/migration fixtures. |
| `provider_mock` | Ordered scripted provider response/call log. | It has no network behavior and raises when a script is exhausted. |

Existing service `conftest.py` files create and remove a fresh PostgreSQL
database for each integration test. They remain the only place that opens a
database connection. The reusable helper standardizes naming and URL derivation
without taking ownership of a service's migration lifecycle.

## 3. Contract Verification

The framework provides two boundary checks:

- `assert_protocol_implementation` validates a `@runtime_checkable` protocol
  without tying a consumer to an implementation class.
- `assert_model_contract` validates that an output is the expected versioned
  contract-model type.

Current coverage:

| Contract | Verification target | Boundary rule |
| --- | --- | --- |
| `MarketProvider` | `SimulationMarketProvider` reference implementation | Consumers receive normalized market contracts only. |
| `ExchangeAdapter` | Test-local structural stub only | No adapter, execution provider, credential flow, or real order runtime is added. |
| `RankingComputation` | Deterministic `aggregate_ranking` output | Ranking accepts validated score provenance, not client scores. |

Future implementations add contract verification in their owning component
before integration. The test suite must never turn a test double into a
deliverable exchange or execution provider.

## 4. Replay Verification

The generic replay harness verifies:

```text
Immutable Event Sequence
    -> Strict sequence validation
    -> First reducer fold
    -> Canonical State Digest
    -> Second reducer fold
    -> Same State Digest
```

Event identities must be unique, sequences must be contiguous from one, and
timestamps must be timezone-aware. The harness does not sort events; event
producers must supply the authoritative order. It canonicalizes mappings,
dataclasses, UUIDs, UTC timestamps, decimals, enums, and sets before computing
SHA-256 digests.

Owner replay tests must add domain invariants beyond this generic guard: game
replay validates state revisions and required terminal/score events; portfolio
replay validates immutable trade-ledger provenance and market ordering.

## 5. Cross-Domain Regression Scenarios

The framework prepares, but does not falsely automate, these paths:

| Scenario | Ordered flow | Evidence owners |
| --- | --- | --- |
| User identity to ranking | Registration -> Authentication -> Game Session -> Score -> Achievement -> Ranking | Auth Service, Game Service, Ranking Contract, Ranking Service. |
| Paper trading to PNL | Account -> Order -> Execution -> Trade Ledger -> Portfolio -> PNL | Market Provider and Paper Trading Service. |

Each scenario is registered in `tests/verification/scenarios.py`. Its commands
remain focused component commands. The executable local integration coverage
for the supported persisted-state journeys is defined separately in
[End-to-End Regression Framework v1.0](DEEP_LIQUIDITY_End_to_End_Regression_Framework_v1.0.md).

## 6. Test Conventions And Regression Policy

- Tests own setup and cleanup. No production database, Redis, exchange API key,
  real fund, or production endpoint is permitted.
- Client input is never a source of expected server truth. Assertions use
  server-produced events, database records, normalized market contracts, and
  policy versions/provenance where applicable.
- Test clocks and seeds are explicit. Random data is allowed only when its seed
  or generated identity is captured in failure output and cannot affect the
  expected result.
- Immutable event records, ledger rows, decisions, and snapshots are asserted
  as append-only. Changes create a new record, not a silent overwrite.
- Changes to API, WebSocket, or event schemas require a contract test and
  rejection coverage for unknown/invalid client fields.
- Changes to a migration chain require a clean local `upgrade`, `downgrade`,
  and `upgrade` verification before the owning issue closes.
- A local passing suite proves the tested behavior only. It does not prove
  production readiness, capacity, availability, or permission to trade live.

The detailed operator checklist is [REGRESSION_CHECKLIST.md](../tests/REGRESSION_CHECKLIST.md).

## 7. Local Execution Commands

```bash
make verify-framework
```

Equivalent focused framework commands:

```bash
cd tests
uv sync --all-groups
uv run pytest
uv run ruff check verification
```

Run a component's own suite in its directory. For example:

```bash
cd packages/market-provider && uv run pytest
cd packages/exchange-adapter && uv run pytest
cd packages/ranking-contract && uv run pytest
cd services/game-service && uv run pytest
cd services/paper-trading-service && uv run pytest
```

Integration suites require local PostgreSQL and an explicit disposable
`TEST_DATABASE_URL`; tests skip when it is absent. Start local dependencies
with `make dev-up`, load local test configuration, and then run the relevant
service suite. Do not point `TEST_DATABASE_URL` at a shared or production
database.

## Known Limitations

- Repository CI workflows exist under `.github/workflows`; there is no cloud
  deployment, production test environment, or verified branch-protection state.
- Cross-domain scenarios are a regression plan plus focused test entry points,
  while `tests/e2e` owns the local persisted-state journey coverage. Neither
  suite is a deployed, public product end-to-end test.
- Database isolation derives names/URLs; service-owned fixtures retain actual
  create/drop and migration authority.
- The generic replay harness verifies sequence and digest determinism, not a
  domain's business state rules.
- Performance, load, exchange-connectivity, and live-trading verification are
  intentionally out of scope.
