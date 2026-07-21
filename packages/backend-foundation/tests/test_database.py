from deep_liquidity_backend.database import Base, Database


def test_database_engine_is_lazy() -> None:
    database = Database("postgresql+psycopg://user:password@localhost:5432/test")

    assert database._engine is None
    assert Base.metadata.tables == {}


def test_base_declares_only_foundation_fields() -> None:
    assert Base.__abstract__ is True
    assert {"id", "created_at", "updated_at"} <= set(Base.__dict__)
