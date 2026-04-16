"""Tests for the serialization module (JSON and YAML round-trips)."""

import pytest

from agenttoodoux.db import DBManager
from agenttoodoux.models import Task, TaskStatus
from agenttoodoux.serialization import (
    export_tasks_json,
    export_tasks_to_file,
    export_tasks_yaml,
    import_tasks_from_file,
    import_tasks_json,
    import_tasks_yaml,
)


@pytest.fixture
def sample_tasks() -> list[Task]:
    """Create a set of detached tasks for serialization tests."""
    db = DBManager("sqlite:///:memory:")
    db.create_tables()
    tasks = []
    with db.get_session() as session:
        for i in range(3):
            t = Task(
                task_id=f"task-{i:03d}",
                list_id="ser-list",
                title=f"Task {i}",
                rel_path=f"ser-list/task-{i:03d}/",
                input_data={"index": i},
                dependencies=[f"task-{i - 1:03d}"] if i > 0 else [],
                priority=i,
                task_type=["bug", "feature", "task"][i],
                labels=[f"label-{i}", "common"],
                discovered_from=f"task-{i - 1:03d}" if i > 0 else None,
            )
            session.add(t)
        session.flush()
        for t in session.query(Task).order_by(Task.task_id).all():
            tasks.append(t.to_dict())
    return [Task.from_dict(d) for d in tasks]


class TestJsonSerialization:
    """Tests for JSON export/import."""

    def test_json_round_trip(self, sample_tasks) -> None:
        """Tasks survive a JSON export -> import round-trip."""
        exported = export_tasks_json(sample_tasks)
        imported = import_tasks_json(exported)

        assert len(imported) == len(sample_tasks)
        for orig, loaded in zip(sample_tasks, imported):
            assert loaded.task_id == orig.task_id
            assert loaded.title == orig.title
            assert loaded.status == orig.status
            assert loaded.input_data == orig.input_data
            assert loaded.dependencies == orig.dependencies
            assert loaded.priority == orig.priority
            assert loaded.task_type == orig.task_type
            assert loaded.labels == orig.labels
            assert loaded.discovered_from == orig.discovered_from

    def test_json_empty_list(self) -> None:
        """Empty list exports to valid JSON and imports back."""
        exported = export_tasks_json([])
        imported = import_tasks_json(exported)
        assert imported == []


class TestYamlSerialization:
    """Tests for YAML export/import."""

    def test_yaml_round_trip(self, sample_tasks) -> None:
        """Tasks survive a YAML export -> import round-trip."""
        exported = export_tasks_yaml(sample_tasks)
        imported = import_tasks_yaml(exported)

        assert len(imported) == len(sample_tasks)
        for orig, loaded in zip(sample_tasks, imported):
            assert loaded.task_id == orig.task_id
            assert loaded.title == orig.title
            assert loaded.status == orig.status
            assert loaded.input_data == orig.input_data

    def test_yaml_empty_list(self) -> None:
        """Empty list round-trips through YAML."""
        exported = export_tasks_yaml([])
        imported = import_tasks_yaml(exported)
        assert imported == []


class TestFileSerialization:
    """Tests for file-based export/import."""

    def test_json_file_round_trip(self, sample_tasks, tmp_path) -> None:
        """Tasks round-trip through a .json file."""
        path = str(tmp_path / "tasks.json")
        export_tasks_to_file(sample_tasks, path)
        imported = import_tasks_from_file(path)
        assert len(imported) == 3
        assert imported[0].task_id == sample_tasks[0].task_id

    def test_yaml_file_round_trip(self, sample_tasks, tmp_path) -> None:
        """Tasks round-trip through a .yaml file."""
        path = str(tmp_path / "tasks.yaml")
        export_tasks_to_file(sample_tasks, path)
        imported = import_tasks_from_file(path)
        assert len(imported) == 3
        assert imported[0].title == sample_tasks[0].title

    def test_yml_extension_supported(self, sample_tasks, tmp_path) -> None:
        """The .yml extension works as an alias for .yaml."""
        path = str(tmp_path / "tasks.yml")
        export_tasks_to_file(sample_tasks, path)
        imported = import_tasks_from_file(path)
        assert len(imported) == 3

    def test_unsupported_extension_raises(self, sample_tasks, tmp_path) -> None:
        """An unsupported file extension raises ValueError."""
        path = str(tmp_path / "tasks.xml")
        with pytest.raises(ValueError, match="Unsupported"):
            export_tasks_to_file(sample_tasks, path)

    def test_import_unsupported_extension_raises(self, tmp_path) -> None:
        """Importing from an unsupported extension raises ValueError."""
        path = tmp_path / "tasks.csv"
        path.write_text("data")
        with pytest.raises(ValueError, match="Unsupported"):
            import_tasks_from_file(str(path))


class TestTaskStatusSerialization:
    """Tests that non-default status values survive serialization."""

    def test_claimed_status_round_trips(self) -> None:
        """A claimed task preserves its status through JSON round-trip."""
        task = Task(
            task_id="st-001",
            list_id="list-1",
            title="Claimed task",
            rel_path="list-1/st-001/",
            status=TaskStatus.CLAIMED,
            claimed_by="agent-x",
        )
        exported = export_tasks_json([task])
        imported = import_tasks_json(exported)
        assert imported[0].status == TaskStatus.CLAIMED
        assert imported[0].claimed_by == "agent-x"

    def test_failed_status_with_reason(self) -> None:
        """A failed task preserves status and failure_reason."""
        task = Task(
            task_id="st-002",
            list_id="list-1",
            title="Failed task",
            rel_path="list-1/st-002/",
            status=TaskStatus.FAILED,
            failure_reason="Timeout",
        )
        exported = export_tasks_yaml([task])
        imported = import_tasks_yaml(exported)
        assert imported[0].status == TaskStatus.FAILED
        assert imported[0].failure_reason == "Timeout"
