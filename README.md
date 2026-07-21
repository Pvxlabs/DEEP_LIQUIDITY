# DEEP//LIQUIDITY

DEEP//LIQUIDITY is a crypto trading game platform for server-authoritative
competitive gameplay and paper trading. Development Edition v1.0 excludes AWS,
Kubernetes, exchange credentials, real-money trading, and live order execution.

The Development Edition v1.0 working tree contains the React game client,
FastAPI service foundations, server-authoritative game systems, deterministic
market simulation, ranking and tournament foundations, paper trading, shared
contracts, migrations, CI workflows, and local verification frameworks. The
API Gateway composes existing Auth, Game, and Ranking HTTP routes behind a
local JWT-authenticated boundary; the User Service remains a shell. Product
composition remains limited to verified local workflows, with no production or
live-execution runtime.

## Repository Layout

| Path | Ownership |
| --- | --- |
| `apps/` | User-facing applications. The planned web client is React + TypeScript. |
| `services/` | Backend-owned application services. The planned platform runtime uses FastAPI. |
| `packages/` | Versioned, reusable code and contracts shared by more than one owned component. |
| `infrastructure/` | Local development and future deployment definitions. No cloud deployment is present in v1.0. |
| `docs/` | Architecture, API, security, data, and development documentation. |
| `tests/` | Cross-component, contract, integration, and end-to-end tests. |
| `trade-fighter/` | Existing Vite + TypeScript prototype retained as a migration source, not as the platform runtime. |

Each platform directory has a README describing its boundary. Read
[CONTRIBUTING.md](CONTRIBUTING.md) before adding a component.

## Local Development

Use the component-owned entry points and verification commands below:

| Component | Local development | Verification |
| --- | --- | --- |
| Game client in `apps/game` | `npm --prefix apps/game run dev` | `npm --prefix apps/game run typecheck`, `npm --prefix apps/game run test`, `npm --prefix apps/game run build` |
| Python service in `services/<service>` | `uv run --directory services/<service> uvicorn <package>.main:app --reload` | `uv run --directory services/<service> pytest` and the configured formatter/linter |
| Cross-component tests | N/A | command documented by the owning test suite under `tests/` |

Start local PostgreSQL and Redis with `make dev-up`, run service processes with
`make dev`, and verify their health with `make verify`. See
[Developer Workflow](docs/runbooks/developer-workflow.md) for prerequisites and
the explicit local-only configuration boundary.

The backend foundation provides local service shells. Read
[docs/BACKEND_DEVELOPMENT.md](docs/BACKEND_DEVELOPMENT.md) for setup and
configuration. The existing prototype remains separately runnable:

```bash
npm --prefix trade-fighter run dev
npm --prefix trade-fighter run typecheck
npm --prefix trade-fighter run test
npm --prefix trade-fighter run build
```

## Delivery Boundaries

- The client renders server-provided state and submits user intent; it does not
  calculate authoritative game, ranking, price, PNL, or trading results.
- Business logic, audit events, and trust decisions belong to backend services.
- PostgreSQL is the planned business-truth store; Redis is for hot realtime
  state; market-history storage is introduced only by its dedicated issue.
- Game services never access exchange APIs. Future real execution must remain
  isolated behind the Risk Engine, Execution Engine, and Exchange Adapter path.

## Authoritative Documents

The v1.0 specifications are catalogued in [docs/README.md](docs/README.md).
Linear issue requirements and dependencies determine implementation order.
