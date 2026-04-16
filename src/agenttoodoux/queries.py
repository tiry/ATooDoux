"""Read-only query methods for AgentTooDoux.

Provides the TaskQueries mixin with methods for retrieving tasks
and artifacts without modifying state.
"""

from agenttoodoux.db import DBManager
from agenttoodoux.errors import InvalidStateError, TaskNotFoundError
from agenttoodoux.manifest import read_manifest
from agenttoodoux.models import Task, TaskStatus
from agenttoodoux.storage import StorageProvider


class TaskQueries:
    """Read-only query methods for task retrieval.

    Designed to be used as a mixin or standalone query object.

    Attributes:
        db: Database manager for task persistence.
        storage: Storage provider for artifact files.
    """

    def __init__(self, db: DBManager, storage: StorageProvider) -> None:
        """Initialize with database and storage dependencies.

        Args:
            db: Database manager instance.
            storage: Storage provider instance.
        """
        self.db = db
        self.storage = storage

    def get_task(self, task_id: str) -> Task:
        """Retrieve a task by its ID.

        Args:
            task_id: The UUID of the task.

        Returns:
            The Task object.

        Raises:
            TaskNotFoundError: If the task does not exist.
        """
        with self.db.get_session() as session:
            task = session.get(Task, task_id)
            if task is None:
                raise TaskNotFoundError(f"Task not found: {task_id}")
            return _snapshot_task(task)

    def get_task_artifacts(self, task_id: str) -> dict[str, str]:
        """Get resolved paths for all artifacts of a completed task.

        Args:
            task_id: The UUID of the task.

        Returns:
            Mapping of artifact name to resolved absolute path.

        Raises:
            TaskNotFoundError: If the task does not exist.
            InvalidStateError: If the task is not completed.
        """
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
    ) -> list[Task]:
        """List tasks in a given list, optionally filtered by status.

        Args:
            list_id: The UUID of the list.
            status: Optional status filter.

        Returns:
            List of Task objects matching the criteria.
        """
        with self.db.get_session() as session:
            query = session.query(Task).filter(Task.list_id == list_id)
            if status is not None:
                query = query.filter(Task.status == status)
            tasks = query.order_by(Task.created_at).all()
            return [_snapshot_task(t) for t in tasks]

    def list_subtasks(
        self,
        parent_id: str,
        status: TaskStatus | None = None,
    ) -> list[Task]:
        """List direct children of a parent task.

        Args:
            parent_id: The UUID of the parent task.
            status: Optional status filter.

        Returns:
            List of Task objects whose parent_id matches.

        Raises:
            TaskNotFoundError: If the parent task does not exist.
        """
        with self.db.get_session() as session:
            parent = session.get(Task, parent_id)
            if parent is None:
                raise TaskNotFoundError(f"Parent task not found: {parent_id}")
            query = session.query(Task).filter(Task.parent_id == parent_id)
            if status is not None:
                query = query.filter(Task.status == status)
            tasks = query.order_by(Task.created_at).all()
            return [_snapshot_task(t) for t in tasks]


def _snapshot_task(task: Task) -> Task:
    """Create a detached copy of a task for use outside a session.

    Reads all attributes while the session is active so the
    returned object can be safely used after the session closes.

    Args:
        task: The Task instance to snapshot.

    Returns:
        A new detached Task with all attributes copied.
    """
    from sqlalchemy.orm import make_transient

    snapshot = Task(
        task_id=task.task_id,
        list_id=task.list_id,
        parent_id=task.parent_id,
        status=task.status,
        title=task.title,
        input_data=task.input_data,
        rel_path=task.rel_path,
        claimed_by=task.claimed_by,
        heartbeat=task.heartbeat,
        dependencies=task.dependencies,
        failure_reason=task.failure_reason,
        created_at=task.created_at,
        updated_at=task.updated_at,
    )
    make_transient(snapshot)
    return snapshot
