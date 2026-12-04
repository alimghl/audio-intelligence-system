"""Create tables and seed users on startup.

Tables are created with metadata.create_all, which is enough while the schema is young.
Switch to Alembic migrations before the first schema change on a database with real data.
"""

from sqlalchemy import select
from sqlalchemy.orm import Session

from backend.config import SeedUser, get_settings
from backend.db.models import Base, User
from backend.db.session import get_engine, session_scope
from backend.observability import get_logger
from backend.security import hash_password

log = get_logger(__name__)


def init_db() -> None:
    """Create missing tables and seed the users listed in SEED_USERS."""
    Base.metadata.create_all(get_engine())
    with session_scope() as session:
        created = seed_users(session, get_settings().seed_users)
    log.info("db_ready", seeded_users=created)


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
