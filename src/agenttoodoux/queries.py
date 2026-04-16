"""Read-only query methods for AgentTooDoux.

Provides the TaskQueries mixin with methods for retrieving tasks
and artifacts without modifying state.
"""

from sqlalchemy import case
from sqlalchemy.orm import make_transient

from agenttoodoux.db import DBManager
from agenttoodoux.errors import InvalidStateError, TaskNotFoundError
from agenttoodoux.manifest import read_manifest
from agenttoodoux.models import Task, TaskStatus
from agenttoodoux.storage import StorageProvider


class TaskQueries:
    """Read-only query methods for task retrieval."""

    def __init__(self, db: DBManager, storage: StorageProvider) -> None:
        self.db = db
        self.storage = storage

    def get_task(self, task_id: str) -> Task:
        """Retrieve a task by its ID."""
        with self.db.get_session() as session:
            task = session.get(Task, task_id)
            if task is None:
                raise TaskNotFoundError(f"Task not found: {task_id}")
            return _snapshot_task(task)

    def get_task_artifacts(self, task_id: str) -> dict[str, str]:
        """Get resolved paths for all artifacts of a completed task."""
        with self.db.get_session() as session:
            task = session.get(Task, task_id)
            if task is None:
                raise TaskNotFoundError(f"Task not found: {task_id}")
            if task.status != TaskStatus.COMPLETED:
                raise InvalidStateError(
                    f"Task {task_id} is not completed (status: {task.status.value})"
                )
            manifest = read_manifest(self.storage, task.rel_path)
            return {
                artifact.name: self.storage.resolve_path(f"{task.rel_path}{artifact.path}")
                for artifact in manifest.artifacts
            }

    def list_tasks(
        self,
        list_id: str,
        status: TaskStatus | None = None,
        task_type: str | None = None,
        label: str | None = None,
    ) -> list[Task]:
        """List tasks in a list, with optional filters.

        The ``label`` filter is applied in Python after the SQL query
        (SQLite lacks JSON containment operators). For large datasets
        on PostgreSQL, consider adding native JSON filtering.
        """
        with self.db.get_session() as session:
            query = session.query(Task).filter(Task.list_id == list_id)
            if status is not None:
                query = query.filter(Task.status == status)
            if task_type is not None:
                query = query.filter(Task.task_type == task_type)
            tasks = query.order_by(*_priority_order(), Task.created_at).all()
            if label is not None:
                tasks = [t for t in tasks if label in (t.labels or [])]
            return [_snapshot_task(t) for t in tasks]

    def list_subtasks(
        self,
        parent_id: str,
        status: TaskStatus | None = None,
    ) -> list[Task]:
        """List direct children of a parent task."""
        with self.db.get_session() as session:
            parent = session.get(Task, parent_id)
            if parent is None:
                raise TaskNotFoundError(f"Parent task not found: {parent_id}")
            query = session.query(Task).filter(Task.parent_id == parent_id)
            if status is not None:
                query = query.filter(Task.status == status)
            tasks = query.order_by(Task.created_at).all()
            return [_snapshot_task(t) for t in tasks]

    def list_ready_tasks(self, list_id: str) -> list[Task]:
        """List pending tasks with all dependencies met, ordered by priority.

        Returns tasks that are immediately claimable (pending status,
        all dependencies completed). Ordered by priority ASC (nulls last),
        then by created_at ASC.
        """
        with self.db.get_session() as session:
            pending = (
                session.query(Task)
                .filter(Task.list_id == list_id, Task.status == TaskStatus.PENDING)
                .order_by(*_priority_order(), Task.created_at)
                .all()
            )
            ready = []
            for task in pending:
                deps = task.dependencies or []
                if not deps:
                    ready.append(task)
                    continue
                met = (
                    session.query(Task)
                    .filter(
                        Task.task_id.in_(deps),
                        Task.status.in_([TaskStatus.COMPLETED, TaskStatus.SKIPPED]),
                    )
                    .count()
                )
                if met == len(deps):
                    ready.append(task)
            return [_snapshot_task(t) for t in ready]


def _priority_order():
    """SQL expression that sorts by priority ASC with NULLs last."""
    return case((Task.priority.is_(None), 1), else_=0), Task.priority


def _snapshot_task(task: Task) -> Task:
    """Create a detached copy of a task for use outside a session."""
    snapshot = Task(
        task_id=task.task_id,
        list_id=task.list_id,
        parent_id=task.parent_id,
        status=task.status,
        title=task.title,
        task_type=task.task_type,
        priority=task.priority,
        labels=task.labels,
        input_data=task.input_data,
        rel_path=task.rel_path,
        claimed_by=task.claimed_by,
        heartbeat=task.heartbeat,
        dependencies=task.dependencies,
        discovered_from=task.discovered_from,
        failure_reason=task.failure_reason,
        created_at=task.created_at,
        updated_at=task.updated_at,
    )
    make_transient(snapshot)
    return snapshot
