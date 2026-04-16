"""Full agent workflow integration test.

Loads two todolists from YAML test data, simulates a top-level agent
delegating tasks to sub-agents, then verifies complete traceability
of who completed what with what outcome.
"""

from pathlib import Path

import pytest

from agenttoodoux.db import DBManager
from agenttoodoux.loader import load_todolist_file
from agenttoodoux.manifest import ArtifactEntry, read_manifest
from agenttoodoux.metadata import ExecutionMetadata
from agenttoodoux.models import TaskStatus
from agenttoodoux.serialization import export_tasks_json, import_tasks_json
from agenttoodoux.service import TaskService
from agenttoodoux.storage.local import LocalStorageProvider

DATA_DIR = Path(__file__).parent / "data"


def _agent_work_on_task(
    service: TaskService,
    agent_id: str,
    task_id: str,
    output_content: bytes,
) -> None:
    """Simulate an agent claiming, producing output, and completing a task."""
    meta = ExecutionMetadata(agent_id=agent_id)
    service.claim_task(meta, task_id=task_id)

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

        # --- Load both todolists using the library loader ---
        backend_titles = load_todolist_file(svc, lead, str(DATA_DIR / "todolist_backend.yaml"))
        frontend_titles = load_todolist_file(svc, lead, str(DATA_DIR / "todolist_frontend.yaml"))

        # Verify initial state
        backend_tasks = svc.list_tasks("backend-api")
        frontend_tasks = svc.list_tasks("frontend-ui")
        assert len(backend_tasks) == 5
        assert len(frontend_tasks) == 5

        # Verify new fields loaded from YAML
        schema_task = svc.get_task(backend_titles["Design database schema"])
        assert schema_task.task_type == "task"
        assert schema_task.priority == 1
        assert "backend" in schema_task.labels
        assert "database" in schema_task.labels

        # --- Backend delegation ---
        _agent_work_on_task(
            svc,
            "db-agent",
            backend_titles["Design database schema"],
            b'{"tables": ["users", "sessions", "permissions"]}',
        )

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

        _agent_work_on_task(
            svc,
            "session-agent",
            backend_titles["Implement session management"],
            b'{"strategy": "jwt", "ttl": 3600}',
        )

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

    def test_nested_task_hierarchy(self, workflow_service) -> None:
        """Multi-level nested tasks are created, completed by sub-agents,
        and the parent chain is fully traceable."""
        svc = workflow_service
        lead = ExecutionMetadata(agent_id="lead-agent")

        # Load the 3-level nested todolist
        titles = load_todolist_file(svc, lead, str(DATA_DIR / "todolist_nested.yaml"))

        all_tasks = svc.list_tasks("platform-build")
        assert len(all_tasks) == 8

        # --- Verify parent hierarchy ---
        epic = svc.get_task(titles["Build authentication system"])
        assert epic.parent_id is None

        # Level 1: features are children of epic
        reg_flow = svc.get_task(titles["User registration flow"])
        login_flow = svc.get_task(titles["Login and session management"])
        assert reg_flow.parent_id == epic.task_id
        assert login_flow.parent_id == epic.task_id

        # Level 2: tasks are grandchildren of epic
        signup_form = svc.get_task(titles["Create signup form component"])
        assert signup_form.parent_id == reg_flow.task_id

        email_api = svc.get_task(titles["Implement email verification API"])
        assert email_api.parent_id == reg_flow.task_id

        login_form = svc.get_task(titles["Build login form component"])
        assert login_form.parent_id == login_flow.task_id

        jwt_svc = svc.get_task(titles["Implement JWT token service"])
        assert jwt_svc.parent_id == login_flow.task_id

        # Cross-cutting task: child of epic, depends on both branches
        auth_tests = svc.get_task(titles["Write auth integration tests"])
        assert auth_tests.parent_id == epic.task_id
        assert set(auth_tests.dependencies) == {email_api.task_id, jwt_svc.task_id}

        # --- Verify list_subtasks at each level ---
        epic_children = svc.list_subtasks(epic.task_id)
        epic_child_titles = {t.title for t in epic_children}
        assert epic_child_titles == {
            "User registration flow",
            "Login and session management",
            "Write auth integration tests",
        }

        reg_children = svc.list_subtasks(reg_flow.task_id)
        assert len(reg_children) == 2

        login_children = svc.list_subtasks(login_flow.task_id)
        assert len(login_children) == 2

        # Leaf tasks have no children
        assert svc.list_subtasks(signup_form.task_id) == []

        # --- Complete all tasks in dependency order ---
        agent_map = {
            "Build authentication system": "architect",
            "User registration flow": "backend-lead",
            "Login and session management": "backend-lead",
            "Create signup form component": "frontend-dev",
            "Implement email verification API": "backend-dev",
            "Build login form component": "frontend-dev",
            "Implement JWT token service": "backend-dev",
            "Write auth integration tests": "qa-agent",
        }

        completion_order = [
            "Build authentication system",
            "User registration flow",
            "Login and session management",
            "Create signup form component",
            "Build login form component",
            "Implement email verification API",
            "Implement JWT token service",
            "Write auth integration tests",
        ]

        for title in completion_order:
            _agent_work_on_task(
                svc,
                agent_map[title],
                titles[title],
                f'{{"completed_by": "{agent_map[title]}"}}'.encode(),
            )

        # --- Traceability: all completed, parent chain intact ---
        for task in svc.list_tasks("platform-build"):
            assert task.status == TaskStatus.COMPLETED
            assert task.claimed_by == agent_map[task.title]

            manifest = read_manifest(svc.storage, task.rel_path)
            assert manifest.agent_id == agent_map[task.title]

        # Parent chain survives export/import
        all_tasks = svc.list_tasks("platform-build")
        exported = export_tasks_json(all_tasks)
        reimported = import_tasks_json(exported)

        for orig, loaded in zip(all_tasks, reimported):
            assert loaded.parent_id == orig.parent_id
            assert loaded.claimed_by == orig.claimed_by
