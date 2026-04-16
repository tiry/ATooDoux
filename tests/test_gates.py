"""Tests for gate service (async coordination primitives)."""

from datetime import UTC, datetime, timedelta

import pytest

from agenttoodoux.db import DBManager
from agenttoodoux.errors import InvalidStateError, OwnershipError
from agenttoodoux.gates import GateService
from agenttoodoux.metadata import ExecutionMetadata
from agenttoodoux.models import GateStatus, GateType, TaskStatus
from agenttoodoux.service import TaskService
from agenttoodoux.storage.local import LocalStorageProvider


@pytest.fixture
def svc(tmp_path):
    """Provide TaskService + GateService pair."""
    db = DBManager("sqlite:///:memory:")
    db.create_tables()
    storage = LocalStorageProvider(str(tmp_path / "store"))
    task_svc = TaskService(db=db, storage=storage)
    gate_svc = GateService(db=db)
    return task_svc, gate_svc


@pytest.fixture
def meta():
    return ExecutionMetadata(agent_id="agent-a")


class TestHumanGate:
    """Tests for human approval gates."""

    def test_add_human_gate_sets_task_gated(self, svc, meta) -> None:
        """Adding a human gate sets the task status to GATED."""
        task_svc, gate_svc = svc
        task = task_svc.create_task(meta, list_id="list-1", title="Needs approval")
        gate = gate_svc.add_human_gate(task.task_id, approvers=["qa-lead"])

        assert gate.gate_type == GateType.HUMAN
        assert gate.status == GateStatus.PENDING
        assert gate.approvers == ["qa-lead"]

        refreshed = task_svc.get_task(task.task_id)
        assert refreshed.status == TaskStatus.GATED

    def test_approve_human_gate_unblocks_task(self, svc, meta) -> None:
        """Approving a human gate moves task back to PENDING."""
        task_svc, gate_svc = svc
        task = task_svc.create_task(meta, list_id="list-1", title="Approve me")
        gate = gate_svc.add_human_gate(task.task_id, approvers=["qa-lead"])

        approved = gate_svc.approve_gate("qa-lead", gate.gate_id)
        assert approved.status == GateStatus.APPROVED

        refreshed = task_svc.get_task(task.task_id)
        assert refreshed.status == TaskStatus.PENDING

    def test_approve_require_all(self, svc, meta) -> None:
        """With require_all, all approvers must approve."""
        task_svc, gate_svc = svc
        task = task_svc.create_task(meta, list_id="list-1", title="Both approve")
        gate = gate_svc.add_human_gate(
            task.task_id, approvers=["lead-a", "lead-b"], require_all=True
        )

        # First approval: task stays gated
        gate_svc.approve_gate("lead-a", gate.gate_id)
        assert task_svc.get_task(task.task_id).status == TaskStatus.GATED

        # Second approval: task unblocks
        gate_svc.approve_gate("lead-b", gate.gate_id)
        assert task_svc.get_task(task.task_id).status == TaskStatus.PENDING

    def test_unauthorized_approver_raises(self, svc, meta) -> None:
        """An agent not in the approvers list cannot approve."""
        task_svc, gate_svc = svc
        task = task_svc.create_task(meta, list_id="list-1", title="Restricted")
        gate = gate_svc.add_human_gate(task.task_id, approvers=["qa-lead"])

        with pytest.raises(OwnershipError):
            gate_svc.approve_gate("rando", gate.gate_id)

    def test_gated_task_not_claimable(self, svc, meta) -> None:
        """A gated task cannot be claimed."""
        task_svc, gate_svc = svc
        task = task_svc.create_task(meta, list_id="list-1", title="Gated")
        gate_svc.add_human_gate(task.task_id, approvers=["qa-lead"])

        with pytest.raises(InvalidStateError):
            task_svc.claim_task(meta, task_id=task.task_id)


class TestTimerGate:
    """Tests for timer gates."""

    def test_add_timer_gate(self, svc, meta) -> None:
        """A timer gate sets an expiration time."""
        task_svc, gate_svc = svc
        task = task_svc.create_task(meta, list_id="list-1", title="Wait")
        gate = gate_svc.add_timer_gate(task.task_id, duration_seconds=3600)

        assert gate.gate_type == GateType.TIMER
        assert gate.expires_at is not None

    def test_check_gates_resolves_expired_timer(self, svc, meta) -> None:
        """check_gates approves expired timer gates."""
        task_svc, gate_svc = svc
        task = task_svc.create_task(meta, list_id="list-1", title="Timer")
        gate = gate_svc.add_timer_gate(task.task_id, duration_seconds=1)

        # Force expiry by updating the gate directly
        with task_svc.db.get_session() as session:
            from agenttoodoux.models import Gate

            g = session.get(Gate, gate.gate_id)
            g.expires_at = datetime.now(UTC) - timedelta(seconds=60)

        unblocked = gate_svc.check_gates()
        assert task.task_id in unblocked

        refreshed = task_svc.get_task(task.task_id)
        assert refreshed.status == TaskStatus.PENDING

    def test_unexpired_timer_not_resolved(self, svc, meta) -> None:
        """check_gates does not resolve unexpired timers."""
        task_svc, gate_svc = svc
        task = task_svc.create_task(meta, list_id="list-1", title="Future")
        gate_svc.add_timer_gate(task.task_id, duration_seconds=9999)

        unblocked = gate_svc.check_gates()
        assert unblocked == []
        assert task_svc.get_task(task.task_id).status == TaskStatus.GATED


class TestExternalGate:
    """Tests for external push-based gates."""

    def test_resolve_external_gate(self, svc, meta) -> None:
        """Resolving with matching status approves the gate."""
        task_svc, gate_svc = svc
        task = task_svc.create_task(meta, list_id="list-1", title="CI")
        gate = gate_svc.add_external_gate(
            task.task_id,
            external_type="github_ci",
            external_ref="run/123",
            expected_status="success",
        )

        resolved = gate_svc.resolve_external_gate(gate.gate_id, "success")
        assert resolved.status == GateStatus.APPROVED
        assert task_svc.get_task(task.task_id).status == TaskStatus.PENDING

    def test_wrong_status_keeps_pending(self, svc, meta) -> None:
        """Resolving with wrong status does not approve."""
        task_svc, gate_svc = svc
        task = task_svc.create_task(meta, list_id="list-1", title="CI fail")
        gate = gate_svc.add_external_gate(
            task.task_id,
            external_type="github_ci",
            external_ref="run/456",
            expected_status="success",
        )

        resolved = gate_svc.resolve_external_gate(gate.gate_id, "failure")
        assert resolved.status == GateStatus.PENDING
        assert task_svc.get_task(task.task_id).status == TaskStatus.GATED


class TestSkipGate:
    """Tests for emergency gate override."""

    def test_skip_gate_unblocks_task(self, svc, meta) -> None:
        """Skipping a gate moves the task to PENDING."""
        task_svc, gate_svc = svc
        task = task_svc.create_task(meta, list_id="list-1", title="Emergency")
        gate = gate_svc.add_human_gate(task.task_id, approvers=["qa-lead"])

        skipped = gate_svc.skip_gate(gate.gate_id, "Emergency deploy")
        assert skipped.status == GateStatus.SKIPPED
        assert skipped.reason == "Emergency deploy"
        assert task_svc.get_task(task.task_id).status == TaskStatus.PENDING


class TestMultipleGates:
    """Tests for tasks with multiple gates."""

    def test_all_gates_must_resolve(self, svc, meta) -> None:
        """A task with multiple gates stays gated until all resolve."""
        task_svc, gate_svc = svc
        task = task_svc.create_task(meta, list_id="list-1", title="Multi-gated")
        g1 = gate_svc.add_human_gate(task.task_id, approvers=["qa"])
        g2 = gate_svc.add_human_gate(task.task_id, approvers=["sec"])

        # Approve first gate: still gated
        gate_svc.approve_gate("qa", g1.gate_id)
        assert task_svc.get_task(task.task_id).status == TaskStatus.GATED

        # Approve second gate: now pending
        gate_svc.approve_gate("sec", g2.gate_id)
        assert task_svc.get_task(task.task_id).status == TaskStatus.PENDING

    def test_list_gates(self, svc, meta) -> None:
        """list_gates returns all gates for a task."""
        task_svc, gate_svc = svc
        task = task_svc.create_task(meta, list_id="list-1", title="Has gates")
        gate_svc.add_human_gate(task.task_id, approvers=["qa"])
        gate_svc.add_timer_gate(task.task_id, duration_seconds=60)

        gates = gate_svc.list_gates(task.task_id)
        assert len(gates) == 2
        types = {g.gate_type for g in gates}
        assert types == {GateType.HUMAN, GateType.TIMER}
