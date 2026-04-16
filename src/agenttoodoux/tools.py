"""MCP-ready tool definitions for AgentTooDoux.

Provides a registry of tool definitions with rich descriptions and
a system prompt for agent integration. Input schemas are defined
in tool_schemas.py. An external MCP host wraps these definitions.
"""

from pydantic import BaseModel, Field

from agenttoodoux.tool_schemas import (
    AddGateInput,
    ApproveGateInput,
    ClaimTaskInput,
    CompleteTaskInput,
    CreateTaskInput,
    FailTaskInput,
    GetTaskInput,
    HeartbeatInput,
    ListReadyTasksInput,
    ListSubtasksInput,
    ListTasksInput,
    SkipGateInput,
    SkipTaskInput,
)


class ToolDef(BaseModel):
    """A tool definition that an MCP host can register."""

    name: str
    description: str
    input_schema: type[BaseModel]
    service: str = Field(description="Which service: 'task' or 'gate'")
    method: str = Field(description="Method name on the service")


TOOL_DEFINITIONS: list[ToolDef] = [
    ToolDef(
        name="create_task",
        description=(
            "Create a new task in a todolist. Set priority (0=critical to "
            "4=backlog) to control claim ordering. Use task_type for "
            "categorization and labels for cross-cutting filtering. Set "
            "dependencies to block until others complete. Use parent_id "
            "for hierarchy."
        ),
        input_schema=CreateTaskInput,
        service="task",
        method="create_task",
    ),
    ToolDef(
        name="claim_task",
        description=(
            "Claim a task to work on it. Provide task_id for a specific "
            "task, or list_id to claim the highest-priority ready task."
        ),
        input_schema=ClaimTaskInput,
        service="task",
        method="claim_task",
    ),
    ToolDef(
        name="complete_task",
        description=(
            "Mark a claimed task as completed. Artifacts must exist in "
            "storage. A manifest with SHA-256 checksums is written. "
            "Completing a task unblocks dependent tasks."
        ),
        input_schema=CompleteTaskInput,
        service="task",
        method="complete_task",
    ),
    ToolDef(
        name="fail_task",
        description="Mark a claimed task as failed with a reason.",
        input_schema=FailTaskInput,
        service="task",
        method="fail_task",
    ),
    ToolDef(
        name="heartbeat",
        description="Send a heartbeat for a claimed task to prevent reaping.",
        input_schema=HeartbeatInput,
        service="task",
        method="heartbeat",
    ),
    ToolDef(
        name="list_tasks",
        description="List tasks in a project. Filter by status, type, or label.",
        input_schema=ListTasksInput,
        service="task",
        method="list_tasks",
    ),
    ToolDef(
        name="list_ready_tasks",
        description=(
            "List tasks that are immediately claimable: pending with all "
            "dependencies met. Ordered by priority."
        ),
        input_schema=ListReadyTasksInput,
        service="task",
        method="list_ready_tasks",
    ),
    ToolDef(
        name="get_task",
        description="Get full details of a single task by UUID.",
        input_schema=GetTaskInput,
        service="task",
        method="get_task",
    ),
    ToolDef(
        name="list_subtasks",
        description="List direct children of a parent task.",
        input_schema=ListSubtasksInput,
        service="task",
        method="list_subtasks",
    ),
    ToolDef(
        name="add_gate",
        description=(
            "Add an async coordination gate to a task. Human gates require "
            "approval. Timer gates expire after a duration. External gates "
            "are resolved by outside systems."
        ),
        input_schema=AddGateInput,
        service="gate",
        method="add_gate",
    ),
    ToolDef(
        name="approve_gate",
        description="Approve a human gate. Task unblocks when conditions are met.",
        input_schema=ApproveGateInput,
        service="gate",
        method="approve_gate",
    ),
    ToolDef(
        name="skip_gate",
        description="Emergency override: skip a gate regardless of conditions.",
        input_schema=SkipGateInput,
        service="gate",
        method="skip_gate",
    ),
    ToolDef(
        name="skip_task",
        description=(
            "Skip a task that cannot be completed for external reasons. "
            "Can skip from pending, blocked, claimed, or gated states. "
            "Skipping satisfies dependencies -- downstream tasks unblock."
        ),
        input_schema=SkipTaskInput,
        service="task",
        method="skip_task",
    ),
]

SYSTEM_PROMPT = """You have access to AgentTooDoux, a structured task management system.

Use it to:
- Break complex work into trackable tasks with create_task
- Set priorities (0=critical to 4=backlog) to control execution order
- Define dependencies between tasks to enforce ordering
- Use parent_id for hierarchical organization (epics -> features -> tasks)
- Claim tasks before working on them, send heartbeats during long work
- Complete tasks with artifacts for full traceability
- Skip tasks that cannot be done (skipping unblocks dependents)
- Use list_ready_tasks to see what's available before claiming
- Add gates when tasks need human approval or external coordination

Task management rules:
- Only have one task claimed (in_progress) at a time
- Complete, fail, or skip tasks promptly; stale claims get reaped
- Use skip_task when external factors prevent completion (vendor down, etc.)
- Update the task list when new work is discovered (use discovered_from)
- Use labels for cross-cutting concerns (security, performance, etc.)
"""
