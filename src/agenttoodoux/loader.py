"""Todolist loader for AgentTooDoux.

Loads human-authored todolist YAML files and creates tasks via
the TaskService, resolving title-based dependencies and parent
references to real task IDs.

This handles the "planning" format where tasks reference dependencies
and parents by title rather than UUID, as opposed to the "export"
format in serialization.py which uses fully-specified task dicts.
"""

from pathlib import Path

import yaml

from agenttoodoux.metadata import ExecutionMetadata
from agenttoodoux.service import TaskService


def load_todolist_yaml(
    service: TaskService,
    meta: ExecutionMetadata,
    data: str,
) -> dict[str, str]:
    """Load a todolist from a YAML string and create tasks.

    The YAML format is human-friendly, with dependencies and parent
    declared by task title rather than UUID::

        list_id: "my-project"
        tasks:
          - title: "Parent task"
            input_data: {key: "value"}
          - title: "Child task"
            parent: "Parent task"
            dependencies:
              - "Parent task"

    Tasks must be listed in topological order (dependencies and parents
    before their dependents/children). Titles must be unique.

    Args:
        service: TaskService to create tasks in.
        meta: ExecutionMetadata identifying the agent creating the tasks.
        data: YAML string containing the todolist.

    Returns:
        Mapping of task title to generated task_id.

    Raises:
        KeyError: If a dependency or parent references a title not yet created.
        yaml.YAMLError: If the YAML is malformed.
    """
    parsed = yaml.safe_load(data)
    return _create_tasks(service, meta, parsed)


def load_todolist_file(
    service: TaskService,
    meta: ExecutionMetadata,
    path: str,
) -> dict[str, str]:
    """Load a todolist from a YAML file and create tasks.

    Convenience wrapper around load_todolist_yaml that reads
    from a file path.

    Args:
        service: TaskService to create tasks in.
        meta: ExecutionMetadata identifying the agent creating the tasks.
        path: Path to a .yaml or .yml file.

    Returns:
        Mapping of task title to generated task_id.
    """
    content = Path(path).read_text(encoding="utf-8")
    return load_todolist_yaml(service, meta, content)


def _create_tasks(
    service: TaskService,
    meta: ExecutionMetadata,
    yaml_data: dict,
) -> dict[str, str]:
    """Create tasks from parsed YAML, resolving title-based references.

    Resolves both ``dependencies`` (list of titles) and ``parent``
    (single title) to real task UUIDs.

    Args:
        service: TaskService to create tasks in.
        meta: ExecutionMetadata for the creating agent.
        yaml_data: Parsed YAML dict with 'list_id' and 'tasks' keys.

    Returns:
        Mapping of task title to generated task_id.
    """
    list_id = yaml_data["list_id"]
    title_to_id: dict[str, str] = {}

    for task_def in yaml_data["tasks"]:
        dep_titles = task_def.get("dependencies", [])
        dep_ids = [title_to_id[t] for t in dep_titles]

        parent_title = task_def.get("parent")
        parent_id = title_to_id[parent_title] if parent_title else None

        task = service.create_task(
            meta,
            list_id=list_id,
            title=task_def["title"],
            input_data=task_def.get("input_data"),
            parent_id=parent_id,
            dependencies=dep_ids if dep_ids else None,
        )
        title_to_id[task_def["title"]] = task.task_id

    return title_to_id
