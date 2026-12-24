# DEEP//LIQUIDITY Nakama Adapter (`packages/nakama-adapter`)

Replaceable infrastructure adapter boundary implementing **ADR-0005**:

- **Protocols (`protocols.py`)**: `NakamaSessionBroker`, `NakamaRealtimeAdapter`, `NakamaMatchAdapter`, `NakamaPresenceAdapter`.
- **Invariants (`contracts.py`)**: `deep_user_id` remains canonical; `NakamaSessionGrant.replaces_deep_auth` is always `False`; `DeliveryReceipt.committed_gameplay_result` is always `False`; `TickScheduleSignal.authoritative` is always `False`.
- **Implementations**:
  - `InMemoryNakamaAdapter` (`memory.py`): deterministic local reference implementation for tests and offline development.
  - `NakamaRuntimeAdapter` (`runtime.py`): live Nakama v2 HTTP / gRPC-Gateway runtime adapter (`/v2/account/authenticate/custom`, `/v2/session/logout`, and S2S `/v2/rpc/{id}?http_key=...&unwrap`).
