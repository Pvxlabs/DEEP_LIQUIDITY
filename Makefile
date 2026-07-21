ENV_FILE ?= $(CURDIR)/.env
export DEEP_LIQUIDITY_ENV_FILE := $(ENV_FILE)

.PHONY: dev dev-up dev-down dev-reset verify verify-framework test-db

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

test-db:
	./scripts/test-database.sh
