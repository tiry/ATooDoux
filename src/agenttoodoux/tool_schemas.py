"""Pydantic input schemas for AgentTooDoux tool definitions.

These models define the structured inputs for each tool that an
MCP host or function-calling framework can use for validation.
"""

from pydantic import BaseModel, Field


class CreateTaskInput(BaseModel):
    """Input schema for creating a new task."""

    list_id: str = Field(description="Identifier for the task list/project")
    title: str = Field(description="Brief description of the work to be done")
    task_type: str | None = Field(None, description="Category: bug, feature, task, epic, chore")
    priority: int | None = Field(None, description="0=critical, 1=high, 2=medium, 3=low, 4=backlog")
    labels: list[str] | None = Field(None, description="Tags for filtering")
    input_data: dict | None = Field(None, description="Structured parameters for task execution")
    parent_id: str | None = Field(None, description="Parent task UUID for nesting")
    dependencies: list[str] | None = Field(None, description="Task UUIDs that must complete first")
    discovered_from: str | None = Field(
        None, description="Task UUID where this work was discovered"
    )


class ClaimTaskInput(BaseModel):
    """Input schema for claiming a task."""

    list_id: str | None = Field(None, description="Claim next available from this list")
    task_id: str | None = Field(None, description="Claim a specific task by UUID")


class CompleteTaskInput(BaseModel):
    """Input schema for completing a task."""

    task_id: str = Field(description="UUID of the task to complete")
    artifact_names: list[str] | None = Field(None, description="Names of output artifacts")


class FailTaskInput(BaseModel):
    """Input schema for failing a task."""

    task_id: str = Field(description="UUID of the task to fail")
    reason: str = Field(description="Why the task failed")


class HeartbeatInput(BaseModel):
    """Input schema for sending a heartbeat."""

    task_id: str = Field(description="UUID of the claimed task")


class ListTasksInput(BaseModel):
    """Input schema for listing tasks."""

    list_id: str = Field(description="List/project identifier")
    status: str | None = Field(None, description="Filter by status")
    task_type: str | None = Field(None, description="Filter by task type")
    label: str | None = Field(None, description="Filter by label")


class ListReadyTasksInput(BaseModel):
    """Input schema for listing ready (claimable) tasks."""

    list_id: str = Field(description="List/project identifier")


class GetTaskInput(BaseModel):
    """Input schema for getting a single task."""

    task_id: str = Field(description="UUID of the task")


class ListSubtasksInput(BaseModel):
    """Input schema for listing subtasks."""

    parent_id: str = Field(description="UUID of the parent task")


class AddGateInput(BaseModel):
    """Input schema for adding a gate to a task."""

    task_id: str = Field(description="UUID of the task to gate")
    gate_type: str = Field(description="Gate type: human, timer, external")
    approvers: list[str] | None = Field(None, description="Approver agent IDs (human gate)")
    require_all: bool = Field(False, description="Require all approvers (human gate)")
    duration: str | None = Field(None, description="Duration e.g. '2h', '30m' (timer gate)")
    external_type: str | None = Field(None, description="External system type (external gate)")
    external_ref: str | None = Field(None, description="External reference ID (external gate)")


class ApproveGateInput(BaseModel):
    """Input schema for approving a human gate."""

    gate_id: str = Field(description="UUID of the gate to approve")


class SkipGateInput(BaseModel):
    """Input schema for emergency gate skip."""

    gate_id: str = Field(description="UUID of the gate to skip")
    reason: str = Field(description="Why the gate is being skipped")


class SkipTaskInput(BaseModel):
    """Input schema for skipping a task."""

    task_id: str = Field(description="UUID of the task to skip")
    reason: str = Field(description="Why the task is being skipped")
