"""Shared helper functions for AgentTooDoux service operations.

Contains validation and state-transition logic used by TaskService
and GateService.
"""

from sqlalchemy.orm import Session

from agenttoodoux.errors import InvalidStateError, OwnershipError, TaskNotFoundError
from agenttoodoux.models import Gate, Task, TaskStatus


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
    """Move blocked/gated tasks toward pending when dependencies are met.

    For BLOCKED tasks: transitions to PENDING when all deps are met.
    For GATED tasks: transitions to PENDING only if all deps are met
    AND all gates are resolved. If deps are met but gates remain,
    the task stays GATED.
    """
    candidates = (
        session.query(Task).filter(Task.status.in_([TaskStatus.BLOCKED, TaskStatus.GATED])).all()
    )
    for task in candidates:
        deps = task.dependencies or []
        if completed_task_id not in deps:
            continue
        if not _all_deps_resolved(session, deps):
            continue

        if task.status == TaskStatus.BLOCKED:
            task.status = TaskStatus.PENDING
        # For GATED tasks: deps are met, but only ungate if no pending gates
        elif task.status == TaskStatus.GATED:
            from agenttoodoux.models import Gate, GateStatus

            pending_gates = (
                session.query(Gate)
                .filter(Gate.task_id == task.task_id, Gate.status == GateStatus.PENDING)
                .count()
            )
            if pending_gates == 0:
                task.status = TaskStatus.PENDING


def _all_deps_resolved(session: Session, deps: list[str]) -> bool:
    """Check if all dependency task IDs are resolved (COMPLETED or SKIPPED)."""
    if not deps:
        return True
    resolved = (
        session.query(Task)
        .filter(
            Task.task_id.in_(deps),
            Task.status.in_([TaskStatus.COMPLETED, TaskStatus.SKIPPED]),
        )
        .count()
    )
    return resolved == len(deps)


def snapshot_gate(gate: Gate) -> Gate:
    """Create a detached copy of a gate for use outside a session."""
    from sqlalchemy.orm import make_transient

    fields = [
        "gate_id",
        "task_id",
        "gate_type",
        "status",
        "approvers",
        "require_all",
        "approved_by",
        "expires_at",
        "external_type",
        "external_ref",
        "external_status",
        "reason",
        "created_at",
        "resolved_at",
    ]
    snapshot = Gate(**{f: getattr(gate, f) for f in fields})
    make_transient(snapshot)
    return snapshot
