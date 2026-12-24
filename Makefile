ENV_FILE ?= $(CURDIR)/.env
export DEEP_LIQUIDITY_ENV_FILE := $(ENV_FILE)

.PHONY: dev dev-up dev-down dev-reset verify verify-e2e verify-framework test-db p620-up p620-status p620-down p620-logs

dev:
	./scripts/dev.sh

dev-up:
	./scripts/dev-up.sh

dev-down:
	./scripts/dev-down.sh

dev-reset:
	./scripts/dev-reset.sh

verify:
	./scripts/verify-local.sh

verify-framework:
	cd tests && uv run pytest && uv run ruff check verification

verify-e2e:
	@bash -euo pipefail -c 'source ./scripts/lib/environment.sh; load_deep_liquidity_environment; export TEST_DATABASE_URL="$${TEST_DATABASE_URL:-$$DATABASE_URL}"; cd tests/e2e && uv sync --locked --all-groups && uv run --no-sync pytest && uv run --no-sync ruff check .'

test-db:
	./scripts/test-database.sh

p620-up:
	./scripts/dev_stack_p620.sh up

p620-status:
	./scripts/dev_stack_p620.sh status

p620-down:
	./scripts/dev_stack_p620.sh down

p620-logs:
	./scripts/dev_stack_p620.sh logs
