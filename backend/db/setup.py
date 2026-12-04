"""Create tables and seed users on startup.

Tables are created with metadata.create_all. That never alters an existing table, so
`add_missing_columns` covers the one thing a young schema needs: new nullable columns on
tables that already hold data. Move to Alembic once renames, drops or type changes appear.
"""

from sqlalchemy import Engine, inspect, select, text
from sqlalchemy.orm import Session

from backend.config import SeedUser, get_settings
from backend.db.models import Base, User
from backend.db.session import get_engine, session_scope
from backend.observability import get_logger
from backend.security import hash_password

log = get_logger(__name__)


def init_db() -> None:
    """Create missing tables and seed the users listed in SEED_USERS."""
    engine = get_engine()
    Base.metadata.create_all(engine)
    added = add_missing_columns(engine)
    with session_scope() as session:
        created = seed_users(session, get_settings().seed_users)
    log.info("db_ready", seeded_users=created, added_columns=added)


def add_missing_columns(engine: Engine) -> list[str]:
    """Add model columns that an older database lacks. Only nullable columns are supported."""
    added: list[str] = []
    existing = inspect(engine)
    for table in Base.metadata.sorted_tables:
        if not existing.has_table(table.name):
            continue
        present = {column["name"] for column in existing.get_columns(table.name)}
        for column in table.columns:
            if column.name in present:
                continue
            if not column.nullable:
                raise RuntimeError(f"{table.name}.{column.name} needs a real migration")
            ddl_type = column.type.compile(dialect=engine.dialect)
            with engine.begin() as connection:
                connection.execute(
                    text(f'ALTER TABLE "{table.name}" ADD COLUMN "{column.name}" {ddl_type}')
                )
            added.append(f"{table.name}.{column.name}")
    return added


def seed_users(session: Session, users: list[SeedUser]) -> int:
    """Insert users that do not exist yet. Existing users are never modified."""
    existing = set(session.scalars(select(User.username)))
    created = 0
    for user in users:
        if user.username in existing:
            continue
        session.add(
            User(
                username=user.username,
                full_name=user.full_name,
                role=user.role,
                password_hash=hash_password(user.password.get_secret_value()),
            )
        )
        existing.add(user.username)
        created += 1
    return created
