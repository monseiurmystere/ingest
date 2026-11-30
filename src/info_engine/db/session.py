"""Session management and atomic per-document transaction boundaries."""

from __future__ import annotations

from collections.abc import Iterator
from contextlib import contextmanager

from sqlalchemy.engine import Engine
from sqlalchemy.orm import Session, sessionmaker


def create_session_factory(engine: Engine) -> sessionmaker[Session]:
    """Return a configured SQLAlchemy session factory."""
    return sessionmaker(bind=engine, autoflush=False, expire_on_commit=False)


@contextmanager
def atomic_transaction(session_factory: sessionmaker[Session]) -> Iterator[Session]:
    """Execute a unit of work (e.g. raw load, chunk upsert, version promotion) atomically.

    Commits on clean exit and rolls back completely if any exception occurs so the
    Knowledge Store is never left in a half-indexed state.
    """
    session = session_factory()
    try:
        yield session
        session.commit()
    except Exception:
        session.rollback()
        raise
    finally:
        session.close()
