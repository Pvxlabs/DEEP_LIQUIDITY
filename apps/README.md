# Applications

`apps/` contains user-facing deployable applications.

Development Edition v1.0 provides a game client at `apps/game`, implemented with
React and TypeScript. The client renders authoritative backend state and sends
user intent; game state, score, ranking, market truth, and trading outcomes are
never client-owned.

Each application owns its UI dependencies, package manifest, local scripts,
component tests, and public-only runtime configuration. Applications may consume
versioned contracts from `packages/`; they must not import backend service
internals or access exchange integrations.

No application runtime is created by `DLQ-001`.
