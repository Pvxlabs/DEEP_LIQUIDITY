# Shared Packages

`packages/` contains reusable, explicitly owned code and versioned contracts
with more than one platform consumer. It is not a general utility dump.

Candidate packages include API, WebSocket, and event schemas that must remain
consistent across applications and services. A package must document its owner,
supported consumers, public API, compatibility policy, and test command.

Keep domain logic in its owning service. Shared packages must not depend on an
application or service implementation, and no package is created until a
concrete multi-consumer need is approved by its Linear issue.

## Registered Packages

- `backend-foundation`: shared FastAPI, configuration, and SQLAlchemy setup.
- `market-provider`: exchange-independent market contracts and deterministic
  simulation.
- `exchange-adapter`: contract-only exchange adapter and execution-provider
  boundary, approved by DLQ-070. It contains no adapter or execution runtime.
- `ranking-contract`: Score Engine to Ranking Service aggregation contract,
  approved by DLQ-050 and consumed by DLQ-051 and DLQ-053.
