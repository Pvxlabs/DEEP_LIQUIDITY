# DEEP//LIQUIDITY Risk Engine Design v1.0

## Status And Scope

**Status:** design-only artifact for `PVX-1320 / DLQ-071`.

**Owner:** the future Risk Engine and Execution Engine boundary.

**Source specifications:**

- `DEEP_LIQUIDITY_System_Architecture_v1.0.md`
- `DEEP_LIQUIDITY_API_Specification_v1.0.md`
- `DEEP_LIQUIDITY_Security_Risk_Specification_v1.0.md`
- `DEEP_LIQUIDITY_Data_Architecture_v1.0.md`
- `DEEP_LIQUIDITY_Database_Schema_ERD_v1.0.md`

This document defines the future safety boundary that evaluates a trusted order
intent before any execution work begins. It does not create a service, API,
database table, migration, runtime contract package, execution provider,
credential flow, exchange connection, or live order path.

## 1. Canonical Flow And Boundary

The only permitted future real-trading flow is:

```text
Order Intent
    -> Risk Engine
    -> Execution Engine
    -> Exchange Adapter
    -> Exchange
```

`ALLOW` is an authorization to hand one specific request to the **Execution
Engine**. It is not permission for a caller to invoke an `ExchangeAdapter` or
an `ExecutionProvider` directly. The Execution Engine is responsible for
selecting and invoking the future provider implementation behind its own
boundary. This preserves the system architecture rule that all real orders
pass through Risk Engine, Execution Engine, and Exchange Adapter in that order.

### Risk Engine Responsibilities

- Evaluate an authenticated, normalized order intent against a selected,
  versioned risk policy and trusted server-side context.
- Produce one deterministic `RiskDecision` with explainable rule outcomes.
- Fail closed when evidence, policy, integrity, audit, or engine health cannot
  be established.
- Create the future audit events and durable decision record before Execution
  Engine receives an approval.
- Bind an approval to the exact request, policy, normalized inputs, and expiry
  so that it cannot be reused for another order.

### Risk Engine Non-Responsibilities

- It does not accept an unauthenticated client request or expose a public
  order API.
- It does not execute, cancel, amend, or query exchange orders.
- It does not connect to exchanges, hold API keys, or read credential secrets.
- It does not create market prices, manage portfolio state, calculate PNL, or
  mutate positions.
- It does not decide exchange routing or bypass the Execution Engine.
- It does not implement liquidation, funding, or margin accounting; it only
  evaluates trusted snapshots and policy constraints supplied by their owning
  future domains.

### Ownership

| Concern | Future owner | Risk Engine role |
| --- | --- | --- |
| Request authentication and signing verification | API Gateway / Trading Ingress | Consumes verified identity and integrity evidence only. |
| Account credentials and permission binding | Exchange Gateway | Consumes permission status; never receives credentials. |
| Balances, portfolio, positions, and reservations | Portfolio Service / account domain | Consumes trusted, versioned snapshots only. |
| Market reference data | Market Data Service | Consumes freshness-qualified reference only. |
| Risk policy and decision | Risk Engine | Owns evaluation, policy selection, and explainability. |
| Dispatch, idempotent execution, and provider selection | Execution Engine | Receives only an unexpired `ALLOW` decision. |
| External normalization and venue transport | Exchange Adapter | Has no direct caller relationship with Risk Engine. |

Game Service, Ranking Service, and the React client never participate in this
flow or receive permission to call the Risk Engine for real execution.

## 2. Future Risk Request Contract

The future semantic interface is:

```text
RiskEngine.evaluate(RiskRequest) -> RiskDecision
```

This notation defines a boundary only. It is not a Python interface, API
endpoint, message schema, or implementation commitment.

`RiskRequest` is assembled server-side after authentication and request-signing
verification. The caller supplies an order intent, but no client-supplied
balance, position, mark price, permission, counter, or risk value is trusted.

| Input area | Required future fields | Trusted producer and requirements |
| --- | --- | --- |
| Request identity | `request_id`, `client_order_id`, authenticated `user_id`, server receive time, idempotency key | Trading Ingress. `request_id` is globally unique and immutable. |
| Request integrity | signing scheme/version, signature verification result, nonce or timestamp validation result, principal binding | Trading Ingress. The Risk Engine receives only `VERIFIED`; absent, failed, expired, or replayed evidence is a rejection. |
| Account context | `account_id`, account status, venue reference, permitted product scopes, permission status, account-context version | Account and Exchange Gateway boundaries. No API key, secret, passphrase, or credential material is included. |
| Order intent | symbol, product type, side, order type, quantity, limit/trigger values, time-in-force, reduce-only flag | Normalized at Trading Ingress. The future `OrderRequest` from DLQ-070 is a candidate envelope, subject to a separate versioned contract. |
| Portfolio context | currency balances, available collateral, reserved funds, equity, used margin, account exposure, snapshot timestamp and source revision | Portfolio owner. Values must identify their source and freshness. |
| Position context | open quantity, pending quantity, notional exposure, side, average entry, symbol and account aggregate exposure, snapshot timestamp and revision | Portfolio / position owner. Pending orders must be included so a new order cannot evade limits. |
| Market reference | trusted reference price, source timestamp, source sequence, freshness state, market-data version | Market Data Service. Risk Engine does not create or repair a price. |
| Frequency context | matching request count, window start/end, counter revision, prior decision state | Risk-control projection. Missing or stale counters fail closed. |
| Policy selection | `risk_policy_version`, policy digest, effective-time evidence, policy scope | Risk policy registry. The policy must be active for the request time and account/product scope. |

Every context snapshot must be canonicalized before evaluation. The future
record carries an `input_digest` computed from the canonical request, policy
digest, and source versions. The same policy version plus the same canonical
inputs must return the same decision, score, violations, and explanations.

## 3. Future Risk Decision Contract

The future `RiskDecision` is an immutable, server-created authorization result.
It is distinct from game-score `risk_score` fields and has no gameplay or
ranking role.

| Field | Meaning |
| --- | --- |
| `risk_decision_id` | Unique server identifier for this evaluation. |
| `request_id` | Exact request evaluated; no decision may authorize another request. |
| `decision` | One of `ALLOW`, `REJECT`, or `REVIEW`. |
| `risk_score` | Deterministic policy-defined value from 0 through 100, where 0 is lowest assessed risk. The policy records the calculation inputs and thresholds. |
| `risk_policy_version` | Immutable policy identifier used for evaluation. |
| `policy_digest` | Digest of the exact policy content, preventing an identifier from hiding changed rules. |
| `violations` | Ordered rule outcomes that block or require review, including rule id, severity, code, evidence references, and safe message. |
| `explanations` | Ordered human- and operator-readable decision reasons without credentials or sensitive account values. |
| `input_digest` | Digest of canonical request and trusted context versions. |
| `created_at` | Server UTC evaluation time. |
| `approval_expires_at` | Required only for `ALLOW`; prevents stale authorization reuse. |

### Decision Semantics

| Decision | Meaning | Execution Engine behavior |
| --- | --- | --- |
| `ALLOW` | All required checks passed, input evidence is trusted and fresh, audit durability is confirmed, and score is within the active policy threshold. | May accept the bound request before `approval_expires_at`; it must verify request id, input digest, policy version, and decision integrity again. |
| `REJECT` | One or more hard rules failed, evidence is invalid or unknown, or a required control failed. | Must not dispatch, retry as a new order, or call an adapter. |
| `REVIEW` | A policy explicitly requires a human or controlled operational review even though no fail-closed condition is present. | Must not dispatch. A future reviewed approval creates a new immutable decision; it never mutates this one. |

`REVIEW` is not a fallback for unavailable data, engine errors, policy lookup
failure, signing failure, or audit failure. Those states are `REJECT`.

## 4. Risk Rule Catalog

Policies define the numerical threshold, product applicability, severity,
rounding method, and evidence freshness for each rule. This document defines
the required rule categories, not live values or an active policy.

| Rule category | Required evaluation | Typical hard outcome |
| --- | --- | --- |
| Position limits | Project post-order symbol, side, account, and correlated exposure using current plus pending quantity. Compare with account/product policy limits. | `REJECT` when projected exposure exceeds a limit or position evidence is unknown. |
| Balance checks | Calculate required order reserve and fees from trusted market/reference data and compare with available balance after reservations. | `REJECT` for insufficient balance, stale balance, or an unavailable reference needed for the calculation. |
| Leverage rules | Evaluate projected notional against permitted leverage for account status, product, and symbol. | `REJECT` when projected leverage exceeds policy or collateral evidence is incomplete. |
| Margin rules | Validate initial and maintenance margin requirements, buffer requirements, and post-order margin ratio using a portfolio-provided snapshot. | `REJECT` for insufficient margin, unsafe ratio, unavailable margin inputs, or unsupported product semantics. |
| Frequency controls | Count accepted, rejected, and pending requests in policy-defined windows by account, user, symbol, and idempotency identity. | `REJECT` for a limit breach, replay, duplicate idempotency conflict, stale counter, or missing counter. |
| Symbol permissions | Verify the symbol and product are normalized, enabled by policy, permitted for the account and venue, and supported by the future execution surface. | `REJECT` for unlisted, disabled, unsupported, or unauthorized symbols/products. |
| Request integrity | Verify trusted ingress marked the authenticated request and signing evidence valid and unreplayed. | `REJECT` for any missing, failed, expired, or mismatched evidence. |
| Operational safety | Confirm policy availability, engine health, audit availability, decision-store availability, and source freshness. | `REJECT` for any unknown or failed dependency. |

Rules run in a documented stable order. All applicable outcomes are retained in
`violations` and `explanations`; evaluation must not hide later failures merely
because an earlier rule rejected the request. A policy may designate a
non-blocking observation for `REVIEW`, but no soft observation can override a
hard rejection or fail-closed condition.

## 5. Fail-Closed Policy

The Risk Engine is a safety gate, not an availability optimization. Unknown
risk state always rejects execution.

| Condition | Required future decision | Dispatch permitted |
| --- | --- | --- |
| Active policy missing, invalid, expired, or digest mismatch | `REJECT` | No |
| Request signing/identity evidence absent, invalid, expired, or replayed | `REJECT` | No |
| Account disabled or exchange permission status unsafe | `REJECT` | No |
| Balance, position, portfolio, frequency, or market context stale or unavailable | `REJECT` | No |
| Rule evaluation error, timeout, arithmetic overflow, or unsupported product | `REJECT` | No |
| Audit or future decision-record durability cannot be confirmed | `REJECT` | No |
| A hard policy violation occurs | `REJECT` | No |
| Explicit manual-review policy condition with otherwise complete evidence | `REVIEW` | No |
| All required checks pass | `ALLOW` | Only through Execution Engine |

Future retries must preserve the original client idempotency key and produce a
new server request evaluation only when ingress has determined the original
request did not complete. An execution timeout or an unknown exchange outcome
is an Execution Engine reconciliation problem; Risk Engine must not assume an
order was absent and issue an unconstrained replacement.

## 6. Policy Versioning And Determinism

Each evaluation selects one immutable `risk_policy_version` in the form
`risk-policy/v<major>.<minor>.<patch>` plus a content `policy_digest`.

- **Major** versions may change decision semantics, required inputs, or hard
  safety boundaries.
- **Minor** versions may add compatible rules or change policy thresholds with
  explicit approval and staged activation.
- **Patch** versions may correct non-semantic policy metadata only. A threshold
  or rule change requires at least a minor version.

A future policy registry must retain every previously active policy, effective
time interval, author/approver identity, change reason, approval record, and
content digest. Policies cannot be edited in place. Rollback is an audited
activation of an earlier immutable version, not an overwrite.

Selection uses server UTC receive time, account scope, venue/product scope,
and policy effective interval. Ambiguous or overlapping active policies reject
the request. The exact version and digest are included in the decision, audit
events, and future persistence record.

To remain deterministic, implementations must use canonical decimal arithmetic,
defined rounding at each rule boundary, a single server clock, ordered rule
evaluation, and source revisions rather than arrival order. Policy evaluation
may not use client timestamps, client balances, or non-versioned defaults.

## 7. Future Audit Design

The future audit trail is immutable and must never include credentials, raw
request signatures, API keys, secrets, passphrases, or unnecessary sensitive
portfolio values. Events reference stored/digested evidence instead.

| Event | When emitted | Required fields |
| --- | --- | --- |
| `RISK_CHECK_REQUESTED` | Trusted request reaches the Risk Engine boundary. | `event_id`, `request_id`, account reference, actor/principal reference, request digest, signing verification result, received timestamp. |
| `RISK_CHECK_COMPLETED` | Evaluation ends for any decision. | `event_id`, `risk_decision_id`, `request_id`, decision, risk score, policy version/digest, input digest, ordered rule outcomes, timestamp. |
| `RISK_APPROVED` | An `ALLOW` decision has been durably recorded. | `event_id`, `risk_decision_id`, `request_id`, approval expiry, policy version/digest, execution-bound authorization digest, timestamp. |
| `RISK_REJECTED` | A `REJECT` decision has been durably recorded. | `event_id`, `risk_decision_id`, `request_id`, policy version/digest, violation codes, safe explanations, timestamp. |

`REVIEW` generates `RISK_CHECK_REQUESTED` and `RISK_CHECK_COMPLETED`, but not
`RISK_APPROVED`. Any later human decision is a new audit event and a new
immutable risk decision linked by `supersedes_risk_decision_id` in the future
record. Execution Engine can act only on the new `ALLOW` record.

Before an `ALLOW` reaches Execution Engine, the future implementation must
confirm durable decision/audit recording through an atomic outbox or an
equivalent transactional mechanism. If that confirmation is unavailable, the
result is `REJECT` and no dispatch occurs.

## 8. Future Persistence Contract

`risk_decision_records` is a **future PostgreSQL business-truth projection**.
It is documented here only. DLQ-071 does not create a model, table, migration,
repository, Alembic revision, or database test.

| Field | Future constraint and purpose |
| --- | --- |
| `id` | UUID primary key for `risk_decision_id`. |
| `request_id` | Non-null, unique request binding for idempotent evaluation. |
| `client_order_id` | Non-null client idempotency reference; indexed with account context. |
| `account_id` | Non-null account reference; no credential material. |
| `user_id` | Non-null authenticated principal reference. |
| `decision` | Non-null enum: `ALLOW`, `REJECT`, or `REVIEW`. |
| `risk_score` | Non-null decimal constrained to 0 through 100. |
| `risk_policy_version` | Non-null immutable policy identifier. |
| `policy_digest` | Non-null digest of exact policy content. |
| `input_digest` | Non-null digest of canonical request and trusted source revisions. |
| `violations` | Non-null immutable structured rule-outcome list. |
| `explanations` | Non-null immutable safe explanation list. |
| `approval_expires_at` | Required for `ALLOW`; null for `REJECT`; review expiry follows future review policy. |
| `audit_event_id` | Non-null correlation to the completed audit event. |
| `supersedes_risk_decision_id` | Nullable link to an earlier `REVIEW` record; never mutates the earlier record. |
| `created_at` | Non-null server UTC time. |

The future table is append-only. Corrections, retries, and review outcomes
create a new record; they never update decision, score, violations, policy,
or input evidence in an existing record. Required indexes are `request_id`,
`account_id + created_at`, `user_id + created_at`, `client_order_id + account_id`,
and `risk_policy_version + created_at`. Retention and access controls must be
defined with the future security and data-governance milestone.

## 9. Future Implementation Gates

No implementation may begin from this document alone. The future implementation
issue must first approve:

1. The service owner, public/internal transport, and request-signing contract.
2. The authoritative owners and freshness budgets for account, portfolio,
   position, frequency, and market snapshots.
3. Concrete policy values, approval workflow, policy registry access controls,
   and migration plan.
4. Durable audit/outbox behavior and failure recovery semantics.
5. Execution Engine verification of an `ALLOW` decision and idempotent dispatch
   behavior.
6. Security review covering credentials, least privilege, withdrawal-disabled
   exchange permissions, monitoring, alerting, and incident response.
7. Deterministic unit, integration, failure-injection, replay, and no-dispatch
   acceptance tests in the future runtime issue.

## Verification And Known Limitations

Verification for DLQ-071 is documentation review against the source
specifications and Linear acceptance criteria only. No runtime tests are
created or executed because no runtime exists.

Local verification commands for this design artifact:

```bash
git diff --check
rg -n "Risk Engine|Execution Engine|risk_decision_records|RISK_CHECK_REQUESTED" \
  docs/DEEP_LIQUIDITY_Risk_Engine_Design_v1.0.md
```

Known limitations are intentional: there is no active policy, policy registry,
risk score implementation, account binding, request signing implementation,
market/portfolio integration, persistence, audit producer, Execution Engine,
adapter implementation, or live execution capability.
