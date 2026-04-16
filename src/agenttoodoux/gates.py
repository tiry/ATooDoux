"""Gate service for async coordination in AgentTooDoux.

Manages gates -- async primitives that block tasks until conditions
are met. Types: human (approval), timer (expiry), external (push).
"""

from datetime import UTC, datetime, timedelta

from agenttoodoux.db import DBManager
from agenttoodoux.errors import (
    GateNotFoundError,
    InvalidStateError,
    OwnershipError,
    TaskNotFoundError,
)
from agenttoodoux.models import Gate, GateStatus, GateType, Task, TaskStatus


class GateService:
    """Manages async coordination gates on tasks."""

    def __init__(self, db: DBManager) -> None:
        self.db = db

    def add_human_gate(self, task_id: str, approvers: list[str], require_all: bool = False) -> Gate:
        """Add a human approval gate to a task. Sets task to GATED."""
        return self._add_gate(
            task_id=task_id,
            gate_type=GateType.HUMAN,
            approvers=approvers,
            require_all=require_all,
        )

    def add_timer_gate(self, task_id: str, duration_seconds: int) -> Gate:
        """Add a timer gate that expires after a duration. Sets task to GATED."""
        expires_at = datetime.now(UTC) + timedelta(seconds=duration_seconds)
        return self._add_gate(task_id=task_id, gate_type=GateType.TIMER, expires_at=expires_at)

    def add_external_gate(
        self, task_id: str, external_type: str, external_ref: str, expected_status: str = "success"
    ) -> Gate:
        """Add an external gate (CI, PR, etc.). Sets task to GATED."""
        return self._add_gate(
            task_id=task_id,
            gate_type=GateType.EXTERNAL,
            external_type=external_type,
            external_ref=external_ref,
            external_status=expected_status,
        )

    def approve_gate(self, approver_id: str, gate_id: str) -> Gate:
        """Approve a human gate. Idempotent for duplicate approvals on
        a pending gate. Raises InvalidStateError if already resolved."""
        with self.db.get_session() as session:
            gate = self._get_gate(session, gate_id)
            if gate.gate_type != GateType.HUMAN:
                raise InvalidStateError(f"Gate {gate_id} is not a human gate")
            if gate.status != GateStatus.PENDING:
                raise InvalidStateError(f"Gate {gate_id} is already {gate.status.value}")
            if gate.approvers and approver_id not in gate.approvers:
                raise OwnershipError(f"{approver_id} is not an authorized approver")

            approved_by = list(gate.approved_by or [])
            if approver_id not in approved_by:
                approved_by.append(approver_id)
            gate.approved_by = approved_by

            # Check if approval condition is met
            if gate.require_all:
                all_approved = set(gate.approvers or []).issubset(set(approved_by))
            else:
                all_approved = len(approved_by) > 0

            if all_approved:
                gate.status = GateStatus.APPROVED
                gate.resolved_at = datetime.now(UTC)
                self._maybe_ungate_task(session, gate.task_id)

            return self._snapshot_gate(gate)

    def resolve_external_gate(self, gate_id: str, status: str) -> Gate:
        """Resolve an external gate by pushing a status. Unblocks if match."""
        with self.db.get_session() as session:
            gate = self._get_gate(session, gate_id)
            if gate.gate_type != GateType.EXTERNAL:
                raise InvalidStateError(f"Gate {gate_id} is not an external gate")
            if gate.status != GateStatus.PENDING:
                raise InvalidStateError(f"Gate {gate_id} is already {gate.status.value}")

            if status == gate.external_status:
                gate.status = GateStatus.APPROVED
                gate.resolved_at = datetime.now(UTC)
                self._maybe_ungate_task(session, gate.task_id)

            return self._snapshot_gate(gate)

    def skip_gate(self, gate_id: str, reason: str) -> Gate:
        """Emergency override: skip a gate regardless of conditions."""
        with self.db.get_session() as session:
            gate = self._get_gate(session, gate_id)
            if gate.status != GateStatus.PENDING:
                raise InvalidStateError(f"Gate {gate_id} is already {gate.status.value}")
            gate.status = GateStatus.SKIPPED
            gate.reason = reason
            gate.resolved_at = datetime.now(UTC)
            self._maybe_ungate_task(session, gate.task_id)
            return self._snapshot_gate(gate)

    def check_gates(self) -> list[str]:
        """Poll timer gates; resolve expired ones. Returns unblocked task IDs."""
        now = datetime.now(UTC)
        unblocked: list[str] = []
        with self.db.get_session() as session:
            expired = (
                session.query(Gate)
                .filter(
                    Gate.gate_type == GateType.TIMER,
                    Gate.status == GateStatus.PENDING,
                    Gate.expires_at <= now,
                )
                .all()
            )
            for gate in expired:
                gate.status = GateStatus.APPROVED
                gate.resolved_at = now
                if self._maybe_ungate_task(session, gate.task_id):
                    unblocked.append(gate.task_id)
        return unblocked

    def get_gate(self, gate_id: str) -> Gate:
        """Retrieve a gate by ID."""
        with self.db.get_session() as session:
            gate = self._get_gate(session, gate_id)
            return self._snapshot_gate(gate)

    def list_gates(self, task_id: str) -> list[Gate]:
        """List all gates for a task."""
        with self.db.get_session() as session:
            gates = session.query(Gate).filter(Gate.task_id == task_id).all()
            return [self._snapshot_gate(g) for g in gates]

    def _add_gate(self, task_id: str, gate_type: GateType, **kwargs) -> Gate:
        with self.db.get_session() as session:
            task = session.get(Task, task_id)
            if task is None:
                raise TaskNotFoundError(f"Task not found: {task_id}")
            terminal = {TaskStatus.COMPLETED, TaskStatus.FAILED, TaskStatus.SKIPPED}
            if task.status in terminal:
                raise InvalidStateError(f"Cannot gate task {task_id} (status: {task.status.value})")
            task.status = TaskStatus.GATED
            gate = Gate(task_id=task_id, gate_type=gate_type, **kwargs)
            session.add(gate)
            session.flush()
            return self._snapshot_gate(gate)

    @staticmethod
    def _get_gate(session, gate_id: str) -> Gate:
        gate = session.get(Gate, gate_id)
        if gate is None:
            raise GateNotFoundError(f"Gate not found: {gate_id}")
        return gate

    @staticmethod
    def _maybe_ungate_task(session, task_id: str) -> bool:
        """If all gates resolved: check deps, set PENDING or BLOCKED."""
        pending_gates = (
            session.query(Gate)
            .filter(Gate.task_id == task_id, Gate.status == GateStatus.PENDING)
            .count()
        )
        if pending_gates > 0:
            return False
        task = session.get(Task, task_id)
        if not task or task.status != TaskStatus.GATED:
            return False
        deps = task.dependencies or []
        if deps:
            from agenttoodoux.helpers import _all_deps_resolved

            if not _all_deps_resolved(session, deps):
                task.status = TaskStatus.BLOCKED
                return False
        task.status = TaskStatus.PENDING
        return True

    @staticmethod
    def _snapshot_gate(gate: Gate) -> Gate:
        from agenttoodoux.helpers import snapshot_gate

        return snapshot_gate(gate)
