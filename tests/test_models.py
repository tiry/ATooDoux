"""Tests for the data models module."""

import enum

import pytest

from agenttoodoux.metadata import ExecutionMetadata
from agenttoodoux.models import Task, TaskStatus


class TestTaskStatus:
    """Tests for the TaskStatus enum."""

    def test_status_values(self) -> None:
        """All expected status values exist."""
        assert TaskStatus.PENDING == "pending"
        assert TaskStatus.CLAIMED == "claimed"
        assert TaskStatus.COMPLETED == "completed"
        assert TaskStatus.FAILED == "failed"
        assert TaskStatus.BLOCKED == "blocked"

    def test_is_str_enum(self) -> None:
        """TaskStatus is a StrEnum for JSON serialization compatibility."""
        assert issubclass(TaskStatus, enum.StrEnum)

    def test_all_statuses(self) -> None:
        """There are exactly 7 statuses."""
        assert len(TaskStatus) == 7


class TestTaskModel:
    """Tests for the Task ORM model."""

    def test_task_repr(self, db) -> None:
        """Task __repr__ includes ID, status, and title."""
        with db.get_session() as session:
            task = Task(
                task_id="abc-123",
                list_id="list-1",
                title="Test repr",
                rel_path="list-1/abc-123/",
            )
            session.add(task)
            session.flush()
            assert "abc-123" in repr(task)
            assert "pending" in repr(task)
            assert "Test repr" in repr(task)

    def test_task_defaults(self, db) -> None:
        """Task has sensible defaults for optional fields."""
        with db.get_session() as session:
            task = Task(
                list_id="list-1",
                title="Defaults",
                rel_path="list-1/task/",
            )
            session.add(task)
            session.flush()

            assert task.task_id is not None
            assert task.status == TaskStatus.PENDING
            assert task.parent_id is None
            assert task.claimed_by is None
            assert task.created_at is not None
            assert task.updated_at is not None

    def test_task_dependencies_json(self, db) -> None:
        """Dependencies are stored as a JSON list."""
        with db.get_session() as session:
            task = Task(
                list_id="list-1",
                title="With deps",
                rel_path="list-1/task/",
                dependencies=["dep-1", "dep-2"],
            )
            session.add(task)

        with db.get_session() as session:
            task = session.query(Task).first()
            assert task.dependencies == ["dep-1", "dep-2"]

    def test_task_input_data_json(self, db) -> None:
        """Input data round-trips through JSON storage."""
        with db.get_session() as session:
            task = Task(
                list_id="list-1",
                title="With data",
                rel_path="list-1/task/",
                input_data={"key": "value", "nested": {"a": 1}},
            )
            session.add(task)

        with db.get_session() as session:
            task = session.query(Task).first()
            assert task.input_data == {"key": "value", "nested": {"a": 1}}


class TestExecutionMetadata:
    """Tests for ExecutionMetadata validation."""

    def test_empty_agent_id_rejected(self) -> None:
        """An empty agent_id is rejected by validation."""
        with pytest.raises(Exception):  # noqa: B017
            ExecutionMetadata(agent_id="")

    def test_workspace_context_optional(self) -> None:
        """workspace_context defaults to empty string."""
        meta = ExecutionMetadata(agent_id="agent-a")
        assert meta.workspace_context == ""

    def test_valid_metadata(self) -> None:
        """Valid metadata is accepted."""
        meta = ExecutionMetadata(agent_id="agent-a", workspace_context="test")
        assert meta.agent_id == "agent-a"
        assert meta.workspace_context == "test"


class TestTaskSerialization:
    """Tests for Task to_dict/from_dict serialization."""

    def test_to_dict_contains_all_fields(self, db) -> None:
        """to_dict returns a dict with all expected keys."""
        with db.get_session() as session:
            task = Task(
                task_id="ser-001",
                list_id="list-1",
                title="Serialize me",
                rel_path="list-1/ser-001/",
                input_data={"key": "val"},
                dependencies=["dep-1"],
            )
            session.add(task)
            session.flush()

            d = task.to_dict()

        expected_keys = {
            "task_id",
            "list_id",
            "parent_id",
            "status",
            "title",
            "task_type",
            "priority",
            "labels",
            "input_data",
            "rel_path",
            "claimed_by",
            "heartbeat",
            "dependencies",
            "discovered_from",
            "failure_reason",
            "created_at",
            "updated_at",
        }
        assert set(d.keys()) == expected_keys
        assert d["task_id"] == "ser-001"
        assert d["status"] == "pending"
        assert d["input_data"] == {"key": "val"}
        assert d["dependencies"] == ["dep-1"]
        assert d["created_at"] is not None

    def test_from_dict_round_trip(self, db) -> None:
        """A task survives a to_dict -> from_dict round-trip."""
        with db.get_session() as session:
            original = Task(
                task_id="rt-001",
                list_id="list-1",
                title="Round trip",
                rel_path="list-1/rt-001/",
                input_data={"nested": {"a": 1}},
                dependencies=["dep-a", "dep-b"],
                failure_reason="test reason",
            )
            session.add(original)
            session.flush()

            d = original.to_dict()

        restored = Task.from_dict(d)
        assert restored.task_id == "rt-001"
        assert restored.title == "Round trip"
        assert restored.status == TaskStatus.PENDING
        assert restored.input_data == {"nested": {"a": 1}}
        assert restored.dependencies == ["dep-a", "dep-b"]
        assert restored.failure_reason == "test reason"
        assert restored.created_at is not None

    def test_from_dict_with_none_datetimes(self) -> None:
        """from_dict handles None datetime fields correctly."""
        d = {
            "task_id": "nil-001",
            "list_id": "list-1",
            "title": "No dates",
            "rel_path": "list-1/nil-001/",
            "status": "pending",
            "parent_id": None,
            "task_type": None,
            "priority": None,
            "labels": [],
            "input_data": None,
            "claimed_by": None,
            "heartbeat": None,
            "dependencies": [],
            "discovered_from": None,
            "failure_reason": None,
            "created_at": None,
            "updated_at": None,
        }
        task = Task.from_dict(d)
        assert task.heartbeat is None
        assert task.created_at is None
