"""Shared helper functions for AgentTooDoux service operations.

Contains validation and state-transition logic used by TaskService
and GateService.
"""

from sqlalchemy.orm import Session

from agenttoodoux.errors import InvalidStateError, OwnershipError, TaskNotFoundError
from agenttoodoux.models import Task, TaskStatus


def validate_ownership(session: Session, agent_id: str, task_id: str) -> Task:
    """Validate that a task exists, is claimed, and owned by the agent."""
    task = session.get(Task, task_id)
    if task is None:
        raise TaskNotFoundError(f"Task not found: {task_id}")
    if task.status != TaskStatus.CLAIMED:
        raise InvalidStateError(f"Task {task_id} is not claimed (status: {task.status.value})")
    if task.claimed_by != agent_id:
        raise OwnershipError(f"Agent {agent_id} does not own task {task_id}")
    return task


def unblock_dependents(session: Session, completed_task_id: str) -> None:
    """Move blocked tasks to pending if all their dependencies are now met."""
    blocked_tasks = session.query(Task).filter(Task.status == TaskStatus.BLOCKED).all()
    for task in blocked_tasks:
        deps = task.dependencies or []
        if completed_task_id not in deps:
            continue
        completed_count = (
            session.query(Task)
            .filter(Task.task_id.in_(deps), Task.status == TaskStatus.COMPLETED)
            .count()
        )
        if completed_count == len(deps):
            task.status = TaskStatus.PENDING
