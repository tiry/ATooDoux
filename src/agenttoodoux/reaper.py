"""Heartbeat reaper for stale task recovery.

Monitors claimed tasks and returns those with expired heartbeats
back to pending status, enabling deadlock recovery.
"""

import logging
import time
from datetime import UTC, datetime, timedelta

from sqlalchemy import update

from agenttoodoux.db import DBManager
from agenttoodoux.models import Task, TaskStatus

logger = logging.getLogger(__name__)


class HeartbeatReaper:
    """Reaps stale claimed tasks based on heartbeat TTL.

    Tasks that have been claimed but have not sent a heartbeat
    within the TTL window are returned to pending status.

    Attributes:
        db: Database manager for task queries.
        ttl_seconds: Maximum seconds between heartbeats before reaping.
    """

    def __init__(self, db: DBManager, ttl_seconds: int) -> None:
        """Initialize the reaper.

        Args:
            db: Database manager instance.
            ttl_seconds: Time-to-live in seconds for heartbeats.
        """
        self.db = db
        self.ttl_seconds = ttl_seconds

    def reap(self) -> list[str]:
        """Perform a single reap sweep.

        Finds all claimed tasks whose heartbeat is older than the TTL
        and atomically resets them to pending. Returns only the IDs
        that were actually updated.

        Returns:
            List of task IDs that were reaped.
        """
        cutoff = datetime.now(UTC) - timedelta(seconds=self.ttl_seconds)

        with self.db.get_session() as session:
            # Single atomic UPDATE targeting stale claimed tasks
            result = session.execute(
                update(Task)
                .where(
                    Task.status == TaskStatus.CLAIMED,
                    Task.heartbeat < cutoff,
                )
                .values(
                    status=TaskStatus.PENDING,
                    claimed_by=None,
                    heartbeat=None,
                )
            )

            if result.rowcount == 0:
                return []

            # Query the tasks we just reset to get their IDs
            reaped_tasks = (
                session.query(Task.task_id)
                .filter(
                    Task.status == TaskStatus.PENDING,
                    Task.claimed_by.is_(None),
                    Task.heartbeat.is_(None),
                    Task.updated_at >= cutoff,
                )
                .all()
            )
            reaped_ids = [t.task_id for t in reaped_tasks]

        for task_id in reaped_ids:
            logger.info("Reaped stale task: %s", task_id)

        return reaped_ids

    def run(self, interval_seconds: int = 60, max_iterations: int | None = None) -> None:
        """Run the reaper loop at a fixed interval.

        Args:
            interval_seconds: Seconds between reap sweeps.
            max_iterations: If set, stop after this many iterations.
                            Use None for infinite loop (production).
        """
        iteration = 0
        while max_iterations is None or iteration < max_iterations:
            try:
                reaped = self.reap()
                if reaped:
                    logger.info("Reaped %d stale tasks", len(reaped))
            except Exception:
                logger.exception("Error during reap sweep")
            iteration += 1
            if max_iterations is None or iteration < max_iterations:
                time.sleep(interval_seconds)
