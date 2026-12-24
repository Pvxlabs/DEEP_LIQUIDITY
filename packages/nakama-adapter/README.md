# DEEP//LIQUIDITY Nakama Adapter Boundary

Implements the replaceable infrastructure adapter contracts defined in
`docs/adr/0005-nakama-integration-boundary.md`:

- `NakamaSessionBroker`: binds canonical `deep_user_id` to separately scoped Nakama sessions and propagates DEEP Auth revocations.
- `NakamaRealtimeAdapter`: delivers server-owned projections in monotonic `state_revision` order; delivery receipts never represent committed gameplay results.
- `NakamaMatchAdapter`: manages operational `deep_session_id <-> match_id` bindings and non-authoritative tick scheduling signals with duplicate/out-of-order absorption.
- `NakamaPresenceAdapter`: tracks room connection presence without mutating DEEP domain tables.

Zero direct Nakama SDK coupling; `InMemoryNakamaAdapter` provides a deterministic conformance reference.
