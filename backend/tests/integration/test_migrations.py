"""The Alembic migrations build exactly the schema the models describe."""

from pathlib import Path

from alembic.autogenerate import compare_metadata
from alembic.migration import MigrationContext
from sqlalchemy import create_engine

from triage.app.main import run_migrations
from triage.models import Base


def test_migrations_match_the_models(tmp_path: Path):
    url = f"sqlite+aiosqlite:///{tmp_path / 'm.db'}"
    run_migrations(url)
    engine = create_engine(url.replace("+aiosqlite", ""))
    with engine.connect() as connection:
        diff = compare_metadata(MigrationContext.configure(connection), Base.metadata)
    engine.dispose()
    assert diff == []


def _alembic(url: str):
    from alembic.config import Config

    root = Path(__file__).resolve().parents[2]
    config = Config(str(root / "alembic.ini"))
    config.set_main_option("script_location", str(root / "migrations"))
    config.set_main_option("sqlalchemy.url", url.replace("+aiosqlite", ""))
    return config


def test_the_plex_match_check_migration_goes_up_and_down(tmp_path: Path):
    from alembic import command
    from sqlalchemy import inspect

    url = f"sqlite+aiosqlite:///{tmp_path / 'm.db'}"
    run_migrations(url)
    engine = create_engine(url.replace("+aiosqlite", ""))

    def schema() -> tuple[set[str], set[str]]:
        inspector = inspect(engine)
        return set(inspector.get_table_names()), {c["name"] for c in inspector.get_columns("audit_event")}

    tables, audit = schema()
    assert {"match_check", "plex_correction", "match_scan"} <= tables
    assert "match_check_id" in audit
    indexes = {i["name"]: i["column_names"] for i in inspect(engine).get_indexes("match_check")}
    assert ["kind", "manager_id"] in indexes.values()
    assert ["state"] in indexes.values() and ["outcome"] in indexes.values()

    command.downgrade(_alembic(url), "0006")
    tables, audit = schema()
    assert not {"match_check", "plex_correction", "match_scan"} & tables
    assert "match_check_id" not in audit

    command.upgrade(_alembic(url), "head")
    tables, _ = schema()
    assert {"match_check", "plex_correction", "match_scan"} <= tables
    engine.dispose()
