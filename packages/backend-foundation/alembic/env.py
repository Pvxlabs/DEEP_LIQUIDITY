from __future__ import annotations

from logging.config import fileConfig
from pathlib import Path
import sys

from alembic import context
from sqlalchemy import engine_from_config, pool

from deep_liquidity_backend.configuration import load_settings
from deep_liquidity_backend.database import Base

REPOSITORY_ROOT = Path(__file__).resolve().parents[3]
for service_name in ("auth-service", "game-service", "ranking-service", "paper-trading-service"):
    source_directory = REPOSITORY_ROOT / "services" / service_name / "src"
    if str(source_directory) not in sys.path:
        sys.path.insert(0, str(source_directory))

from deep_liquidity_auth_service import models as auth_models  # noqa: E402, F401
from deep_liquidity_game_service import models as game_models  # noqa: E402, F401
from deep_liquidity_paper_trading_service import models as paper_trading_models  # noqa: E402, F401
from deep_liquidity_ranking_service import models as ranking_models  # noqa: E402, F401

config = context.config

if config.config_file_name is not None:
    fileConfig(config.config_file_name)

target_metadata = Base.metadata


def _database_url() -> str:
    return load_settings().database_url


def run_migrations_offline() -> None:
    context.configure(
        url=_database_url(),
        target_metadata=target_metadata,
        literal_binds=True,
        dialect_opts={"paramstyle": "named"},
    )

    with context.begin_transaction():
        context.run_migrations()


def run_migrations_online() -> None:
    configuration = config.get_section(config.config_ini_section, {})
    configuration["sqlalchemy.url"] = _database_url()
    connectable = engine_from_config(
        configuration,
        prefix="sqlalchemy.",
        poolclass=pool.NullPool,
    )

    with connectable.connect() as connection:
        context.configure(
            connection=connection,
            target_metadata=target_metadata,
            compare_type=True,
        )

        with context.begin_transaction():
            context.run_migrations()


if context.is_offline_mode():
    run_migrations_offline()
else:
    run_migrations_online()
