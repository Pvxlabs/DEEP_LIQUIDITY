# Infrastructure

`infrastructure/` is reserved for reproducible local-development definitions
and, in later approved phases, deployment infrastructure.

Development Edition v1.0 does not include AWS deployment, Kubernetes, cloud
provisioning, production scaling, exchange credentials, or live-trading
operations. `DLQ-003` adds only a local PostgreSQL Docker Compose definition;
it is not production deployment infrastructure.

When a later issue introduces local dependencies, its files must document how
to start, stop, reset, and test them without embedding secrets. Production
infrastructure requires separate approval and must remain isolated from game
and client code.

## Local PostgreSQL

```bash
cp .env.example .env
make dev-up
```

`make dev-up` starts the local PostgreSQL and Redis containers, waits for their
health checks, and applies the current Alembic migration. Use the matching
commands to stop or reset local state:

```bash
make dev-down
make dev-reset
```

The reset command removes only the `deep-liquidity-local` Compose project and
its PostgreSQL and Redis volumes, then recreates them.
