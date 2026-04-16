"""AgentTooDoux - Structured coordination layer for multi-agent task management.

This package provides the core APIs for creating, claiming, completing,
and managing tasks across autonomous agents.

Usage::

    from agenttoodoux import create_service, ExecutionMetadata

    service = create_service()
    meta = ExecutionMetadata(agent_id="my-agent", workspace_context="dev")
    task = service.create_task(meta, list_id="my-list", title="Do work")
"""

from agenttoodoux.config import Settings
from agenttoodoux.errors import (
    InvalidStateError,
    OwnershipError,
    TaskNotFoundError,
    TaskServiceError,
)
from agenttoodoux.loader import load_todolist_file, load_todolist_yaml
from agenttoodoux.manifest import ArtifactEntry, Manifest
from agenttoodoux.metadata import ExecutionMetadata
from agenttoodoux.models import Task, TaskStatus
from agenttoodoux.reaper import HeartbeatReaper
from agenttoodoux.serialization import (
    export_tasks_json,
    export_tasks_to_file,
    export_tasks_yaml,
    import_tasks_from_file,
    import_tasks_json,
    import_tasks_yaml,
)
from agenttoodoux.service import TaskService

__all__ = [
    "ArtifactEntry",
    "ExecutionMetadata",
    "HeartbeatReaper",
    "InvalidStateError",
    "Manifest",
    "OwnershipError",
    "Settings",
    "Task",
    "TaskNotFoundError",
    "TaskService",
    "TaskServiceError",
    "TaskStatus",
    "create_service",
    "export_tasks_json",
    "export_tasks_to_file",
    "export_tasks_yaml",
    "import_tasks_from_file",
    "import_tasks_json",
    "import_tasks_yaml",
    "load_todolist_file",
    "load_todolist_yaml",
]


def create_service(settings: Settings | None = None) -> TaskService:
    """Factory function to create a fully wired TaskService.

    Creates the database manager, storage provider, and task service
    based on the provided settings (or environment-loaded defaults).

    Args:
        settings: Optional Settings override. If None, loads from
                  environment variables with ATD_ prefix.

    Returns:
        A configured TaskService ready to use.
    """
    from agenttoodoux.db import DBManager
    from agenttoodoux.storage.local import LocalStorageProvider

    if settings is None:
        settings = Settings()

    db = DBManager(settings.database_url)
    db.create_tables()

    if settings.storage_type == "local":
        storage = LocalStorageProvider(settings.storage_root)
    else:
        raise ValueError(
            f"Unsupported storage type: {settings.storage_type}. "
            "Only 'local' is currently implemented."
        )

    return TaskService(db=db, storage=storage)
