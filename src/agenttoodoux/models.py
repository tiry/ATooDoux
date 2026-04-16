"""SQLAlchemy data models for AgentTooDoux.

Defines the Task and Gate tables, and associated enums.
"""

import enum
import uuid
from datetime import UTC, datetime

from sqlalchemy import Boolean, DateTime, Enum, Index, Integer, String, Text
from sqlalchemy.orm import DeclarativeBase, Mapped, mapped_column
from sqlalchemy.types import JSON


class TaskStatus(enum.StrEnum):
    """Possible states for a task in the system."""

    PENDING = "pending"
    CLAIMED = "claimed"
    COMPLETED = "completed"
    FAILED = "failed"
    BLOCKED = "blocked"
    GATED = "gated"
    SKIPPED = "skipped"


class GateType(enum.StrEnum):
    """Types of async coordination gates."""

    HUMAN = "human"
    TIMER = "timer"
    EXTERNAL = "external"


class GateStatus(enum.StrEnum):
    """Lifecycle states for a gate."""

    PENDING = "pending"
    APPROVED = "approved"
    SKIPPED = "skipped"


class Base(DeclarativeBase):
    """Base class for all SQLAlchemy models."""

    pass


def _generate_uuid() -> str:
    return str(uuid.uuid4())


def _utcnow() -> datetime:
    return datetime.now(UTC)


class Task(Base):
    """Represents a unit of work in the AgentTooDoux system."""

    __tablename__ = "tasks"
    __table_args__ = (Index("ix_tasks_list_status", "list_id", "status"),)

    task_id: Mapped[str] = mapped_column(String(36), primary_key=True, default=_generate_uuid)
    list_id: Mapped[str] = mapped_column(String(36), nullable=False, index=True)
    parent_id: Mapped[str | None] = mapped_column(String(36), nullable=True)
    status: Mapped[TaskStatus] = mapped_column(
        Enum(TaskStatus), nullable=False, default=TaskStatus.PENDING
    )
    title: Mapped[str] = mapped_column(Text, nullable=False)
    task_type: Mapped[str | None] = mapped_column(String(50), nullable=True)
    priority: Mapped[int | None] = mapped_column(Integer, nullable=True)
    labels: Mapped[list[str] | None] = mapped_column(JSON, nullable=True, default=list)
    input_data: Mapped[dict | None] = mapped_column(JSON, nullable=True)
    rel_path: Mapped[str] = mapped_column(String(255), nullable=False)
    claimed_by: Mapped[str | None] = mapped_column(String(255), nullable=True)
    heartbeat: Mapped[datetime | None] = mapped_column(DateTime(timezone=True), nullable=True)
    dependencies: Mapped[list[str] | None] = mapped_column(JSON, nullable=True, default=list)
    discovered_from: Mapped[str | None] = mapped_column(String(36), nullable=True)
    failure_reason: Mapped[str | None] = mapped_column(Text, nullable=True)
    created_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), nullable=False, default=_utcnow
    )
    updated_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), nullable=False, default=_utcnow, onupdate=_utcnow
    )

    def __repr__(self) -> str:
        p = f" P{self.priority}" if self.priority is not None else ""
        return f"<Task {self.task_id} [{self.status.value}]{p} '{self.title}'>"

    def to_dict(self) -> dict:
        """Serialize the task to a plain dictionary."""
        return {
            "task_id": self.task_id,
            "list_id": self.list_id,
            "parent_id": self.parent_id,
            "status": self.status.value if self.status else None,
            "title": self.title,
            "task_type": self.task_type,
            "priority": self.priority,
            "labels": self.labels,
            "input_data": self.input_data,
            "rel_path": self.rel_path,
            "claimed_by": self.claimed_by,
            "heartbeat": self.heartbeat.isoformat() if self.heartbeat else None,
            "dependencies": self.dependencies,
            "discovered_from": self.discovered_from,
            "failure_reason": self.failure_reason,
            "created_at": self.created_at.isoformat() if self.created_at else None,
            "updated_at": self.updated_at.isoformat() if self.updated_at else None,
        }

    @classmethod
    def from_dict(cls, data: dict) -> "Task":
        """Construct a Task from a dictionary."""
        parsed = dict(data)
        if "status" in parsed and parsed["status"] is not None:
            parsed["status"] = TaskStatus(parsed["status"])
        for field in ("heartbeat", "created_at", "updated_at"):
            val = parsed.get(field)
            if isinstance(val, str):
                parsed[field] = datetime.fromisoformat(val)
        return cls(**parsed)


class Gate(Base):
    """Async coordination primitive that blocks a task until a condition is met."""

    __tablename__ = "gates"

    gate_id: Mapped[str] = mapped_column(String(36), primary_key=True, default=_generate_uuid)
    task_id: Mapped[str] = mapped_column(String(36), nullable=False, index=True)
    gate_type: Mapped[GateType] = mapped_column(Enum(GateType), nullable=False)
    status: Mapped[GateStatus] = mapped_column(
        Enum(GateStatus), nullable=False, default=GateStatus.PENDING
    )
    # Human gate
    approvers: Mapped[list[str] | None] = mapped_column(JSON, nullable=True)
    require_all: Mapped[bool] = mapped_column(Boolean, nullable=False, default=False)
    approved_by: Mapped[list[str] | None] = mapped_column(JSON, nullable=True, default=list)
    # Timer gate
    expires_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True), nullable=True)
    # External gate
    external_type: Mapped[str | None] = mapped_column(String(100), nullable=True)
    external_ref: Mapped[str | None] = mapped_column(String(255), nullable=True)
    external_status: Mapped[str | None] = mapped_column(String(50), nullable=True)
    # Common
    reason: Mapped[str | None] = mapped_column(Text, nullable=True)
    created_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), nullable=False, default=_utcnow
    )
    resolved_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True), nullable=True)

    def __repr__(self) -> str:
        return f"<Gate {self.gate_id} [{self.gate_type.value}:{self.status.value}]>"
