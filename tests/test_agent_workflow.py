"""Full agent workflow integration test.

Loads two todolists from YAML test data, simulates a top-level agent
delegating tasks to sub-agents, then verifies complete traceability
of who completed what with what outcome.
"""

from pathlib import Path

import pytest
import yaml

from agenttoodoux.db import DBManager
from agenttoodoux.manifest import ArtifactEntry, read_manifest
from agenttoodoux.metadata import ExecutionMetadata
from agenttoodoux.models import TaskStatus
from agenttoodoux.serialization import export_tasks_json, import_tasks_json
from agenttoodoux.service import TaskService
from agenttoodoux.storage.local import LocalStorageProvider

DATA_DIR = Path(__file__).parent / "data"


def _load_todolist_yaml(path: Path) -> dict:
    """Load a todolist YAML file and return its parsed content."""
    return yaml.safe_load(path.read_text(encoding="utf-8"))


def _create_tasks_from_yaml(
    service: TaskService,
    meta: ExecutionMetadata,
    yaml_data: dict,
) -> dict[str, str]:
    """Create tasks from YAML data, resolving title-based dependencies.

    Returns:
        Mapping of task title to task_id for dependency resolution.
    """
    list_id = yaml_data["list_id"]
    title_to_id: dict[str, str] = {}

    # First pass: create tasks without dependencies to get IDs
    for task_def in yaml_data["tasks"]:
        dep_titles = task_def.get("dependencies", [])
        dep_ids = [title_to_id[t] for t in dep_titles]

        task = service.create_task(
            meta,
            list_id=list_id,
            title=task_def["title"],
            input_data=task_def.get("input_data"),
            dependencies=dep_ids if dep_ids else None,
        )
        title_to_id[task_def["title"]] = task.task_id

    return title_to_id


def _agent_work_on_task(
    service: TaskService,
    agent_id: str,
    task_id: str,
    output_content: bytes,
) -> None:
    """Simulate an agent claiming, producing output, and completing a task."""
    meta = ExecutionMetadata(agent_id=agent_id)
    service.claim_task(meta, task_id=task_id)

    # Write an artifact
    task = service.get_task(task_id)
    artifact_path = f"{task.rel_path}output/result.json"
    service.storage.write_file(artifact_path, output_content)

    artifacts = [ArtifactEntry(name="result.json", type="data", path="output/result.json")]
    service.complete_task(meta, task_id, artifacts)


@pytest.fixture
def workflow_service(tmp_path) -> TaskService:
    """TaskService for the full workflow test."""
    db = DBManager("sqlite:///:memory:")
    db.create_tables()
    storage = LocalStorageProvider(str(tmp_path / "store"))
    return TaskService(db=db, storage=storage)


class TestAgentWorkflow:
    """Full delegation and traceability integration test."""

    def test_full_delegation_and_traceability(self, workflow_service) -> None:
        """Top-level agent creates tasks, sub-agents complete them,
        full traceability is maintained and survives JSON export."""
        svc = workflow_service
        lead = ExecutionMetadata(agent_id="lead-agent")

        # --- Load and create both todolists ---
        backend_yaml = _load_todolist_yaml(DATA_DIR / "todolist_backend.yaml")
        frontend_yaml = _load_todolist_yaml(DATA_DIR / "todolist_frontend.yaml")

        backend_titles = _create_tasks_from_yaml(svc, lead, backend_yaml)
        frontend_titles = _create_tasks_from_yaml(svc, lead, frontend_yaml)

        # Verify initial state
        backend_tasks = svc.list_tasks("backend-api")
        frontend_tasks = svc.list_tasks("frontend-ui")
        assert len(backend_tasks) == 5
        assert len(frontend_tasks) == 5

        # --- Backend delegation ---
        # Task 1: no deps, should be pending
        _agent_work_on_task(
            svc,
            "db-agent",
            backend_titles["Design database schema"],
            b'{"tables": ["users", "sessions", "permissions"]}',
        )

        # Tasks 2 & 3 should now be unblocked (both depend on schema)
        _agent_work_on_task(
            svc,
            "auth-agent",
            backend_titles["Implement user registration"],
            b'{"status": "endpoint_created"}',
        )
        _agent_work_on_task(
            svc,
            "auth-agent",
            backend_titles["Implement login endpoint"],
            b'{"status": "endpoint_created"}',
        )

        # Task 4 depends on login endpoint
        _agent_work_on_task(
            svc,
            "session-agent",
            backend_titles["Implement session management"],
            b'{"strategy": "jwt", "ttl": 3600}',
        )

        # Task 5 depends on registration + login + session
        _agent_work_on_task(
            svc,
            "qa-agent",
            backend_titles["Write API integration tests"],
            b'{"tests_passed": 42, "coverage": "91%"}',
        )

        # --- Frontend delegation ---
        _agent_work_on_task(
            svc,
            "design-agent",
            frontend_titles["Create wireframes"],
            b'{"pages": ["login", "dashboard", "profile"]}',
        )

        # Three pages now unblocked
        _agent_work_on_task(
            svc,
            "ui-agent",
            frontend_titles["Build login page"],
            b'{"route": "/login", "components": 5}',
        )
        _agent_work_on_task(
            svc,
            "ui-agent",
            frontend_titles["Build dashboard page"],
            b'{"route": "/dashboard", "components": 12}',
        )
        _agent_work_on_task(
            svc,
            "ui-agent",
            frontend_titles["Build profile page"],
            b'{"route": "/profile", "components": 7}',
        )

        # E2E depends on all three pages
        _agent_work_on_task(
            svc,
            "e2e-agent",
            frontend_titles["End-to-end testing"],
            b'{"browsers": ["chromium", "firefox"], "passed": true}',
        )

        # === TRACEABILITY ASSERTIONS ===

        # 1. All tasks completed
        all_backend = svc.list_tasks("backend-api")
        all_frontend = svc.list_tasks("frontend-ui")
        for task in all_backend + all_frontend:
            assert task.status == TaskStatus.COMPLETED, (
                f"Task '{task.title}' is {task.status.value}, expected completed"
            )

        # 2. Each task records which agent did the work
        agent_assignments = {
            "Design database schema": "db-agent",
            "Implement user registration": "auth-agent",
            "Implement login endpoint": "auth-agent",
            "Implement session management": "session-agent",
            "Write API integration tests": "qa-agent",
            "Create wireframes": "design-agent",
            "Build login page": "ui-agent",
            "Build dashboard page": "ui-agent",
            "Build profile page": "ui-agent",
            "End-to-end testing": "e2e-agent",
        }
        for task in all_backend + all_frontend:
            expected_agent = agent_assignments[task.title]
            assert task.claimed_by == expected_agent, (
                f"Task '{task.title}' claimed_by={task.claimed_by}, expected {expected_agent}"
            )

        # 3. Each completed task has a manifest with correct agent_id
        for task in all_backend + all_frontend:
            manifest = read_manifest(svc.storage, task.rel_path)
            assert manifest.task_id == task.task_id
            assert manifest.agent_id == agent_assignments[task.title]
            assert len(manifest.artifacts) == 1
            assert manifest.artifacts[0].name == "result.json"

        # 4. All manifests have non-empty checksums
        for task in all_backend + all_frontend:
            manifest = read_manifest(svc.storage, task.rel_path)
            assert "result.json" in manifest.checksums
            assert len(manifest.checksums["result.json"]) == 64  # SHA-256 hex

        # 5. Dependencies were respected (completed tasks' updated_at
        #    must be after their dependencies' updated_at)
        all_tasks_by_id = {t.task_id: t for t in all_backend + all_frontend}
        for task in all_backend + all_frontend:
            for dep_id in task.dependencies or []:
                dep = all_tasks_by_id[dep_id]
                assert dep.updated_at <= task.updated_at, (
                    f"Task '{task.title}' completed before dependency '{dep.title}'"
                )

        # 6. Full traceability survives JSON export/import round-trip
        all_tasks = all_backend + all_frontend
        exported = export_tasks_json(all_tasks)
        reimported = import_tasks_json(exported)

        assert len(reimported) == len(all_tasks)
        for orig, loaded in zip(all_tasks, reimported):
            assert loaded.task_id == orig.task_id
            assert loaded.title == orig.title
            assert loaded.status == TaskStatus.COMPLETED
            assert loaded.claimed_by == orig.claimed_by
            assert loaded.input_data == orig.input_data
            assert loaded.dependencies == orig.dependencies
