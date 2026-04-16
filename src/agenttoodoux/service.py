"""Core business logic for AgentTooDoux task management.

Provides the TaskService class that orchestrates task lifecycle
operations: creation, claiming, completion, failure, and heartbeat.
"""

import uuid
from datetime import UTC, datetime

from agenttoodoux.claiming import claim_task
from agenttoodoux.errors import InvalidStateError, OwnershipError, TaskNotFoundError
from agenttoodoux.helpers import unblock_dependents, validate_ownership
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
        priority: int | None = None,
        task_type: str | None = None,
        labels: list[str] | None = None,
        discovered_from: str | None = None,
    ) -> Task:
        """Create a new task and its directory structure.

        Raises:
            TaskNotFoundError: If parent_id or discovered_from don't exist.
        """
        task_id = str(uuid.uuid4())
        rel_path = f"{list_id}/{task_id}/"

        with self.db.get_session() as session:
            if parent_id is not None:
                if session.get(Task, parent_id) is None:
                    raise TaskNotFoundError(f"Parent task not found: {parent_id}")
            if discovered_from is not None:
                if session.get(Task, discovered_from) is None:
                    raise TaskNotFoundError(f"Source task not found: {discovered_from}")

            task = Task(
                task_id=task_id,
                list_id=list_id,
                title=title,
                input_data=input_data,
                parent_id=parent_id,
                dependencies=dependencies or [],
                priority=priority,
                task_type=task_type,
                labels=labels or [],
                discovered_from=discovered_from,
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

        When claiming from a list, highest priority (lowest number) is
        selected first. Tasks with no priority sort last.
        """
        with self.db.get_session() as session:
            return claim_task(session, meta, list_id, task_id)

    def heartbeat(self, meta: ExecutionMetadata, task_id: str) -> None:
        """Update the heartbeat timestamp for a claimed task."""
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
        """Mark a task as completed and write its artifact manifest."""
        with self.db.get_session() as session:
            task = validate_ownership(session, meta.agent_id, task_id)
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
            unblock_dependents(session, task_id)
            return _snapshot_task(task)

    def fail_task(
        self,
        meta: ExecutionMetadata,
        task_id: str,
        reason: str,
    ) -> Task:
        """Mark a task as failed with a reason."""
        with self.db.get_session() as session:
            task = validate_ownership(session, meta.agent_id, task_id)
            task.status = TaskStatus.FAILED
            task.failure_reason = reason
            return _snapshot_task(task)

    def skip_task(
        self,
        meta: ExecutionMetadata,
        task_id: str,
        reason: str,
    ) -> Task:
        """Skip a task that cannot be completed for external reasons.

        Can be called from PENDING, BLOCKED, CLAIMED, or GATED states.
        Skipping satisfies dependencies -- downstream tasks are unblocked.
        """
        terminal = {TaskStatus.COMPLETED, TaskStatus.FAILED, TaskStatus.SKIPPED}
        with self.db.get_session() as session:
            task = session.get(Task, task_id)
            if task is None:
                raise TaskNotFoundError(f"Task not found: {task_id}")
            if task.status in terminal:
                raise InvalidStateError(f"Task {task_id} is already {task.status.value}")
            task.status = TaskStatus.SKIPPED
            task.failure_reason = reason
            task.claimed_by = None
            task.heartbeat = None
            unblock_dependents(session, task_id)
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
