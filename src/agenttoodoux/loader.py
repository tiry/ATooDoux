"""Todolist loader for AgentTooDoux.

Loads human-authored todolist YAML files and creates tasks via
the TaskService, resolving title-based dependencies, parent
references, and discovered_from links to real task IDs.

Supports all task fields: type, priority, labels, and gates.
"""

from pathlib import Path

import yaml

from agenttoodoux.gates import GateService
from agenttoodoux.metadata import ExecutionMetadata
from agenttoodoux.service import TaskService


def load_todolist_yaml(
    service: TaskService,
    meta: ExecutionMetadata,
    data: str,
    gate_service: GateService | None = None,
) -> dict[str, str]:
    """Load a todolist from a YAML string and create tasks.

    The YAML format supports all task fields::

        list_id: "my-project"
        tasks:
          - title: "Design"
            type: "task"
            priority: 1
            labels: ["backend"]
          - title: "Implement"
            parent: "Design"
            dependencies: ["Design"]
            discovered_from: "Design"
          - title: "Approval"
            gate:
              type: human
              approvers: ["qa-lead"]

    Args:
        service: TaskService to create tasks in.
        meta: ExecutionMetadata identifying the creating agent.
        data: YAML string containing the todolist.
        gate_service: Optional GateService for creating gates.

    Returns:
        Mapping of task title to generated task_id.
    """
    parsed = yaml.safe_load(data)
    return _create_tasks(service, meta, parsed, gate_service)


def load_todolist_file(
    service: TaskService,
    meta: ExecutionMetadata,
    path: str,
    gate_service: GateService | None = None,
) -> dict[str, str]:
    """Load a todolist from a YAML file and create tasks."""
    content = Path(path).read_text(encoding="utf-8")
    return load_todolist_yaml(service, meta, content, gate_service)


def _create_tasks(
    service: TaskService,
    meta: ExecutionMetadata,
    yaml_data: dict,
    gate_service: GateService | None = None,
) -> dict[str, str]:
    """Create tasks from parsed YAML, resolving title-based references."""
    list_id = yaml_data["list_id"]
    title_to_id: dict[str, str] = {}

    for task_def in yaml_data["tasks"]:
        dep_titles = task_def.get("dependencies", [])
        dep_ids = [title_to_id[t] for t in dep_titles]

        parent_title = task_def.get("parent")
        parent_id = title_to_id[parent_title] if parent_title else None

        df_title = task_def.get("discovered_from")
        df_id = title_to_id[df_title] if df_title else None

        task = service.create_task(
            meta,
            list_id=list_id,
            title=task_def["title"],
            input_data=task_def.get("input_data"),
            parent_id=parent_id,
            dependencies=dep_ids if dep_ids else None,
            priority=task_def.get("priority"),
            task_type=task_def.get("type"),
            labels=task_def.get("labels"),
            discovered_from=df_id,
        )
        title_to_id[task_def["title"]] = task.task_id

        # Create gate if specified
        gate_def = task_def.get("gate")
        if gate_def and gate_service:
            _create_gate(gate_service, task.task_id, gate_def)

    return title_to_id


def _create_gate(gate_service: GateService, task_id: str, gate_def: dict) -> None:
    """Create a gate from a YAML gate definition."""
    gate_type = gate_def["type"]
    if gate_type == "human":
        gate_service.add_human_gate(
            task_id,
            approvers=gate_def.get("approvers", []),
            require_all=gate_def.get("require_all", False),
        )
    elif gate_type == "timer":
        duration = _parse_duration(gate_def["duration"])
        gate_service.add_timer_gate(task_id, duration_seconds=duration)
    elif gate_type == "external":
        gate_service.add_external_gate(
            task_id,
            external_type=gate_def["external_type"],
            external_ref=gate_def["external_ref"],
            expected_status=gate_def.get("expected_status", "success"),
        )


def _parse_duration(duration_str: str) -> int:
    """Parse a duration string like '2h', '30m', '7d' to seconds.

    Raises:
        ValueError: If the string is empty, has no unit, negative, or unknown unit.
    """
    if not duration_str or len(duration_str) < 2:
        raise ValueError(f"Invalid duration: '{duration_str}' (expected e.g. '2h', '30m')")
    unit = duration_str[-1]
    multipliers = {"s": 1, "m": 60, "h": 3600, "d": 86400}
    if unit not in multipliers:
        raise ValueError(f"Unknown duration unit: '{unit}' in '{duration_str}'. Use s, m, h, or d.")
    try:
        value = int(duration_str[:-1])
    except ValueError as e:
        raise ValueError(f"Invalid duration value in '{duration_str}'") from e
    if value < 0:
        raise ValueError(f"Duration must be non-negative, got '{duration_str}'")
    return value * multipliers[unit]
