# Development Guidelines

## Scope And Ownership

Follow the current Linear issue and its milestone dependency order. Do not add
cloud deployment, Kubernetes, exchange credentials, live orders, or real-money
features to Development Edition v1.0.

Keep deployable applications in `apps/` and backend runtimes in `services/`.
Place reusable, independently owned code or versioned contracts in `packages/`.
Do not create a shared package for code with only one consumer.

`trade-fighter/` is a retained prototype and migration source. Changes there
must follow its own README and SPEC constraints; it is not an import source for
new platform code.

## Language And Package Conventions

- Web applications use TypeScript and React. Keep browser-only dependencies in
  the owning application.
- Backend services use Python and FastAPI. Keep service-owned dependencies and
  runtime configuration with that service.
- Each deployable owns its package manifest, lockfile, lint/type-check scripts,
  and test commands. Do not add a root runtime manifest until a later issue
  establishes a cross-component toolchain.
- Shared contracts are versioned in `packages/` and consumed through explicit
  package boundaries. Applications must not import service internals.
- Follow the closest owning component's formatter and test configuration. The
  root `.editorconfig` provides only baseline whitespace conventions.

## Configuration And Secrets

- Commit only safe configuration defaults and `.env.example` files.
- Keep local secrets in ignored `.env` or `*.local` files. Never commit API
  keys, tokens, passwords, connection strings with credentials, or private
  certificates.
- Browser configuration must contain only public values. Server-owned secrets
  and security decisions remain in backend services.

## Service And Contract Boundaries

- Treat client input as intent, never as trusted state. Backend services
  calculate game state, scores, rankings, balances, PNL, and results.
- Keep trading, risk, execution, and market-data responsibilities isolated.
- Cross-service APIs and events must be versioned, documented, and owned by
  their producer. Preserve the REST/WebSocket external API and internal
  gRPC/event-contract direction defined by the v1.0 specifications.
- Record audit-capable events for security-sensitive or state-changing actions.

## Tests And Quality Gates

- Add focused unit tests next to or within the owning component's test layout.
  Place cross-component, contract, integration, and end-to-end coverage under
  `tests/`.
- A change must run the owning component's formatter, lint/type check, and
  relevant tests before it is reported complete.
- Tests must be deterministic: control time, random inputs, and external
  dependencies through fixtures, fakes, or explicit test configuration.

## Documentation

Update the owning directory README when its boundary, local command, or package
responsibility changes. Update an authoritative specification only when the
corresponding approved architecture decision changes; implementation work must
not silently redefine it.

