"""Database manager for AgentTooDoux.

Handles engine creation, session management, and table initialization
for both SQLite (dev) and PostgreSQL (prod) backends.
"""

from collections.abc import Generator
from contextlib import contextmanager

from sqlalchemy import create_engine, event
from sqlalchemy.engine import Engine
from sqlalchemy.orm import Session, sessionmaker

from agenttoodoux.models import Base


class DBManager:
    """Manages database connections and sessions.

    Attributes:
        engine: The SQLAlchemy engine instance.
    """

    def __init__(self, database_url: str) -> None:
        """Initialize DBManager with a database URL.

        Args:
            database_url: SQLAlchemy connection string.
                          Supports sqlite:// and postgresql://.
        """
        connect_args: dict = {}
        if database_url.startswith("sqlite"):
            connect_args["check_same_thread"] = False

        self.engine: Engine = create_engine(
            database_url,
            connect_args=connect_args,
            echo=False,
        )

        # Enable WAL mode for SQLite for better concurrency
        if database_url.startswith("sqlite"):
            self._enable_sqlite_wal()

        self._session_factory = sessionmaker(bind=self.engine)

    def _enable_sqlite_wal(self) -> None:
        """Enable Write-Ahead Logging for SQLite connections."""

        @event.listens_for(self.engine, "connect")
        def _set_sqlite_pragma(dbapi_connection, _connection_record):  # type: ignore[no-untyped-def]
            cursor = dbapi_connection.cursor()
            cursor.execute("PRAGMA journal_mode=WAL")
            cursor.close()

    def create_tables(self) -> None:
        """Create all tables defined in the ORM metadata."""
        Base.metadata.create_all(self.engine)

    def drop_tables(self) -> None:
        """Drop all tables. Use only in tests."""
        Base.metadata.drop_all(self.engine)

    @contextmanager
    def get_session(self) -> Generator[Session, None, None]:
        """Provide a transactional session scope.

        Yields:
            A SQLAlchemy Session that auto-commits on success
            and rolls back on exception.
        """
        session = self._session_factory()
        try:
            yield session
            session.commit()
        except Exception:
            session.rollback()
            raise
        finally:
            session.close()
