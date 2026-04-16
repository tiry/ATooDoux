"""Concurrency tests for AgentTooDoux.

Uses ThreadPoolExecutor with file-based SQLite (WAL mode) to verify
that atomic claim operations, reaper, and dependency unblocking
behave correctly under concurrent access.
"""

from concurrent.futures import ThreadPoolExecutor, as_completed
from datetime import UTC, datetime, timedelta

import pytest

from agenttoodoux.db import DBManager
from agenttoodoux.errors import InvalidStateError, TaskNotFoundError
from agenttoodoux.metadata import ExecutionMetadata
from agenttoodoux.models import Task, TaskStatus
from agenttoodoux.reaper import HeartbeatReaper
from agenttoodoux.service import TaskService
from agenttoodoux.storage.local import LocalStorageProvider

NUM_THREADS = 10


@pytest.fixture
def file_db(tmp_path):
    """Provide a file-based SQLite database for real concurrency."""
    db_path = tmp_path / "concurrent.db"
    db = DBManager(f"sqlite:///{db_path}")
    db.create_tables()
    return db


@pytest.fixture
def concurrent_service(file_db, tmp_path):
    """Provide a TaskService backed by file-based DB and temp storage."""
    storage = LocalStorageProvider(str(tmp_path / "store"))
    return TaskService(db=file_db, storage=storage)


def _make_meta(agent_id: str) -> ExecutionMetadata:
    """Create ExecutionMetadata for a numbered agent."""
    return ExecutionMetadata(agent_id=agent_id)


class TestConcurrentClaimSpecific:
    """Multiple threads racing to claim the same task by ID."""

    def test_exactly_one_thread_wins(self, concurrent_service) -> None:
        """When N threads claim the same task, exactly 1 succeeds."""
        svc = concurrent_service
        meta = _make_meta("setup")
        task = svc.create_task(meta, list_id="race", title="Contested task")

        results: list[str] = []
        errors: list[Exception] = []

        def try_claim(agent_num: int):
            agent_meta = _make_meta(f"agent-{agent_num}")
            try:
                claimed = svc.claim_task(agent_meta, task_id=task.task_id)
                return ("ok", claimed.claimed_by)
            except (InvalidStateError, TaskNotFoundError) as e:
                return ("fail", str(e))

        with ThreadPoolExecutor(max_workers=NUM_THREADS) as pool:
            futures = [pool.submit(try_claim, i) for i in range(NUM_THREADS)]
            for f in as_completed(futures):
                status, detail = f.result()
                if status == "ok":
                    results.append(detail)
                else:
                    errors.append(detail)

        # Exactly one thread should have claimed successfully
        assert len(results) == 1
        assert len(errors) == NUM_THREADS - 1

        # Verify DB state
        refreshed = svc.get_task(task.task_id)
        assert refreshed.status == TaskStatus.CLAIMED
        assert refreshed.claimed_by == results[0]


class TestConcurrentClaimFromList:
    """Multiple threads racing to claim next task from a shared list."""

    def test_each_thread_gets_distinct_task(self, concurrent_service) -> None:
        """N threads claiming from a list of N tasks each get a unique task."""
        svc = concurrent_service
        meta = _make_meta("setup")

        task_ids = set()
        for i in range(NUM_THREADS):
            t = svc.create_task(meta, list_id="pool", title=f"Task {i}")
            task_ids.add(t.task_id)

        claimed_ids: list[str] = []

        def try_claim_next(agent_num: int):
            agent_meta = _make_meta(f"agent-{agent_num}")
            claimed = svc.claim_task(agent_meta, list_id="pool")
            return claimed.task_id if claimed else None

        with ThreadPoolExecutor(max_workers=NUM_THREADS) as pool:
            futures = [pool.submit(try_claim_next, i) for i in range(NUM_THREADS)]
            for f in as_completed(futures):
                result = f.result()
                if result is not None:
                    claimed_ids.append(result)

        # Every claimed ID should be unique
        assert len(claimed_ids) == len(set(claimed_ids))
        # All claimed IDs should be from our original task set
        assert set(claimed_ids).issubset(task_ids)

    def test_more_threads_than_tasks(self, concurrent_service) -> None:
        """When threads outnumber tasks, extras get None without errors."""
        svc = concurrent_service
        meta = _make_meta("setup")
        task_count = 3

        for i in range(task_count):
            svc.create_task(meta, list_id="scarce", title=f"Task {i}")

        claimed_ids: list[str] = []
        none_count = 0

        def try_claim_next(agent_num: int):
            agent_meta = _make_meta(f"agent-{agent_num}")
            return svc.claim_task(agent_meta, list_id="scarce")

        with ThreadPoolExecutor(max_workers=NUM_THREADS) as pool:
            futures = [pool.submit(try_claim_next, i) for i in range(NUM_THREADS)]
            for f in as_completed(futures):
                result = f.result()
                if result is not None:
                    claimed_ids.append(result.task_id)
                else:
                    none_count += 1

        assert len(claimed_ids) == task_count
        assert len(set(claimed_ids)) == task_count
        assert none_count == NUM_THREADS - task_count


class TestReaperConcurrentWithClaims:
    """Reaper running in parallel with claim operations."""

    def test_no_task_double_assigned(self, concurrent_service) -> None:
        """A reaped task can be re-claimed but is never owned by two agents."""
        svc = concurrent_service
        meta = _make_meta("setup")

        # Create tasks and claim them with stale heartbeats
        stale_ids = []
        for i in range(5):
            t = svc.create_task(meta, list_id="reap-race", title=f"Stale {i}")
            svc.claim_task(meta, task_id=t.task_id)
            # Force stale heartbeat
            with svc.db.get_session() as session:
                task = session.get(Task, t.task_id)
                task.heartbeat = datetime.now(UTC) - timedelta(seconds=300)
            stale_ids.append(t.task_id)

        reaper = HeartbeatReaper(svc.db, ttl_seconds=60)

        claim_results: list[str | None] = []

        def reap_tasks():
            return ("reap", reaper.reap())

        def claim_from_list(agent_num: int):
            agent_meta = _make_meta(f"claimer-{agent_num}")
            result = svc.claim_task(agent_meta, list_id="reap-race")
            return ("claim", result.task_id if result else None)

        with ThreadPoolExecutor(max_workers=6) as pool:
            futures = [pool.submit(reap_tasks)]
            for i in range(5):
                futures.append(pool.submit(claim_from_list, i))

            for f in as_completed(futures):
                action, result = f.result()
                if action == "claim" and result is not None:
                    claim_results.append(result)

        # Verify each claimed task is owned by exactly one agent
        for task_id in stale_ids:
            task = svc.get_task(task_id)
            if task.status == TaskStatus.CLAIMED:
                assert task.claimed_by is not None
                assert task.claimed_by.startswith("claimer-")


class TestConcurrentCompleteAndClaimDeps:
    """Completing a dependency while another thread tries to claim dependents."""

    def test_dependent_becomes_claimable(self, concurrent_service) -> None:
        """Completing a dep unblocks the dependent, which can then be claimed."""
        svc = concurrent_service
        meta = _make_meta("setup")

        dep = svc.create_task(meta, list_id="chain", title="Dependency")
        dependent = svc.create_task(
            meta,
            list_id="chain",
            title="Dependent",
            dependencies=[dep.task_id],
        )
        assert dependent.status == TaskStatus.BLOCKED

        # Claim the dependency
        svc.claim_task(meta, task_id=dep.task_id)

        complete_ok = False
        claim_ok = False

        def complete_dep():
            nonlocal complete_ok
            completer = _make_meta("setup")
            svc.complete_task(completer, dep.task_id, [])
            complete_ok = True

        def claim_dependent():
            nonlocal claim_ok
            claimer = _make_meta("claimer")
            # Retry a few times since the dep may not be complete yet
            for _ in range(20):
                try:
                    result = svc.claim_task(claimer, task_id=dependent.task_id)
                    if result is not None:
                        claim_ok = True
                        return
                except InvalidStateError:
                    import time

                    time.sleep(0.01)

        with ThreadPoolExecutor(max_workers=2) as pool:
            pool.submit(complete_dep)
            pool.submit(claim_dependent)
            pool.shutdown(wait=True)

        assert complete_ok

        # The dependent should have been unblocked and either claimed or pending
        final = svc.get_task(dependent.task_id)
        assert final.status in (TaskStatus.PENDING, TaskStatus.CLAIMED)
