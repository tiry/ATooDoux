"""Task serialization for AgentTooDoux.

Provides import/export of task lists as JSON or YAML,
for backup, migration, and inter-system exchange.
"""

import json
from pathlib import Path

import yaml

from agenttoodoux.models import Task


def export_tasks_json(tasks: list[Task]) -> str:
    """Serialize a list of tasks to a JSON string.

    Args:
        tasks: List of Task objects to export.

    Returns:
        JSON string with an array of task dictionaries.
    """
    return json.dumps([t.to_dict() for t in tasks], indent=2)


def import_tasks_json(data: str) -> list[Task]:
    """Deserialize tasks from a JSON string.

    Args:
        data: JSON string containing an array of task dictionaries.

    Returns:
        List of detached Task objects (not persisted).
    """
    return [Task.from_dict(d) for d in json.loads(data)]


def export_tasks_yaml(tasks: list[Task]) -> str:
    """Serialize a list of tasks to a YAML string.

    Args:
        tasks: List of Task objects to export.

    Returns:
        YAML string with a list of task dictionaries.
    """
    return yaml.dump(
        [t.to_dict() for t in tasks],
        default_flow_style=False,
        sort_keys=False,
    )


def import_tasks_yaml(data: str) -> list[Task]:
    """Deserialize tasks from a YAML string.

    Args:
        data: YAML string containing a list of task dictionaries.

    Returns:
        List of detached Task objects (not persisted).
    """
    return [Task.from_dict(d) for d in yaml.safe_load(data)]


def export_tasks_to_file(tasks: list[Task], path: str) -> None:
    """Export tasks to a file, auto-detecting format from extension.

    Supports .json, .yaml, and .yml extensions.

    Args:
        tasks: List of Task objects to export.
        path: File path to write to.

    Raises:
        ValueError: If the file extension is not supported.
    """
    p = Path(path)
    suffix = p.suffix.lower()
    if suffix == ".json":
        p.write_text(export_tasks_json(tasks), encoding="utf-8")
    elif suffix in (".yaml", ".yml"):
        p.write_text(export_tasks_yaml(tasks), encoding="utf-8")
    else:
        raise ValueError(f"Unsupported file extension: {suffix}")


def import_tasks_from_file(path: str) -> list[Task]:
    """Import tasks from a file, auto-detecting format from extension.

    Supports .json, .yaml, and .yml extensions.

    Args:
        path: File path to read from.

    Returns:
        List of detached Task objects.

    Raises:
        ValueError: If the file extension is not supported.
    """
    p = Path(path)
    suffix = p.suffix.lower()
    data = p.read_text(encoding="utf-8")
    if suffix == ".json":
        return import_tasks_json(data)
    if suffix in (".yaml", ".yml"):
        return import_tasks_yaml(data)
    raise ValueError(f"Unsupported file extension: {suffix}")
