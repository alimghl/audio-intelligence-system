"""Startup schema upkeep: new columns reach databases that were created by an older version."""

from pathlib import Path

from sqlalchemy import create_engine, inspect, text

from backend.db.models import Base
from backend.db.setup import add_missing_columns


def _columns(engine, table: str) -> set[str]:
    return {column["name"] for column in inspect(engine).get_columns(table)}


def test_a_column_added_in_a_newer_version_is_added_to_an_existing_table(tmp_path: Path) -> None:
    engine = create_engine(f"sqlite:///{tmp_path / 'old.db'}")
    Base.metadata.create_all(engine)
    with engine.begin() as connection:  # recreate what an older release would have had
        connection.execute(text("ALTER TABLE jobs DROP COLUMN quality"))
    assert "quality" not in _columns(engine, "jobs")

    added = add_missing_columns(engine)

    assert added == ["jobs.quality"]
    assert "quality" in _columns(engine, "jobs")


def test_an_up_to_date_database_is_left_alone(tmp_path: Path) -> None:
    engine = create_engine(f"sqlite:///{tmp_path / 'new.db'}")
    Base.metadata.create_all(engine)

    assert add_missing_columns(engine) == []
