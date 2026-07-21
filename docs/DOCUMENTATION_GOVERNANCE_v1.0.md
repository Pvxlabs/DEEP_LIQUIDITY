# DEEP//LIQUIDITY Documentation Governance v1.0

## Purpose And Authority

Documentation is an engineering contract. Linear acceptance criteria are the
execution source of truth. Approved architecture, API, data, security, and
ERD specifications define the corresponding contract. This governance document
defines how implementation changes keep those sources synchronized; it does
not authorize an architecture change by itself.

## Documentation Topology

| Area | Purpose | Owner | Required update trigger |
| --- | --- | --- | --- |
| `architecture/` | System and domain ownership map | Architecture owner with domain owners | Service boundary, truth source, data flow, persistence role, or explicit exclusion changes. |
| `api/` | Public/internal API navigation and compatibility rules | API-owning service | Route, request/response schema, WebSocket message, auth context, error, or lifecycle changes. |
| `contracts/` | Shared package registry and consumer compatibility | Contract package owner | Public model, method, event/schema version, error, capability, or declared consumer changes. |
| `adr/` | Durable accepted decisions | Decision owner | Long-lived ownership, trust, storage, event, execution, or compatibility decision. |
| `runbooks/` | Repeatable local engineering workflow | Workflow/tooling owner | Setup, test, verification, migration, or CI-equivalent command changes. |
| Root v1.0 specifications | Approved architecture and product contract | Architecture owner | Explicit approved architecture reconciliation only. |

## Change Rules

The owning Linear issue must identify documentation affected by its change.
Before completion, update the applicable documents together with code and add
verification evidence that covers changed schemas/contracts. At minimum:

- API changes update the API authority/reference, schemas, rejection tests, and
  compatibility plan.
- Immutable event changes update the owning contract, event version/identity,
  ordering/revision, timestamp, provenance, replay impact, and consumer tests.
- Database changes update the ERD or a reconciled persistence reference,
  Alembic migration evidence, ownership, and recovery/rollback implications.
- Service-boundary changes update the architecture index, owner README, trusted
  context/authorization behavior, and any ADR when the boundary is durable.
- Contract changes update the registry, version, owners, consumers,
  compatibility/deprecation plan, and contract verification.

Do not edit a source specification to make an implementation appear compliant.
Reconcile a conflict through an approved Linear decision and an ADR where the
rule is long-lived.

## Ownership Model

- An owning service maintains its public/API behavior, local README, persistence
  behavior, and audit/event semantics.
- A shared package owner maintains public exports, schema versions, declared
  consumers, compatibility rules, and package contract tests.
- Consumers report incompatible changes before adoption; they do not modify an
  owner contract unilaterally.
- The architecture owner maintains cross-domain topology and accepts ADRs with
  affected domain owners.
- Verification ownership remains with the changed component plus
  `tests/verification` for reusable deterministic harnesses. See
  [Verification Framework v1.0](DEEP_LIQUIDITY_Verification_Framework_v1.0.md).

## Versioning Strategy

| Artifact | Version rule |
| --- | --- |
| REST API | Major path version such as `/api/v1`; breaking changes require a new major or approved bridge. |
| Events and schemas | Explicit immutable schema version, event identity, UTC timestamp, ordering/revision, and provenance. Additive fields are compatible only when consumers safely ignore them. |
| Shared packages | Semantic package release; package version and wire schema version are tracked independently. |
| Rules and classifiers | Immutable named version plus digest/provenance where the owner stores or consumes deterministic results. |
| ADRs | Sequential immutable record number. Later decisions supersede; they never rewrite history. |

Removing data, renaming a field, changing a field type, changing an enum
meaning, changing an error/lifecycle semantic, or changing calculation rules
is breaking until an approved compatibility plan proves otherwise.

## Evidence And Known Risk Traceability

Each completed Linear issue records changed documentation, focused commands,
results, and limitations. Cross-domain changes also use the
[Regression Checklist](../tests/REGRESSION_CHECKLIST.md). The CI workflow
executes repository checks but does not prove deployment, capacity, production
readiness, exchange connectivity, or permission for live orders.

Known limitations and future-only boundaries remain explicit in the relevant
contract, ADR, or design document. Current v1 exclusions include deployment
automation, cloud provisioning, exchange credentials, live exchange execution,
and user/marketing documentation.
