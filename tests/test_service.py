"""Tests for the TaskService core business logic."""

import time

import pytest

from agenttoodoux.db import DBManager
from agenttoodoux.errors import (
    InvalidStateError,
    OwnershipError,
    TaskNotFoundError,
    TaskServiceError,
)
from agenttoodoux.manifest import ArtifactEntry, read_manifest
from agenttoodoux.metadata import ExecutionMetadata
from agenttoodoux.models import TaskStatus
from agenttoodoux.service import TaskService
from agenttoodoux.storage.local import LocalStorageProvider


@pytest.fixture
def service(tmp_path) -> TaskService:
    """Provide a TaskService backed by in-memory DB and temp storage."""
    db = DBManager("sqlite:///:memory:")
    db.create_tables()
    storage = LocalStorageProvider(str(tmp_path / "store"))
    return TaskService(db=db, storage=storage)


@pytest.fixture
def meta() -> ExecutionMetadata:
    """Provide default execution metadata."""
    return ExecutionMetadata(agent_id="agent-a", workspace_context="test")


@pytest.fixture
def meta_b() -> ExecutionMetadata:
    """Provide a second agent's execution metadata."""
    return ExecutionMetadata(agent_id="agent-b", workspace_context="test")


class TestCreateTask:
    """Tests for task creation."""

    def test_create_basic_task(self, service, meta) -> None:
        """A task is created with correct defaults."""
        task = service.create_task(meta, list_id="list-1", title="Do stuff")

        assert task.task_id is not None
        assert task.list_id == "list-1"
        assert task.title == "Do stuff"
        assert task.status == TaskStatus.PENDING
        assert task.dependencies == []
        assert task.rel_path == f"list-1/{task.task_id}/"

    def test_create_task_with_input_data(self, service, meta) -> None:
        """Input data is stored on the task."""
        task = service.create_task(
            meta,
            list_id="list-1",
            title="Process",
            input_data={"url": "https://example.com"},
        )
        assert task.input_data == {"url": "https://example.com"}

    def test_create_task_creates_directory(self, service, meta) -> None:
        """The task directory is created in storage."""
        task = service.create_task(meta, list_id="list-1", title="Dir test")
        assert service.storage.file_exists(task.rel_path) is False  # it's a dir
        service.storage.write_file(f"{task.rel_path}test.txt", b"ok")
        assert service.storage.file_exists(f"{task.rel_path}test.txt")

    def test_create_task_with_dependencies_is_blocked(self, service, meta) -> None:
        """A task with unmet dependencies starts in BLOCKED status."""
        task = service.create_task(
            meta,
            list_id="list-1",
            title="Blocked task",
            dependencies=["dep-1", "dep-2"],
        )
        assert task.status == TaskStatus.BLOCKED
        assert task.dependencies == ["dep-1", "dep-2"]

    def test_create_subtask(self, service, meta) -> None:
        """A task can reference a parent task."""
        parent = service.create_task(meta, list_id="list-1", title="Parent")
        child = service.create_task(
            meta,
            list_id="list-1",
            title="Child",
            parent_id=parent.task_id,
        )
        assert child.parent_id == parent.task_id

    def test_create_subtask_invalid_parent_raises(self, service, meta) -> None:
        """Creating a subtask with a nonexistent parent raises error."""
        from agenttoodoux.errors import TaskNotFoundError

        with pytest.raises(TaskNotFoundError, match="Parent task not found"):
            service.create_task(
                meta,
                list_id="list-1",
                title="Orphan",
                parent_id="nonexistent-parent",
            )

    def test_create_subtask_multi_level(self, service, meta) -> None:
        """Tasks can be nested three levels deep (grandchild)."""
        grandparent = service.create_task(meta, list_id="list-1", title="L0")
        parent = service.create_task(
            meta,
            list_id="list-1",
            title="L1",
            parent_id=grandparent.task_id,
        )
        child = service.create_task(
            meta,
            list_id="list-1",
            title="L2",
            parent_id=parent.task_id,
        )

        assert grandparent.parent_id is None
        assert parent.parent_id == grandparent.task_id
        assert child.parent_id == parent.task_id

    def test_create_subtask_with_dependencies(self, service, meta) -> None:
        """A task can have both a parent and dependencies."""
        parent = service.create_task(meta, list_id="list-1", title="Parent")
        dep = service.create_task(meta, list_id="list-1", title="Dependency")
        child = service.create_task(
            meta,
            list_id="list-1",
            title="Child",
            parent_id=parent.task_id,
            dependencies=[dep.task_id],
        )

        assert child.parent_id == parent.task_id
        assert child.dependencies == [dep.task_id]
        assert child.status == TaskStatus.BLOCKED


class TestClaimTask:
    """Tests for task claiming."""

    def test_claim_specific_task(self, service, meta) -> None:
        """A pending task can be claimed by ID."""
        task = service.create_task(meta, list_id="list-1", title="Claim me")
        claimed = service.claim_task(meta, task_id=task.task_id)

        assert claimed is not None
        assert claimed.status == TaskStatus.CLAIMED
        assert claimed.claimed_by == "agent-a"
        assert claimed.heartbeat is not None

    def test_claim_nonexistent_task_raises(self, service, meta) -> None:
        """Claiming a nonexistent task raises TaskNotFoundError."""
        with pytest.raises(TaskNotFoundError):
            service.claim_task(meta, task_id="nonexistent")

    def test_double_claim_raises(self, service, meta, meta_b) -> None:
        """A claimed task cannot be claimed again."""
        task = service.create_task(meta, list_id="list-1", title="Claim once")
        service.claim_task(meta, task_id=task.task_id)

        with pytest.raises(InvalidStateError):
            service.claim_task(meta_b, task_id=task.task_id)

    def test_claim_next_in_list(self, service, meta) -> None:
        """Claiming from a list returns the first actionable task."""
        t1 = service.create_task(meta, list_id="list-1", title="First")
        service.create_task(meta, list_id="list-1", title="Second")

        claimed = service.claim_task(meta, list_id="list-1")
        assert claimed is not None
        assert claimed.task_id == t1.task_id

    def test_claim_skips_blocked_tasks(self, service, meta) -> None:
        """Blocked tasks are not claimable from a list."""
        service.create_task(
            meta,
            list_id="list-1",
            title="Blocked",
            dependencies=["nonexistent-dep"],
        )
        t2 = service.create_task(meta, list_id="list-1", title="Available")

        claimed = service.claim_task(meta, list_id="list-1")
        assert claimed is not None
        assert claimed.task_id == t2.task_id

    def test_claim_returns_none_when_empty(self, service, meta) -> None:
        """Claiming from an empty list returns None."""
        result = service.claim_task(meta, list_id="empty-list")
        assert result is None

    def test_claim_requires_list_or_task_id(self, service, meta) -> None:
        """Calling claim without list_id or task_id raises error."""
        with pytest.raises(TaskServiceError):
            service.claim_task(meta)


class TestCompleteTask:
    """Tests for task completion."""

    def test_complete_task_with_artifacts(self, service, meta) -> None:
        """A claimed task can be completed with artifact verification."""
        task = service.create_task(meta, list_id="list-1", title="Complete me")
        service.claim_task(meta, task_id=task.task_id)

        service.storage.write_file(f"{task.rel_path}output/result.json", b'{"done": true}')
        artifacts = [ArtifactEntry(name="result.json", type="data", path="output/result.json")]
        completed = service.complete_task(meta, task.task_id, artifacts)

        assert completed.status == TaskStatus.COMPLETED

        manifest = read_manifest(service.storage, task.rel_path)
        assert manifest.task_id == task.task_id
        assert manifest.agent_id == "agent-a"
        assert len(manifest.artifacts) == 1
        assert "result.json" in manifest.checksums

    def test_complete_task_missing_artifact_raises(self, service, meta) -> None:
        """Completing a task with missing artifacts raises FileNotFoundError."""
        task = service.create_task(meta, list_id="list-1", title="Missing art")
        service.claim_task(meta, task_id=task.task_id)

        artifacts = [ArtifactEntry(name="missing.json", type="data", path="output/missing.json")]
        with pytest.raises(FileNotFoundError):
            service.complete_task(meta, task.task_id, artifacts)

    def test_complete_unclaimed_task_raises(self, service, meta) -> None:
        """Cannot complete a task that isn't claimed."""
        task = service.create_task(meta, list_id="list-1", title="Not claimed")

        with pytest.raises(InvalidStateError):
            service.complete_task(meta, task.task_id, [])

    def test_complete_by_wrong_agent_raises(self, service, meta, meta_b) -> None:
        """An agent cannot complete a task claimed by another agent."""
        task = service.create_task(meta, list_id="list-1", title="Wrong agent")
        service.claim_task(meta, task_id=task.task_id)

        with pytest.raises(OwnershipError):
            service.complete_task(meta_b, task.task_id, [])

    def test_complete_nonexistent_task_raises(self, service, meta) -> None:
        """Completing a nonexistent task raises TaskNotFoundError."""
        with pytest.raises(TaskNotFoundError):
            service.complete_task(meta, "nonexistent", [])


class TestDependencyResolution:
    """Tests for dependency-based task unblocking."""

    def test_completing_dep_unblocks_task(self, service, meta) -> None:
        """Completing a dependency moves blocked tasks to pending."""
        dep = service.create_task(meta, list_id="list-1", title="Dependency")
        blocked = service.create_task(
            meta,
            list_id="list-1",
            title="Depends on dep",
            dependencies=[dep.task_id],
        )
        assert blocked.status == TaskStatus.BLOCKED

        service.claim_task(meta, task_id=dep.task_id)
        service.complete_task(meta, dep.task_id, [])

        refreshed = service.get_task(blocked.task_id)
        assert refreshed.status == TaskStatus.PENDING

    def test_partial_deps_stay_blocked(self, service, meta) -> None:
        """A task stays blocked if only some dependencies are completed."""
        dep1 = service.create_task(meta, list_id="list-1", title="Dep 1")
        dep2 = service.create_task(meta, list_id="list-1", title="Dep 2")
        blocked = service.create_task(
            meta,
            list_id="list-1",
            title="Needs both",
            dependencies=[dep1.task_id, dep2.task_id],
        )

        service.claim_task(meta, task_id=dep1.task_id)
        service.complete_task(meta, dep1.task_id, [])

        refreshed = service.get_task(blocked.task_id)
        assert refreshed.status == TaskStatus.BLOCKED


class TestFailTask:
    """Tests for task failure."""

    def test_fail_claimed_task(self, service, meta) -> None:
        """A claimed task can be marked as failed with a reason."""
        task = service.create_task(meta, list_id="list-1", title="Will fail")
        service.claim_task(meta, task_id=task.task_id)

        failed = service.fail_task(meta, task.task_id, "Out of memory")
        assert failed.status == TaskStatus.FAILED
        assert failed.failure_reason == "Out of memory"

    def test_fail_unclaimed_task_raises(self, service, meta) -> None:
        """Cannot fail a task that isn't claimed."""
        task = service.create_task(meta, list_id="list-1", title="Pending")
        with pytest.raises(InvalidStateError):
            service.fail_task(meta, task.task_id, "Should not work")

    def test_fail_by_wrong_agent_raises(self, service, meta, meta_b) -> None:
        """An agent cannot fail a task claimed by another agent."""
        task = service.create_task(meta, list_id="list-1", title="Not yours")
        service.claim_task(meta, task_id=task.task_id)

        with pytest.raises(OwnershipError):
            service.fail_task(meta_b, task.task_id, "Unauthorized")

    def test_fail_nonexistent_task_raises(self, service, meta) -> None:
        """Failing a nonexistent task raises TaskNotFoundError."""
        with pytest.raises(TaskNotFoundError):
            service.fail_task(meta, "nonexistent", "Gone")


class TestHeartbeat:
    """Tests for heartbeat updates."""

    def test_heartbeat_updates_timestamp(self, service, meta) -> None:
        """Heartbeat updates the timestamp for the owning agent."""
        task = service.create_task(meta, list_id="list-1", title="Heartbeat")
        claimed = service.claim_task(meta, task_id=task.task_id)
        old_heartbeat = claimed.heartbeat

        time.sleep(0.01)

        service.heartbeat(meta, task.task_id)
        refreshed = service.get_task(task.task_id)
        assert refreshed.heartbeat > old_heartbeat  # type: ignore[operator]

    def test_heartbeat_wrong_agent_raises(self, service, meta, meta_b) -> None:
        """An agent cannot heartbeat a task it doesn't own."""
        task = service.create_task(meta, list_id="list-1", title="Not yours")
        service.claim_task(meta, task_id=task.task_id)

        with pytest.raises(OwnershipError):
            service.heartbeat(meta_b, task.task_id)

    def test_heartbeat_nonexistent_task_raises(self, service, meta) -> None:
        """Heartbeat on a nonexistent task raises TaskNotFoundError."""
        with pytest.raises(TaskNotFoundError):
            service.heartbeat(meta, "nonexistent")


class TestGetTask:
    """Tests for single task retrieval."""

    def test_get_existing_task(self, service, meta) -> None:
        """An existing task can be retrieved by ID."""
        task = service.create_task(meta, list_id="list-1", title="Findme")
        found = service.get_task(task.task_id)
        assert found.task_id == task.task_id
        assert found.title == "Findme"

    def test_get_nonexistent_task_raises(self, service, meta) -> None:
        """Retrieving a nonexistent task raises TaskNotFoundError."""
        with pytest.raises(TaskNotFoundError):
            service.get_task("nonexistent")


class TestGetTaskArtifacts:
    """Tests for artifact retrieval."""

    def test_get_artifacts_resolved_paths(self, service, meta) -> None:
        """Artifact paths are resolved to absolute paths."""
        task = service.create_task(meta, list_id="list-1", title="Artifacts")
        service.claim_task(meta, task_id=task.task_id)

        service.storage.write_file(f"{task.rel_path}out/data.json", b"{}")
        artifacts = [ArtifactEntry(name="data.json", type="data", path="out/data.json")]
        service.complete_task(meta, task.task_id, artifacts)

        result = service.get_task_artifacts(task.task_id)
        assert "data.json" in result
        assert result["data.json"].endswith("out/data.json")

    def test_get_artifacts_uncompleted_raises(self, service, meta) -> None:
        """Cannot get artifacts for a non-completed task."""
        task = service.create_task(meta, list_id="list-1", title="Not done")
        with pytest.raises(InvalidStateError):
            service.get_task_artifacts(task.task_id)

    def test_get_artifacts_nonexistent_raises(self, service, meta) -> None:
        """Getting artifacts for a nonexistent task raises TaskNotFoundError."""
        with pytest.raises(TaskNotFoundError):
            service.get_task_artifacts("nonexistent")


class TestListTasks:
    """Tests for task listing."""

    def test_list_all_in_list(self, service, meta) -> None:
        """All tasks in a list are returned."""
        service.create_task(meta, list_id="list-1", title="T1")
        service.create_task(meta, list_id="list-1", title="T2")
        service.create_task(meta, list_id="list-2", title="T3")

        tasks = service.list_tasks("list-1")
        assert len(tasks) == 2

    def test_list_filtered_by_status(self, service, meta) -> None:
        """Tasks can be filtered by status."""
        t1 = service.create_task(meta, list_id="list-1", title="T1")
        service.create_task(meta, list_id="list-1", title="T2")
        service.claim_task(meta, task_id=t1.task_id)

        claimed = service.list_tasks("list-1", status=TaskStatus.CLAIMED)
        assert len(claimed) == 1
        assert claimed[0].task_id == t1.task_id


class TestListSubtasks:
    """Tests for subtask listing."""

    def test_list_direct_children(self, service, meta) -> None:
        """list_subtasks returns direct children of a parent."""
        parent = service.create_task(meta, list_id="list-1", title="Parent")
        c1 = service.create_task(
            meta,
            list_id="list-1",
            title="Child 1",
            parent_id=parent.task_id,
        )
        c2 = service.create_task(
            meta,
            list_id="list-1",
            title="Child 2",
            parent_id=parent.task_id,
        )
        # A non-child task in the same list
        service.create_task(meta, list_id="list-1", title="Unrelated")

        subtasks = service.list_subtasks(parent.task_id)
        assert len(subtasks) == 2
        subtask_ids = {t.task_id for t in subtasks}
        assert subtask_ids == {c1.task_id, c2.task_id}

    def test_list_subtasks_empty(self, service, meta) -> None:
        """A task with no children returns an empty list."""
        parent = service.create_task(meta, list_id="list-1", title="Leaf")
        subtasks = service.list_subtasks(parent.task_id)
        assert subtasks == []

    def test_list_subtasks_nonexistent_parent_raises(self, service, meta) -> None:
        """list_subtasks raises error for a nonexistent parent."""
        from agenttoodoux.errors import TaskNotFoundError

        with pytest.raises(TaskNotFoundError, match="Parent task not found"):
            service.list_subtasks("nonexistent")

    def test_list_subtasks_does_not_include_grandchildren(self, service, meta) -> None:
        """list_subtasks returns only direct children, not grandchildren."""
        gp = service.create_task(meta, list_id="list-1", title="Grandparent")
        parent = service.create_task(
            meta,
            list_id="list-1",
            title="Parent",
            parent_id=gp.task_id,
        )
        service.create_task(
            meta,
            list_id="list-1",
            title="Grandchild",
            parent_id=parent.task_id,
        )

        subtasks = service.list_subtasks(gp.task_id)
        assert len(subtasks) == 1
        assert subtasks[0].title == "Parent"

    def test_list_subtasks_filtered_by_status(self, service, meta) -> None:
        """list_subtasks can filter children by status."""
        parent = service.create_task(meta, list_id="list-1", title="Parent")
        c1 = service.create_task(
            meta,
            list_id="list-1",
            title="C1",
            parent_id=parent.task_id,
        )
        service.create_task(
            meta,
            list_id="list-1",
            title="C2",
            parent_id=parent.task_id,
        )

        service.claim_task(meta, task_id=c1.task_id)

        claimed = service.list_subtasks(parent.task_id, status=TaskStatus.CLAIMED)
        assert len(claimed) == 1
        assert claimed[0].task_id == c1.task_id


class TestNewFields:
    """Tests for priority, task_type, labels, and discovered_from."""

    def test_create_task_with_priority(self, service, meta) -> None:
        """Priority is stored on the task."""
        task = service.create_task(meta, list_id="l", title="P1", priority=1)
        assert task.priority == 1

    def test_create_task_with_type_and_labels(self, service, meta) -> None:
        """task_type and labels are stored."""
        task = service.create_task(
            meta,
            list_id="l",
            title="Bug",
            task_type="bug",
            labels=["security", "urgent"],
        )
        assert task.task_type == "bug"
        assert task.labels == ["security", "urgent"]

    def test_create_task_with_discovered_from(self, service, meta) -> None:
        """discovered_from links to the originating task."""
        source = service.create_task(meta, list_id="l", title="Source")
        found = service.create_task(
            meta,
            list_id="l",
            title="Found during source",
            discovered_from=source.task_id,
        )
        assert found.discovered_from == source.task_id

    def test_invalid_discovered_from_raises(self, service, meta) -> None:
        """Invalid discovered_from raises TaskNotFoundError."""
        from agenttoodoux.errors import TaskNotFoundError

        with pytest.raises(TaskNotFoundError, match="Source task not found"):
            service.create_task(
                meta,
                list_id="l",
                title="Bad ref",
                discovered_from="nonexistent",
            )

    def test_claim_respects_priority_order(self, service, meta) -> None:
        """claim_task(list_id=...) picks highest priority (lowest number) first."""
        service.create_task(meta, list_id="prio", title="Low", priority=3)
        service.create_task(meta, list_id="prio", title="High", priority=1)
        service.create_task(meta, list_id="prio", title="Medium", priority=2)

        claimed = service.claim_task(meta, list_id="prio")
        assert claimed.title == "High"

    def test_claim_priority_none_sorted_last(self, service, meta) -> None:
        """Tasks with no priority sort after prioritized ones."""
        service.create_task(meta, list_id="prio", title="No prio")
        service.create_task(meta, list_id="prio", title="Has prio", priority=4)

        claimed = service.claim_task(meta, list_id="prio")
        assert claimed.title == "Has prio"

    def test_list_tasks_filtered_by_type(self, service, meta) -> None:
        """list_tasks can filter by task_type."""
        service.create_task(meta, list_id="l", title="Bug", task_type="bug")
        service.create_task(meta, list_id="l", title="Feature", task_type="feature")
        service.create_task(meta, list_id="l", title="No type")

        bugs = service.list_tasks("l", task_type="bug")
        assert len(bugs) == 1
        assert bugs[0].title == "Bug"

    def test_list_tasks_filtered_by_label(self, service, meta) -> None:
        """list_tasks can filter by label."""
        service.create_task(
            meta,
            list_id="l",
            title="Sec bug",
            labels=["security", "backend"],
        )
        service.create_task(
            meta,
            list_id="l",
            title="UI bug",
            labels=["frontend"],
        )

        sec_tasks = service.list_tasks("l", label="security")
        assert len(sec_tasks) == 1
        assert sec_tasks[0].title == "Sec bug"

    def test_list_ready_tasks(self, service, meta) -> None:
        """list_ready_tasks returns only unblocked pending tasks."""
        t1 = service.create_task(meta, list_id="l", title="Ready")
        service.create_task(
            meta,
            list_id="l",
            title="Blocked",
            dependencies=[t1.task_id],
        )

        ready = service.list_ready_tasks("l")
        assert len(ready) == 1
        assert ready[0].title == "Ready"

    def test_list_ready_tasks_respects_priority(self, service, meta) -> None:
        """list_ready_tasks orders by priority."""
        service.create_task(meta, list_id="l", title="Low", priority=3)
        service.create_task(meta, list_id="l", title="High", priority=1)

        ready = service.list_ready_tasks("l")
        assert ready[0].title == "High"
        assert ready[1].title == "Low"


class TestSkipTask:
    """Tests for skipping tasks."""

    def test_skip_pending_task(self, service, meta) -> None:
        """A pending task can be skipped with a reason."""
        task = service.create_task(meta, list_id="l", title="Skip me")
        skipped = service.skip_task(meta, task.task_id, "Vendor discontinued")

        assert skipped.status == TaskStatus.SKIPPED
        assert skipped.failure_reason == "Vendor discontinued"

    def test_skip_claimed_task_clears_ownership(self, service, meta) -> None:
        """Skipping a claimed task clears claimed_by and heartbeat."""
        task = service.create_task(meta, list_id="l", title="Claimed then skip")
        service.claim_task(meta, task_id=task.task_id)
        skipped = service.skip_task(meta, task.task_id, "No longer needed")

        assert skipped.status == TaskStatus.SKIPPED
        assert skipped.claimed_by is None
        assert skipped.heartbeat is None

    def test_skip_blocked_task(self, service, meta) -> None:
        """A blocked task can be skipped."""
        dep = service.create_task(meta, list_id="l", title="Dep")
        task = service.create_task(
            meta,
            list_id="l",
            title="Blocked",
            dependencies=[dep.task_id],
        )
        assert task.status == TaskStatus.BLOCKED

        skipped = service.skip_task(meta, task.task_id, "Dep irrelevant")
        assert skipped.status == TaskStatus.SKIPPED

    def test_skip_gated_task(self, service, meta) -> None:
        """A gated task can be skipped."""
        from agenttoodoux.gates import GateService

        gate_svc = GateService(db=service.db)
        task = service.create_task(meta, list_id="l", title="Gated")
        gate_svc.add_human_gate(task.task_id, approvers=["qa"])

        skipped = service.skip_task(meta, task.task_id, "Process changed")
        assert skipped.status == TaskStatus.SKIPPED

    def test_skip_completed_raises(self, service, meta) -> None:
        """Cannot skip a completed task."""
        task = service.create_task(meta, list_id="l", title="Done")
        service.claim_task(meta, task_id=task.task_id)
        service.complete_task(meta, task.task_id, [])

        with pytest.raises(InvalidStateError, match="already completed"):
            service.skip_task(meta, task.task_id, "Too late")

    def test_skip_failed_raises(self, service, meta) -> None:
        """Cannot skip a failed task."""
        task = service.create_task(meta, list_id="l", title="Failed")
        service.claim_task(meta, task_id=task.task_id)
        service.fail_task(meta, task.task_id, "Crashed")

        with pytest.raises(InvalidStateError, match="already failed"):
            service.skip_task(meta, task.task_id, "Too late")

    def test_skip_already_skipped_raises(self, service, meta) -> None:
        """Cannot skip a task that's already skipped."""
        task = service.create_task(meta, list_id="l", title="Skip twice")
        service.skip_task(meta, task.task_id, "First skip")

        with pytest.raises(InvalidStateError, match="already skipped"):
            service.skip_task(meta, task.task_id, "Second skip")

    def test_skip_nonexistent_raises(self, service, meta) -> None:
        """Skipping a nonexistent task raises TaskNotFoundError."""
        from agenttoodoux.errors import TaskNotFoundError

        with pytest.raises(TaskNotFoundError):
            service.skip_task(meta, "nonexistent", "Gone")

    def test_skip_unblocks_dependents(self, service, meta) -> None:
        """Skipping a dep unblocks downstream tasks."""
        dep = service.create_task(meta, list_id="l", title="Dep to skip")
        child = service.create_task(
            meta,
            list_id="l",
            title="Depends on dep",
            dependencies=[dep.task_id],
        )
        assert child.status == TaskStatus.BLOCKED

        service.skip_task(meta, dep.task_id, "Not applicable")

        refreshed = service.get_task(child.task_id)
        assert refreshed.status == TaskStatus.PENDING

    def test_skip_satisfies_partial_deps(self, service, meta) -> None:
        """A task with 2 deps unblocks when one is completed and one skipped."""
        dep1 = service.create_task(meta, list_id="l", title="Dep 1")
        dep2 = service.create_task(meta, list_id="l", title="Dep 2")
        child = service.create_task(
            meta,
            list_id="l",
            title="Needs both",
            dependencies=[dep1.task_id, dep2.task_id],
        )

        # Complete dep1
        service.claim_task(meta, task_id=dep1.task_id)
        service.complete_task(meta, dep1.task_id, [])

        # Still blocked (dep2 not resolved)
        assert service.get_task(child.task_id).status == TaskStatus.BLOCKED

        # Skip dep2
        service.skip_task(meta, dep2.task_id, "Not needed")

        # Now unblocked
        assert service.get_task(child.task_id).status == TaskStatus.PENDING
