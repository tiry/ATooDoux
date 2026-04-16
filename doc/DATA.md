# Data Structures Reference

Complete reference for all data types in the AgentTooDoux system.

## Task

The central data model. Stored in the `tasks` SQL table.

| Field | Type | Default | Nullable | Description |
|---|---|---|---|---|
| `task_id` | `str` (UUID, 36 chars) | Auto-generated UUID | No (PK) | Unique task identifier |
| `list_id` | `str` (UUID, 36 chars) | - | No | Grouping identifier for task sets |
| `parent_id` | `str` (UUID, 36 chars) | `None` | Yes | Parent task ID for subtasking |
| `status` | `TaskStatus` enum | `pending` | No | Current lifecycle state |
| `title` | `str` (Text) | - | No | Brief description of the work |
| `input_data` | `dict` (JSON) | `None` | Yes | Parameters for agent execution |
| `rel_path` | `str` (255 chars) | - | No | Relative folder path: `{list_id}/{task_id}/` |
| `claimed_by` | `str` (255 chars) | `None` | Yes | Agent ID that owns this task |
| `heartbeat` | `datetime` (UTC) | `None` | Yes | Last activity timestamp from the owning agent |
| `dependencies` | `list[str]` (JSON) | `[]` | Yes | Task IDs that must complete before this task |
| `failure_reason` | `str` (Text) | `None` | Yes | Description of why the task failed |
| `created_at` | `datetime` (UTC) | Now | No | When the task was created |
| `updated_at` | `datetime` (UTC) | Now | No | Last modification time (auto-updated) |

**Indexes**:
- Primary key on `task_id`
- Index on `list_id`
- Composite index on `(list_id, status)` for efficient claim and list queries

Source: `src/agenttoodoux/models.py`

## Subtasking

Tasks support multi-level nesting via `parent_id`. A task with a `parent_id` is a subtask of the referenced parent.

**Semantics**:
- **Validation**: `create_task()` verifies the parent task exists. Raises `TaskNotFoundError` if not.
- **Depth**: No limit -- tasks can be nested arbitrarily deep (parent -> child -> grandchild -> ...).
- **Independence**: `parent_id` and `dependencies` are orthogonal. A task can have both a parent (hierarchy) and dependencies (execution order).
- **Querying**: `list_subtasks(parent_id)` returns direct children only (not grandchildren). Supports optional status filter.
- **No cascade**: Completing or failing a parent does not affect children. Children must be managed independently.
- **Loader support**: The todolist YAML format supports a `parent` key referencing another task by title.

**Example hierarchy**:
```
Epic (parent_id=None)
  +-- Feature A (parent_id=Epic)
  |     +-- Task A1 (parent_id=Feature A)
  |     +-- Task A2 (parent_id=Feature A, depends on A1)
  +-- Feature B (parent_id=Epic)
        +-- Task B1 (parent_id=Feature B)
```

Source: `src/agenttoodoux/service.py`, `src/agenttoodoux/queries.py`

## TaskStatus

Enum (`StrEnum`) representing the lifecycle states of a task.

| Value | Description |
|---|---|
| `pending` | Ready to be claimed by an agent |
| `claimed` | Locked by an agent; work in progress |
| `completed` | Work finished, manifest written, status immutable |
| `failed` | Work failed with a recorded reason |
| `blocked` | Waiting for dependencies to complete |

### State Transitions

```
                    +-----------+
                    |  blocked  |
                    +-----+-----+
                          | (all deps completed)
                          v
  (created) -----> +-----------+      +------------+
                   |  pending  +----->|  claimed   |
                   +-----+-----+      +------+-----+
                         ^                   |
                         | (reaper TTL)      +-----> completed
                         +-------------------+
                                             +-----> failed
```

- `pending -> claimed`: Via `claim_task()` (atomic SQL update)
- `claimed -> completed`: Via `complete_task()` (validates artifacts, writes manifest)
- `claimed -> failed`: Via `fail_task()` (records reason)
- `claimed -> pending`: Via `HeartbeatReaper` (heartbeat TTL exceeded)
- `blocked -> pending`: Automatic when all dependency tasks reach `completed`

Source: `src/agenttoodoux/models.py`

## ExecutionMetadata

Pydantic model injected into every mutating API call for agent identity.

| Field | Type | Default | Validation | Description |
|---|---|---|---|---|
| `agent_id` | `str` | - | `min_length=1` | Unique identifier of the calling agent |
| `workspace_context` | `str` | `""` | - | Optional description of the agent's workspace or goal |

Source: `src/agenttoodoux/metadata.py`

## ArtifactEntry

Pydantic model describing a single output file produced by a task.

| Field | Type | Description |
|---|---|---|
| `name` | `str` | Human-readable name (e.g., `"output.json"`) |
| `type` | `str` | Category: `"data"`, `"log"`, `"report"`, etc. |
| `path` | `str` | Relative path within the task directory (e.g., `"output/output.json"`) |

Source: `src/agenttoodoux/manifest.py`

## Manifest

Pydantic model representing the `manifest.json` file written to storage when a task completes.

| Field | Type | Description |
|---|---|---|
| `task_id` | `str` | UUID of the task that produced the artifacts |
| `agent_id` | `str` | ID of the agent that completed the task |
| `artifacts` | `list[ArtifactEntry]` | All output files |
| `checksums` | `dict[str, str]` | Mapping of artifact name to SHA-256 hex digest |

### Example manifest.json

```json
{
  "task_id": "a1b2c3d4-e5f6-7890-abcd-ef1234567890",
  "agent_id": "data-processor",
  "artifacts": [
    {"name": "output.json", "type": "data", "path": "output/output.json"},
    {"name": "log.txt", "type": "log", "path": "output/log.txt"}
  ],
  "checksums": {
    "output.json": "e3b0c44298fc1c149afbf4c8996fb92427ae41e4649b934ca495991b7852b855"
  }
}
```

**Storage location**: `{STORAGE_ROOT}/{list_id}/{task_id}/manifest.json`

Source: `src/agenttoodoux/manifest.py`

## Settings

Configuration loaded from environment variables with `ATD_` prefix (via pydantic-settings).

| Field | Env Variable | Type | Default | Constraints | Description |
|---|---|---|---|---|---|
| `database_url` | `ATD_DATABASE_URL` | `str` | `sqlite:///atd_dev.db` | - | SQLAlchemy connection string |
| `storage_type` | `ATD_STORAGE_TYPE` | `str` | `local` | - | Storage backend (only `local` implemented) |
| `storage_root` | `ATD_STORAGE_ROOT` | `str` | `./storage/` | - | Root directory for artifact files |
| `heartbeat_ttl_seconds` | `ATD_HEARTBEAT_TTL_SECONDS` | `int` | `300` | `>= 1` | Seconds before a stale heartbeat triggers reaping |

Source: `src/agenttoodoux/config.py`

## Exceptions

All domain exceptions inherit from `TaskServiceError` for unified error handling.

```
TaskServiceError          Base exception for all service operations
  +-- TaskNotFoundError   Task ID does not exist in the database
  +-- InvalidStateError   Operation not valid for the task's current status
  +-- OwnershipError      Agent does not own the task it is trying to modify
```

Additionally, `PathTraversalError(ValueError)` is raised by `LocalStorageProvider` when a relative path resolves outside the storage root.

Source: `src/agenttoodoux/errors.py`, `src/agenttoodoux/storage/local.py`

## Storage Layout

On-disk directory structure under `STORAGE_ROOT`:

```
storage/
  {list_id}/
    {task_id}/
      manifest.json          Written on task completion
      output/                Agent-created subdirectories
        result.json          Artifact files (agent writes these)
        log.txt
    {task_id}/
      ...
  {list_id}/
    ...
```

All paths in the API are relative to `STORAGE_ROOT`. The `StorageProvider` resolves them to absolute paths (local) or URLs (S3, future).

## Task Serialization Format

The system supports two distinct YAML/JSON formats for different use cases.

### Todolist format (planning)

Human-authored format for defining task lists with title-based dependencies.
Loaded via `load_todolist_yaml()` / `load_todolist_file()` from the `loader` module.

```yaml
list_id: "backend-api"
tasks:
  - title: "Design database schema"
    input_data:
      scope: "users, sessions"
  - title: "Implement login"
    dependencies:
      - "Design database schema"
```

**Key characteristics**:
- Dependencies reference other tasks **by title** (not UUID)
- Tasks must be listed in **topological order** (dependencies before dependents)
- Titles must be **unique** within a todolist
- No `task_id`, `rel_path`, `status`, or timestamps -- these are generated on import
- The loader calls `service.create_task()` for each entry, resolving title-based
  dependencies to real UUIDs as it goes

Source: `src/agenttoodoux/loader.py`

### Export format (backup / migration)

Machine-generated format produced by `export_tasks_json()` / `export_tasks_yaml()`.
A faithful dump of the database state using `Task.to_dict()`.

```json
{
  "task_id": "a1b2c3d4-e5f6-7890-abcd-ef1234567890",
  "list_id": "backend-api",
  "parent_id": null,
  "status": "completed",
  "title": "Design database schema",
  "input_data": {"scope": "users, sessions"},
  "rel_path": "backend-api/a1b2c3d4-.../",
  "claimed_by": "db-agent",
  "heartbeat": "2025-01-15T10:05:00+00:00",
  "dependencies": [],
  "failure_reason": null,
  "created_at": "2025-01-15T10:00:00+00:00",
  "updated_at": "2025-01-15T10:05:00+00:00"
}
```

**Type conversions**:
- `status` -> string value (`"pending"`, `"claimed"`, etc.)
- `heartbeat`, `created_at`, `updated_at` -> ISO 8601 strings (or `null`)
- Dependencies reference tasks **by UUID**
- All other fields passed through as-is

`Task.from_dict()` reverses these conversions, parsing ISO 8601 strings back to `datetime` objects and status strings back to `TaskStatus` enums.

### File I/O

`export_tasks_to_file()` / `import_tasks_from_file()` auto-detect the format from the file extension:
- `.json` -> JSON array of task dicts
- `.yaml` / `.yml` -> YAML list of task dicts

Source: `src/agenttoodoux/serialization.py`, `src/agenttoodoux/models.py`
