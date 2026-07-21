# DEEP//LIQUIDITY Regression Checklist

Run this checklist locally before declaring a cross-domain change verified. A
passing local suite proves only the listed contracts and behavior; it does not
establish production readiness or authorize real trading.

## Foundation

- [ ] Run `make verify-framework` for deterministic fixture, contract, replay,
  and scenario validation.
- [ ] Run the focused package or service suite for every changed owner.
- [ ] Confirm no test uses production infrastructure, exchange credentials,
  real funds, wall-clock time, random identifiers without a recorded seed, or
  client-authoritative state.

## Migrations And Persistence

- [ ] Start local dependencies with `make dev-up`.
- [ ] Set `TEST_DATABASE_URL` to a local disposable PostgreSQL URL.
- [ ] For each changed migration chain, verify `upgrade head`, `downgrade`, and
  `upgrade head` again on a clean disposable database.
- [ ] Verify component fixtures create and drop isolated databases, with no
  dependency on the shared development database.

## API And Contract Boundaries

- [ ] Execute endpoint, authentication/context, and error-contract tests for
  changed public or internal APIs.
- [ ] Run Market Provider, Exchange Adapter, and Ranking Contract verification.
- [ ] Confirm request schemas reject untrusted client authority, unknown fields,
  invalid timestamps, and invalid enum/lifecycle values.
- [ ] Confirm versioned event schemas preserve required event identity,
  ordering/revision, timestamps, source digest, and provenance fields.

## Determinism And Replay

- [ ] Use a deterministic clock and recorded seed for every generated event.
- [ ] Replay the same immutable event sequence twice and compare state digests.
- [ ] Reject duplicate event identities, non-contiguous sequence/revision, stale
  source data, and missing required terminal events where the owner requires
  them.
- [ ] Verify immutable ledgers, score inputs, ranking source digests, and
  portfolio/replay snapshots cannot be silently overwritten.

## User Identity To Ranking

- [ ] Registration, authentication, and user identity context are validated by
  Auth Service tests.
- [ ] Game Session, Score, Achievement, and Replay inputs are validated by Game
  Service tests using server-produced events only.
- [ ] Ranking consumes only verified completed-session contributions and retains
  deterministic period, source-digest, and tie-break behavior.

## Paper Trading To PNL

- [ ] Virtual account balances are server-created and duplicate protection is
  tested.
- [ ] Order lifecycle, execution provenance, ledger entries, and cancellation
  are tested through the Paper Trading Service.
- [ ] Position, realized/unrealized PNL, mark-price ordering, and portfolio
  replay determinism are tested with normalized market inputs.

## Deferred

The verification framework does not add cloud testing, production monitoring,
load testing, performance testing, exchange connectivity, or real-order tests.
Repository CI runs the local-equivalent automated checks defined by M09.
