"""Tests for the heartbeat reaper module."""

from datetime import UTC, datetime, timedelta

from agenttoodoux.db import DBManager
from agenttoodoux.models import Task, TaskStatus
from agenttoodoux.reaper import HeartbeatReaper


class TestHeartbeatReaper:
    """Tests for stale task reaping."""

    def _create_claimed_task(self, db: DBManager, task_id: str, heartbeat: datetime) -> None:
        """Helper: insert a claimed task with a specific heartbeat."""
        with db.get_session() as session:
            task = Task(
                task_id=task_id,
                list_id="list-1",
                title=f"Task {task_id}",
                rel_path=f"list-1/{task_id}/",
                status=TaskStatus.CLAIMED,
                claimed_by="agent-a",
                heartbeat=heartbeat,
            )
            session.add(task)

    def test_reap_stale_task(self) -> None:
        """A task with an expired heartbeat is returned to pending."""
        db = DBManager("sqlite:///:memory:")
        db.create_tables()
        reaper = HeartbeatReaper(db, ttl_seconds=60)

        # Create a task with a heartbeat 120 seconds ago (stale)
        stale_time = datetime.now(UTC) - timedelta(seconds=120)
        self._create_claimed_task(db, "stale-1", stale_time)

        reaped = reaper.reap()
        assert reaped == ["stale-1"]

        # Verify task is now pending
        with db.get_session() as session:
            task = session.get(Task, "stale-1")
            assert task.status == TaskStatus.PENDING
            assert task.claimed_by is None
            assert task.heartbeat is None

    def test_fresh_task_not_reaped(self) -> None:
        """A task with a recent heartbeat is not reaped."""
        db = DBManager("sqlite:///:memory:")
        db.create_tables()
        reaper = HeartbeatReaper(db, ttl_seconds=60)

        fresh_time = datetime.now(UTC) - timedelta(seconds=10)
        self._create_claimed_task(db, "fresh-1", fresh_time)

        reaped = reaper.reap()
        assert reaped == []

        with db.get_session() as session:
            task = session.get(Task, "fresh-1")
            assert task.status == TaskStatus.CLAIMED

    def test_reap_mixed_tasks(self) -> None:
        """Only stale tasks are reaped; fresh ones remain claimed."""
        db = DBManager("sqlite:///:memory:")
        db.create_tables()
        reaper = HeartbeatReaper(db, ttl_seconds=60)

        stale_time = datetime.now(UTC) - timedelta(seconds=120)
        fresh_time = datetime.now(UTC) - timedelta(seconds=10)

        self._create_claimed_task(db, "stale-1", stale_time)
        self._create_claimed_task(db, "fresh-1", fresh_time)

        reaped = reaper.reap()
        assert reaped == ["stale-1"]

        with db.get_session() as session:
            stale = session.get(Task, "stale-1")
            fresh = session.get(Task, "fresh-1")
            assert stale.status == TaskStatus.PENDING
            assert fresh.status == TaskStatus.CLAIMED

    def test_reap_empty_returns_nothing(self) -> None:
        """Reaping with no claimed tasks returns an empty list."""
        db = DBManager("sqlite:///:memory:")
        db.create_tables()
        reaper = HeartbeatReaper(db, ttl_seconds=60)

        reaped = reaper.reap()
        assert reaped == []

    def test_run_with_max_iterations(self) -> None:
        """The run loop respects max_iterations."""
        db = DBManager("sqlite:///:memory:")
        db.create_tables()
        reaper = HeartbeatReaper(db, ttl_seconds=60)

        # Should complete without hanging
        reaper.run(interval_seconds=0, max_iterations=3)

    def test_pending_tasks_not_reaped(self) -> None:
        """Only claimed tasks are subject to reaping."""
        db = DBManager("sqlite:///:memory:")
        db.create_tables()
        reaper = HeartbeatReaper(db, ttl_seconds=60)

        # Insert a pending task (not claimed)
        with db.get_session() as session:
            task = Task(
                task_id="pending-1",
                list_id="list-1",
                title="Pending task",
                rel_path="list-1/pending-1/",
                status=TaskStatus.PENDING,
            )
            session.add(task)

        reaped = reaper.reap()
        assert reaped == []
