"""Task claiming logic for AgentTooDoux.

Handles atomic claim operations for both specific tasks and
list-based discovery of the next actionable task.
"""

from datetime import UTC, datetime

from sqlalchemy import update
from sqlalchemy.orm import Session

from agenttoodoux.errors import (
    InvalidStateError,
    TaskNotFoundError,
    TaskServiceError,
)
from agenttoodoux.metadata import ExecutionMetadata
from agenttoodoux.models import Task, TaskStatus
from agenttoodoux.queries import _snapshot_task


def claim_task(
    session: Session,
    meta: ExecutionMetadata,
    list_id: str | None = None,
    task_id: str | None = None,
) -> Task | None:
    """Atomically claim an actionable task for the requesting agent.

    Args:
        session: Active database session.
        meta: Execution metadata identifying the calling agent.
        list_id: Optional list to search for claimable tasks.
        task_id: Optional specific task to claim.

    Returns:
        The claimed Task, or None if no task is available.
    """
    if task_id is None and list_id is None:
        raise TaskServiceError("Either list_id or task_id must be provided")

    now = datetime.now(UTC)

    if task_id:
        return _claim_specific(session, meta, task_id, now)
    return _claim_next(session, meta, list_id, now)  # type: ignore[arg-type]


def _claim_specific(
    session: Session,
    meta: ExecutionMetadata,
    task_id: str,
    now: datetime,
) -> Task:
    """Claim a specific task by ID using atomic update."""
    result = session.execute(
        update(Task)
        .where(Task.task_id == task_id, Task.status == TaskStatus.PENDING)
        .values(status=TaskStatus.CLAIMED, claimed_by=meta.agent_id, heartbeat=now)
    )
    if result.rowcount == 0:
        task = session.get(Task, task_id)
        if task is None:
            raise TaskNotFoundError(f"Task not found: {task_id}")
        raise InvalidStateError(f"Task {task_id} is not claimable (status: {task.status.value})")
    task = session.get(Task, task_id)
    return _snapshot_task(task)  # type: ignore[arg-type]


def _claim_next(
    session: Session,
    meta: ExecutionMetadata,
    list_id: str,
    now: datetime,
) -> Task | None:
    """Find and claim the next actionable task in a list."""
    pending_tasks = (
        session.query(Task)
        .filter(Task.list_id == list_id, Task.status == TaskStatus.PENDING)
        .order_by(Task.created_at)
        .all()
    )
    for candidate in pending_tasks:
        if _dependencies_met(session, candidate):
            result = session.execute(
                update(Task)
                .where(
                    Task.task_id == candidate.task_id,
                    Task.status == TaskStatus.PENDING,
                )
                .values(
                    status=TaskStatus.CLAIMED,
                    claimed_by=meta.agent_id,
                    heartbeat=now,
                )
            )
            if result.rowcount > 0:
                session.refresh(candidate)
                return _snapshot_task(candidate)
    return None


def _dependencies_met(session: Session, task: Task) -> bool:
    """Check if all dependencies of a task are completed."""
    deps = task.dependencies or []
    if not deps:
        return True
    completed_count = (
        session.query(Task)
        .filter(Task.task_id.in_(deps), Task.status == TaskStatus.COMPLETED)
        .count()
    )
    return completed_count == len(deps)
