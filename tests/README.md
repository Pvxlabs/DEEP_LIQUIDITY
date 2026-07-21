# Tests

`tests/` is for test suites that exercise contracts or behavior across a single
component's local test boundary. Component-owned unit tests remain with the
application, service, or package that owns the code.

Use this directory for:

- contract tests for versioned HTTP, WebSocket, and event schemas;
- integration tests spanning service-owned persistence or local dependencies;
- end-to-end tests across a supported local platform path; and
- reusable fixtures that cannot belong to a single component.

Tests must be deterministic, own their data setup and cleanup, and never use
exchange credentials, real funds, or production infrastructure. Each suite must
document its prerequisites and executable command before it is added.

## Verification Framework

`verification/` contains local, reusable fixtures for deterministic time,
immutable event identity, isolated database URL derivation, scripted provider
mocks, contract checks, replay state digests, and registered regression paths.
It contains no production runtime behavior or exchange implementation.

Run the framework with:

```bash
cd tests
uv sync --all-groups
uv run pytest
uv run ruff check verification
```

See `REGRESSION_CHECKLIST.md` for migration, contract, event, replay, user
identity-to-ranking, and paper-trading-to-PNL verification steps.

## End-To-End Regression Framework

`e2e/` verifies supported local product journeys across Auth, Game, Ranking,
Tournament, and Paper Trading persistence boundaries. It runs against a fresh,
disposable PostgreSQL database and never contacts an exchange or production
service.

Start local PostgreSQL, export an explicit disposable `TEST_DATABASE_URL`, and
run:

```bash
make verify-e2e
```

See [End-to-End Regression Framework v1.0](../docs/DEEP_LIQUIDITY_End_to_End_Regression_Framework_v1.0.md)
for scenarios, fixtures, evidence, and failure diagnosis.
