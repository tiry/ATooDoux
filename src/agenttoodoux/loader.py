"""Todolist loader for AgentTooDoux.

Loads human-authored todolist YAML files (including parameterized
templates) and creates tasks via the TaskService, resolving
title-based references and variable placeholders to real values.

Supports all task fields: type, priority, labels, gates, and
template variables via a ``context`` parameter.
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
    context: dict[str, str] | None = None,
) -> dict[str, str]:
    """Load a todolist from a YAML string and create tasks.

    Supports parameterized templates with ``{variable}`` placeholders
    in any string value. Declare expected variables in the YAML::

        variables:
          - user_id
          - user_name
        list_id: "onboarding-{user_id}"
        tasks:
          - title: "Gather info for {user_name}"
            input_data:
              user_id: "{user_id}"

    Args:
        service: TaskService to create tasks in.
        meta: ExecutionMetadata identifying the creating agent.
        data: YAML string containing the todolist (or template).
        gate_service: Optional GateService for creating gates.
        context: Variable values for template substitution.

    Returns:
        Mapping of task title to generated task_id.

    Raises:
        ValueError: If template declares variables but context is missing,
                    or if required variables are not provided.
    """
    parsed = yaml.safe_load(data)
    parsed = _apply_context(parsed, context)
    return _create_tasks(service, meta, parsed, gate_service)


def load_todolist_file(
    service: TaskService,
    meta: ExecutionMetadata,
    path: str,
    gate_service: GateService | None = None,
    context: dict[str, str] | None = None,
) -> dict[str, str]:
    """Load a todolist from a YAML file and create tasks.

    Accepts an optional ``context`` dict for template variable
    substitution. See ``load_todolist_yaml`` for details.
    """
    content = Path(path).read_text(encoding="utf-8")
    return load_todolist_yaml(service, meta, content, gate_service, context)


def _apply_context(parsed: dict, context: dict[str, str] | None) -> dict:
    """Validate declared variables and apply context substitution.

    If the YAML declares a ``variables`` key, all listed variables
    must be present in ``context``. The ``variables`` key is removed
    from the result before returning.
    """
    declared = parsed.pop("variables", None)

    if declared and not context:
        raise ValueError(f"Template declares variables {declared} but no context provided")
    if declared and context:
        missing = [v for v in declared if v not in context]
        if missing:
            raise ValueError(f"Missing template variables: {missing}")

    if context:
        return _resolve_variables(parsed, context)
    return parsed


def _resolve_variables(data, context: dict[str, str]):  # noqa: ANN001
    """Recursively substitute {key} placeholders in all string values."""
    if isinstance(data, str):
        try:
            return data.format_map(context)
        except KeyError:
            return data  # leave unresolved placeholders as-is
    if isinstance(data, dict):
        return {k: _resolve_variables(v, context) for k, v in data.items()}
    if isinstance(data, list):
        return [_resolve_variables(item, context) for item in data]
    return data  # int, float, bool, None -- pass through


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
