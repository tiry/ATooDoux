"""Tests for the DBManager module."""

from sqlalchemy import inspect, text

from agenttoodoux.db import DBManager
from agenttoodoux.models import Task, TaskStatus


class TestDBManager:
    """Tests for database manager initialization and session handling."""

    def test_create_tables(self) -> None:
        """Tables are created without error on an in-memory database."""
        db = DBManager("sqlite:///:memory:")
        db.create_tables()
        inspector = inspect(db.engine)
        assert "tasks" in inspector.get_table_names()

    def test_drop_tables(self) -> None:
        """Tables can be dropped after creation."""
        db = DBManager("sqlite:///:memory:")
        db.create_tables()
        db.drop_tables()
        inspector = inspect(db.engine)
        assert "tasks" not in inspector.get_table_names()

    def test_session_insert_and_query(self) -> None:
        """A task can be inserted and retrieved within a session."""
        db = DBManager("sqlite:///:memory:")
        db.create_tables()

        with db.get_session() as session:
            task = Task(
                list_id="list-001",
                title="Test task",
                rel_path="list-001/task-001/",
                input_data={"key": "value"},
            )
            session.add(task)

        with db.get_session() as session:
            tasks = session.query(Task).all()
            assert len(tasks) == 1
            assert tasks[0].title == "Test task"
            assert tasks[0].status == TaskStatus.PENDING
            assert tasks[0].input_data == {"key": "value"}

    def test_session_rollback_on_error(self) -> None:
        """Session rolls back if an exception occurs."""
        db = DBManager("sqlite:///:memory:")
        db.create_tables()

        try:
            with db.get_session() as session:
                task = Task(
                    list_id="list-001",
                    title="Should not persist",
                    rel_path="list-001/task-rollback/",
                )
                session.add(task)
                raise ValueError("Simulated error")
        except ValueError:
            pass

        with db.get_session() as session:
            tasks = session.query(Task).all()
            assert len(tasks) == 0

    def test_sqlite_wal_mode(self, tmp_path) -> None:
        """SQLite WAL mode is enabled for file-based SQLite databases."""
        db_path = tmp_path / "test_wal.db"
        db = DBManager(f"sqlite:///{db_path}")
        db.create_tables()
        with db.engine.connect() as conn:
            result = conn.execute(text("PRAGMA journal_mode"))
            mode = result.scalar()
            assert mode == "wal"

    def test_composite_index_exists(self) -> None:
        """The composite index on (list_id, status) is created."""
        db = DBManager("sqlite:///:memory:")
        db.create_tables()
        inspector = inspect(db.engine)
        indexes = inspector.get_indexes("tasks")
        index_names = [idx["name"] for idx in indexes]
        assert "ix_tasks_list_status" in index_names
