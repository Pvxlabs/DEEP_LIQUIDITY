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
