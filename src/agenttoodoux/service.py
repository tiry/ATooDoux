"""Core business logic for AgentTooDoux task management.

Provides the TaskService class that orchestrates task lifecycle
operations: creation, claiming, completion, failure, and heartbeat.
"""

import uuid
from datetime import UTC, datetime

from sqlalchemy.orm import Session

from agenttoodoux.claiming import claim_task
from agenttoodoux.errors import (
    InvalidStateError,
    OwnershipError,
    TaskNotFoundError,
)
from agenttoodoux.manifest import (
    ArtifactEntry,
    Manifest,
    compute_checksum,
    write_manifest,
)
from agenttoodoux.metadata import ExecutionMetadata
from agenttoodoux.models import Task, TaskStatus
from agenttoodoux.queries import TaskQueries, _snapshot_task


class TaskService(TaskQueries):
    """Orchestrates task lifecycle operations.

    Inherits read-only query methods from TaskQueries and adds
    write operations: create, claim, heartbeat, complete, fail.
    """

    def create_task(
        self,
        meta: ExecutionMetadata,
        list_id: str,
        title: str,
        input_data: dict | None = None,
        parent_id: str | None = None,
        dependencies: list[str] | None = None,
    ) -> Task:
        """Create a new task and its directory structure.

        Raises:
            TaskNotFoundError: If parent_id is given but does not exist.
        """
        task_id = str(uuid.uuid4())
        rel_path = f"{list_id}/{task_id}/"

        with self.db.get_session() as session:
            # Validate parent exists if provided
            if parent_id is not None:
                parent = session.get(Task, parent_id)
                if parent is None:
                    raise TaskNotFoundError(f"Parent task not found: {parent_id}")

            task = Task(
                task_id=task_id,
                list_id=list_id,
                title=title,
                input_data=input_data,
                parent_id=parent_id,
                dependencies=dependencies or [],
                rel_path=rel_path,
            )
            if dependencies:
                task.status = TaskStatus.BLOCKED
            session.add(task)
            session.flush()
            self.storage.ensure_directory(task.rel_path)
            task_snapshot = _snapshot_task(task)

        return task_snapshot

    def claim_task(
        self,
        meta: ExecutionMetadata,
        list_id: str | None = None,
        task_id: str | None = None,
    ) -> Task | None:
        """Atomically claim an actionable task for the requesting agent.

        Args:
            meta: Execution metadata identifying the calling agent.
            list_id: Optional list to search for claimable tasks.
            task_id: Optional specific task to claim.

        Returns:
            The claimed Task, or None if no task is available.
        """
        with self.db.get_session() as session:
            return claim_task(session, meta, list_id, task_id)

    def heartbeat(self, meta: ExecutionMetadata, task_id: str) -> None:
        """Update the heartbeat timestamp for a claimed task.

        Raises:
            TaskNotFoundError: If the task does not exist.
            OwnershipError: If the agent does not own the task.
        """
        with self.db.get_session() as session:
            task = session.get(Task, task_id)
            if task is None:
                raise TaskNotFoundError(f"Task not found: {task_id}")
            if task.claimed_by != meta.agent_id:
                raise OwnershipError(f"Agent {meta.agent_id} does not own task {task_id}")
            task.heartbeat = datetime.now(UTC)

    def complete_task(
        self,
        meta: ExecutionMetadata,
        task_id: str,
        artifacts: list[ArtifactEntry],
    ) -> Task:
        """Mark a task as completed and write its artifact manifest.

        Raises:
            TaskNotFoundError: If the task does not exist.
            OwnershipError: If the agent does not own the task.
            InvalidStateError: If the task is not currently claimed.
            FileNotFoundError: If a declared artifact file is missing.
        """
        with self.db.get_session() as session:
            task = _validate_ownership(session, meta, task_id)
            checksums = self._verify_artifacts(task, artifacts)

            manifest = Manifest(
                task_id=task_id,
                agent_id=meta.agent_id,
                artifacts=artifacts,
                checksums=checksums,
            )
            write_manifest(self.storage, task.rel_path, manifest)

            task.status = TaskStatus.COMPLETED
            task.heartbeat = datetime.now(UTC)
            _unblock_dependents(session, task_id)

            return _snapshot_task(task)

    def fail_task(
        self,
        meta: ExecutionMetadata,
        task_id: str,
        reason: str,
    ) -> Task:
        """Mark a task as failed with a reason.

        Raises:
            TaskNotFoundError: If the task does not exist.
            OwnershipError: If the agent does not own the task.
            InvalidStateError: If the task is not currently claimed.
        """
        with self.db.get_session() as session:
            task = _validate_ownership(session, meta, task_id)
            task.status = TaskStatus.FAILED
            task.failure_reason = reason
            return _snapshot_task(task)

    def _verify_artifacts(self, task: Task, artifacts: list[ArtifactEntry]) -> dict[str, str]:
        """Verify all artifact files exist and compute checksums."""
        checksums: dict[str, str] = {}
        for artifact in artifacts:
            artifact_path = f"{task.rel_path}{artifact.path}"
            if not self.storage.file_exists(artifact_path):
                raise FileNotFoundError(f"Artifact not found: {artifact_path}")
            data = self.storage.read_file(artifact_path)
            checksums[artifact.name] = compute_checksum(data)
        return checksums


def _validate_ownership(session: Session, meta: ExecutionMetadata, task_id: str) -> Task:
    """Validate that a task exists, is claimed, and owned by the agent."""
    task = session.get(Task, task_id)
    if task is None:
        raise TaskNotFoundError(f"Task not found: {task_id}")
    if task.status != TaskStatus.CLAIMED:
        raise InvalidStateError(f"Task {task_id} is not claimed (status: {task.status.value})")
    if task.claimed_by != meta.agent_id:
        raise OwnershipError(f"Agent {meta.agent_id} does not own task {task_id}")
    return task


def _unblock_dependents(session: Session, completed_task_id: str) -> None:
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
