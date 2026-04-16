"""AgentTooDoux - Structured coordination layer for multi-agent task management.

Usage::

    from agenttoodoux import create_service, ExecutionMetadata

    service = create_service()
    meta = ExecutionMetadata(agent_id="my-agent")
    task = service.create_task(meta, list_id="my-list", title="Do work")
"""

from importlib.metadata import version as _pkg_version

__version__ = _pkg_version("agenttoodoux")

from agenttoodoux.config import Settings
from agenttoodoux.errors import (
    GateNotFoundError,
    InvalidStateError,
    OwnershipError,
    TaskNotFoundError,
    TaskServiceError,
)
from agenttoodoux.gates import GateService
from agenttoodoux.loader import load_todolist_file, load_todolist_yaml
from agenttoodoux.manifest import ArtifactEntry, Manifest
from agenttoodoux.metadata import ExecutionMetadata
from agenttoodoux.models import Gate, GateStatus, GateType, Task, TaskStatus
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
from agenttoodoux.tools import SYSTEM_PROMPT, TOOL_DEFINITIONS, ToolDef

__all__ = [
    "ArtifactEntry",
    "ExecutionMetadata",
    "Gate",
    "GateNotFoundError",
    "GateService",
    "GateStatus",
    "GateType",
    "HeartbeatReaper",
    "InvalidStateError",
    "Manifest",
    "OwnershipError",
    "SYSTEM_PROMPT",
    "Settings",
    "TOOL_DEFINITIONS",
    "Task",
    "TaskNotFoundError",
    "TaskService",
    "TaskServiceError",
    "TaskStatus",
    "ToolDef",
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
    """Factory function to create a fully wired TaskService."""
    from agenttoodoux.db import DBManager
    from agenttoodoux.storage.local import LocalStorageProvider

    if settings is None:
        settings = Settings()

    db = DBManager(settings.database_url)
    db.create_tables()

    if settings.storage_type == "local":
        storage = LocalStorageProvider(settings.storage_root)
    else:
        raise ValueError(f"Unsupported storage type: {settings.storage_type}")

    return TaskService(db=db, storage=storage)
