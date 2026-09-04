# Documentation

`docs/` contains the authoritative project specifications and implementation
documentation. Read the applicable documents before changing architecture,
interfaces, data ownership, security controls, or persistence design.

## Documentation System

| Area | Use it for |
| --- | --- |
| [architecture/](architecture/README.md) | Domain ownership, service boundaries, truth sources, and architecture navigation. |
| [api/](api/README.md) | API authority, owner map, and compatibility rules. |
| [contracts/](contracts/README.md) | Shared package versions, consumers, and compatibility records. |
| [adr/](adr/README.md) | Accepted long-lived technical decisions. |
| [runbooks/](runbooks/README.md) | Local setup, verification, and migration workflows. |
| [Documentation Governance v1.0](DOCUMENTATION_GOVERNANCE_v1.0.md) | Required documentation updates, ownership, versioning, and evidence rules. |

## V1.0 Specifications

- `DEEP_LIQUIDITY_Development_Edition_v1.0_Acceptance_Review.md`: dated M09
  architecture acceptance decision, evidence, limitations, and v1.1 actions.

- `DEEP_LIQUIDITY_System_Architecture_v1.0.md`: service layers and the
  market/risk/execution separation.
- `DEEP_LIQUIDITY_Data_Architecture_v1.0.md`: storage roles, event direction,
  and market-data pipeline.
- `DEEP_LIQUIDITY_API_Specification_v1.0.md`: external APIs and internal
  service/event direction.
- `DEEP_LIQUIDITY_Security_Risk_Specification_v1.0.md`: credential, audit,
  client-trust, and risk requirements.
- `DEEP_LIQUIDITY_Database_Schema_ERD_v1.0.md`: planned persistence model.
- `DEEP_LIQUIDITY_Engineering_Roadmap_v1.0.md`: phased delivery outline.
- `DEEP_LIQUIDITY_Risk_Engine_Design_v1.0.md`: DLQ-071 design-only risk
  boundary, future policy/decision contract, and no-live-execution gates.
- `DEEP_LIQUIDITY_Verification_Framework_v1.0.md`: DLQ-080 local deterministic
  verification layers, fixtures, replay digest, and regression policy.
- `DEEP_LIQUIDITY_CI_Pipeline_v1.0.md`: DLQ-081 GitHub Actions verification
  workflows, migration drift checks, local reproduction, and failure diagnosis.
- `DEEP_LIQUIDITY_End_to_End_Regression_Framework_v1.0.md`: DLQ-084 local
  cross-domain journey verification, deterministic fixture design, expected
  evidence, and failure diagnosis.
- `DEEP_LIQUIDITY_API_Gateway_Authentication_Routing_v1.0.md`: DLQ-085
  Gateway JWT boundary, signed trusted context, composed Auth/Game/Ranking
  routes, verification, and remaining deployment controls.
- `DEEP_LIQUIDITY_Nakama_Integration_Boundary_v1.0.md`: proposed Production
  Readiness boundary for replaceable Nakama session, realtime, presence, room,
  and multiplayer infrastructure without transferring DEEP identity, game,
  tick, data, score, replay, trading, ranking, risk, or execution authority.
- `DEEP_LIQUIDITY_Nakama_Integration_Roadmap_v1.0.md`: proposed sequencing,
  Production Readiness Epic mapping, N01-N05 planning structure, dependencies,
  readiness gates, risks, and implementation-order recommendation. It creates
  no Linear issues and authorizes no implementation.
- `BACKEND_DEVELOPMENT.md`: local FastAPI foundation, configuration, tests, and
  deferred Alembic scope.

The requested `Monorepo Engineering Structure v1.0` document is not currently
present in this checkout or attached to the Linear project. `DLQ-001` records
the resulting bootstrap conventions in the root README, CONTRIBUTING guide,
and directory READMEs without changing the documented platform architecture.

Implementation documents must state their scope, owner, source specifications,
local verification commands, and known limitations. Linear issues remain the
execution source of truth.
