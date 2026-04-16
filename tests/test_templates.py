"""Tests for parameterized template loading."""

from pathlib import Path

import pytest

from agenttoodoux.db import DBManager
from agenttoodoux.loader import load_todolist_file, load_todolist_yaml
from agenttoodoux.metadata import ExecutionMetadata
from agenttoodoux.models import TaskStatus
from agenttoodoux.service import TaskService
from agenttoodoux.storage.local import LocalStorageProvider

DATA_DIR = Path(__file__).parent / "data"


@pytest.fixture
def service(tmp_path):
    db = DBManager("sqlite:///:memory:")
    db.create_tables()
    storage = LocalStorageProvider(str(tmp_path / "store"))
    return TaskService(db=db, storage=storage)


@pytest.fixture
def meta():
    return ExecutionMetadata(agent_id="orchestrator")


class TestTemplateVariableSubstitution:
    """Tests for {variable} substitution in todolist templates."""

    def test_basic_substitution(self, service, meta) -> None:
        """Variables are substituted in titles and input_data."""
        yaml_content = """
variables:
  - user_name
list_id: "test-list"
tasks:
  - title: "Hello {user_name}"
    input_data:
      name: "{user_name}"
"""
        titles = load_todolist_yaml(
            service,
            meta,
            yaml_content,
            context={"user_name": "Alice"},
        )
        assert "Hello Alice" in titles

        task = service.get_task(titles["Hello Alice"])
        assert task.input_data == {"name": "Alice"}

    def test_substitution_in_list_id(self, service, meta) -> None:
        """Variables are substituted in list_id."""
        yaml_content = """
variables:
  - project
list_id: "proj-{project}"
tasks:
  - title: "Task 1"
"""
        titles = load_todolist_yaml(
            service,
            meta,
            yaml_content,
            context={"project": "alpha"},
        )
        task = service.get_task(titles["Task 1"])
        assert task.list_id == "proj-alpha"

    def test_substitution_in_dependencies(self, service, meta) -> None:
        """Variables in dependency titles are resolved correctly."""
        yaml_content = """
variables:
  - user
list_id: "test"
tasks:
  - title: "Step 1 for {user}"
  - title: "Step 2 for {user}"
    dependencies:
      - "Step 1 for {user}"
"""
        titles = load_todolist_yaml(
            service,
            meta,
            yaml_content,
            context={"user": "Bob"},
        )
        step2 = service.get_task(titles["Step 2 for Bob"])
        assert step2.status == TaskStatus.BLOCKED
        assert step2.dependencies == [titles["Step 1 for Bob"]]

    def test_substitution_in_nested_input_data(self, service, meta) -> None:
        """Variables in nested dicts and lists are substituted."""
        yaml_content = """
variables:
  - env
list_id: "deploy"
tasks:
  - title: "Deploy"
    input_data:
      config:
        environment: "{env}"
        urls:
          - "https://{env}.example.com"
"""
        titles = load_todolist_yaml(
            service,
            meta,
            yaml_content,
            context={"env": "staging"},
        )
        task = service.get_task(titles["Deploy"])
        assert task.input_data["config"]["environment"] == "staging"
        assert task.input_data["config"]["urls"] == ["https://staging.example.com"]

    def test_numeric_values_preserved(self, service, meta) -> None:
        """Non-string values (int, bool) are not affected by substitution."""
        yaml_content = """
variables:
  - name
list_id: "test"
tasks:
  - title: "Task for {name}"
    priority: 1
    input_data:
      count: 42
      active: true
"""
        titles = load_todolist_yaml(
            service,
            meta,
            yaml_content,
            context={"name": "Carol"},
        )
        task = service.get_task(titles["Task for Carol"])
        assert task.priority == 1
        assert task.input_data["count"] == 42
        assert task.input_data["active"] is True


class TestTemplateValidation:
    """Tests for variable declaration and validation."""

    def test_missing_context_raises(self, service, meta) -> None:
        """Declaring variables without providing context raises ValueError."""
        yaml_content = """
variables:
  - user_id
list_id: "test"
tasks:
  - title: "Task"
"""
        with pytest.raises(ValueError, match="no context provided"):
            load_todolist_yaml(service, meta, yaml_content)

    def test_missing_variable_raises(self, service, meta) -> None:
        """Providing context that misses a declared variable raises ValueError."""
        yaml_content = """
variables:
  - user_id
  - user_name
list_id: "test"
tasks:
  - title: "Task"
"""
        with pytest.raises(ValueError, match="Missing template variables"):
            load_todolist_yaml(
                service,
                meta,
                yaml_content,
                context={"user_id": "u1"},
            )

    def test_no_variables_with_context_works(self, service, meta) -> None:
        """Passing context to a YAML without declared variables still substitutes."""
        yaml_content = """
list_id: "list-{x}"
tasks:
  - title: "Task {x}"
"""
        titles = load_todolist_yaml(
            service,
            meta,
            yaml_content,
            context={"x": "42"},
        )
        assert "Task 42" in titles
        task = service.get_task(titles["Task 42"])
        assert task.list_id == "list-42"

    def test_no_variables_no_context_works(self, service, meta) -> None:
        """A plain YAML without variables or context loads normally."""
        yaml_content = """
list_id: "static-list"
tasks:
  - title: "Static task"
"""
        titles = load_todolist_yaml(service, meta, yaml_content)
        assert "Static task" in titles


class TestOnboardingTemplate:
    """Integration test loading the onboarding template from file."""

    def test_load_onboarding_template(self, service, meta) -> None:
        """The onboarding template instantiates correctly for a user."""
        context = {
            "user_id": "u-789",
            "user_name": "Jane Smith",
            "user_email": "jane@example.com",
        }
        titles = load_todolist_file(
            service,
            meta,
            str(DATA_DIR / "todolist_onboarding.yaml"),
            context=context,
        )

        # All 4 tasks created
        assert len(titles) == 4
        assert "Gather info for Jane Smith" in titles
        assert "Compute score for Jane Smith" in titles
        assert "Give feedback to Jane Smith" in titles

        # List ID uses user_id
        tasks = service.list_tasks("onboarding-u-789")
        assert len(tasks) == 4

        # Verify input_data substituted correctly
        gather = service.get_task(titles["Gather info for Jane Smith"])
        assert gather.input_data["user_id"] == "u-789"
        assert gather.input_data["user_name"] == "Jane Smith"
        assert gather.input_data["user_email"] == "jane@example.com"

        # Verify dependency chain
        score = service.get_task(titles["Compute score for Jane Smith"])
        assert score.status == TaskStatus.BLOCKED
        assert titles["Gather info for Jane Smith"] in score.dependencies

        feedback = service.get_task(titles["Give feedback to Jane Smith"])
        assert feedback.status == TaskStatus.BLOCKED
        assert titles["Compute score for Jane Smith"] in feedback.dependencies

        # Verify labels
        assert "onboarding" in gather.labels
        assert "intake" in gather.labels

    def test_same_template_two_users(self, service, meta) -> None:
        """The same template can be instantiated for different users."""
        template_path = str(DATA_DIR / "todolist_onboarding.yaml")

        titles_a = load_todolist_file(
            service,
            meta,
            template_path,
            context={"user_id": "u1", "user_name": "Alice", "user_email": "a@x.com"},
        )
        titles_b = load_todolist_file(
            service,
            meta,
            template_path,
            context={"user_id": "u2", "user_name": "Bob", "user_email": "b@x.com"},
        )

        # Each user gets their own list
        assert len(service.list_tasks("onboarding-u1")) == 4
        assert len(service.list_tasks("onboarding-u2")) == 4

        # Tasks have different titles
        assert "Gather info for Alice" in titles_a
        assert "Gather info for Bob" in titles_b

        # No cross-contamination
        alice_task = service.get_task(titles_a["Gather info for Alice"])
        bob_task = service.get_task(titles_b["Gather info for Bob"])
        assert alice_task.input_data["user_name"] == "Alice"
        assert bob_task.input_data["user_name"] == "Bob"
