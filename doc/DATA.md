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
| `task_type` | `str` (50 chars) | `None` | Yes | Category: `"bug"`, `"feature"`, `"task"`, `"epic"`, `"chore"` (free string) |
| `priority` | `int` | `None` | Yes | 0=critical, 1=high, 2=medium, 3=low, 4=backlog. `None`=unprioritized (sorts last) |
| `labels` | `list[str]` (JSON) | `[]` | Yes | Tags for cross-cutting filtering |
| `input_data` | `dict` (JSON) | `None` | Yes | Parameters for agent execution |
| `rel_path` | `str` (255 chars) | - | No | Relative folder path: `{list_id}/{task_id}/` |
| `claimed_by` | `str` (255 chars) | `None` | Yes | Agent ID that owns this task |
| `heartbeat` | `datetime` (UTC) | `None` | Yes | Last activity timestamp from the owning agent |
| `dependencies` | `list[str]` (JSON) | `[]` | Yes | Task IDs that must complete before this task |
| `discovered_from` | `str` (UUID, 36 chars) | `None` | Yes | Task ID where this work was discovered (provenance) |
| `failure_reason` | `str` (Text) | `None` | Yes | Description of why the task failed |
| `created_at` | `datetime` (UTC) | Now | No | When the task was created |
| `updated_at` | `datetime` (UTC) | Now | No | Last modification time (auto-updated) |

**Indexes**: Primary key on `task_id`, index on `list_id`, composite index on `(list_id, status)`.

Source: `src/agenttoodoux/models.py`

## Subtasking

Tasks support multi-level nesting via `parent_id`. A task with a `parent_id` is a subtask of the referenced parent.

**Semantics**:
- **Validation**: `create_task()` verifies the parent task exists. Raises `TaskNotFoundError` if not.
- **Depth**: No limit -- tasks can be nested arbitrarily deep.
- **Independence**: `parent_id` and `dependencies` are orthogonal.
- **Querying**: `list_subtasks(parent_id)` returns direct children only. Supports optional status filter.
- **No cascade**: Completing or failing a parent does not affect children.
- **Loader support**: The todolist YAML format supports a `parent` key referencing by title.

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
| `gated` | Waiting for gate conditions (human approval, timer, external event) |
| `skipped` | Skipped for external reasons; satisfies dependencies for downstream tasks |

### State Transitions

```
                    +-----------+
                    |  blocked  |
                    +-----+-----+
                          | (all deps resolved)
                          v
  (created) -----> +-----------+      +------------+
                   |  pending  +----->|  claimed   |
                   +-----+-----+      +------+-----+
                     ^   ^                   |
                     |   | (reaper TTL)      +-----> completed
                     |   +-------------------+
                     |                       +-----> failed
                     |
               +-----+-----+
               |   gated    |
               +-----+-----+
                     ^
                     | (add_gate)
                     |  resolves when all gates approved/skipped

  Any non-terminal state ---------> skipped  (via skip_task)
```

- `pending -> claimed`: Via `claim_task()` (atomic SQL update)
- `claimed -> completed`: Via `complete_task()` (validates artifacts, writes manifest)
- `claimed -> failed`: Via `fail_task()` (records reason)
- `claimed -> pending`: Via `HeartbeatReaper` (heartbeat TTL exceeded)
- `blocked -> pending`: Automatic when all dependency tasks are resolved (completed or skipped)
- `* -> gated`: Via `GateService.add_*_gate()` (sets task to GATED)
- `gated -> pending`: Automatic when all gates on the task are approved or skipped
- `pending/blocked/claimed/gated -> skipped`: Via `skip_task()` (satisfies deps, clears ownership)

Source: `src/agenttoodoux/models.py`

## Gate

Async coordination primitive. Stored in the `gates` SQL table.

| Field | Type | Default | Nullable | Description |
|---|---|---|---|---|
| `gate_id` | `str` (UUID, 36 chars) | Auto-generated | No (PK) | Unique gate identifier |
| `task_id` | `str` (UUID, 36 chars) | - | No | Task this gate blocks |
| `gate_type` | `GateType` enum | - | No | `human`, `timer`, or `external` |
| `status` | `GateStatus` enum | `pending` | No | `pending`, `approved`, or `skipped` |
| `approvers` | `list[str]` (JSON) | `None` | Yes | Agent IDs who can approve (human gate) |
| `require_all` | `bool` | `False` | No | Require all approvers (human gate) |
| `approved_by` | `list[str]` (JSON) | `[]` | Yes | Who actually approved (human gate) |
| `expires_at` | `datetime` (UTC) | `None` | Yes | When the timer opens (timer gate) |
| `external_type` | `str` (100 chars) | `None` | Yes | External system type (external gate) |
| `external_ref` | `str` (255 chars) | `None` | Yes | External reference ID (external gate) |
| `external_status` | `str` (50 chars) | `None` | Yes | Expected status to match (external gate) |
| `reason` | `str` (Text) | `None` | Yes | Reason for skip/override |
| `created_at` | `datetime` (UTC) | Now | No | When the gate was created |
| `resolved_at` | `datetime` (UTC) | `None` | Yes | When the gate was resolved |

Source: `src/agenttoodoux/models.py`

## GateType

| Value | Description |
|---|---|
| `human` | Requires approval from named agents |
| `timer` | Expires after a duration |
| `external` | Resolved by external systems (push-based) |

## GateStatus

| Value | Description |
|---|---|
| `pending` | Waiting for condition to be met |
| `approved` | Condition met, task can proceed |
| `skipped` | Emergency override, task can proceed |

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
| `path` | `str` | Relative path within the task directory |

Source: `src/agenttoodoux/manifest.py`

## Manifest

Pydantic model representing the `manifest.json` file written to storage when a task completes.

| Field | Type | Description |
|---|---|---|
| `task_id` | `str` | UUID of the task that produced the artifacts |
| `agent_id` | `str` | ID of the agent that completed the task |
| `artifacts` | `list[ArtifactEntry]` | All output files |
| `checksums` | `dict[str, str]` | Mapping of artifact name to SHA-256 hex digest |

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
  +-- TaskNotFoundError   Task/gate ID does not exist in the database
  +-- InvalidStateError   Operation not valid for the current status
  +-- OwnershipError      Agent does not own the task or is not an authorized approver
```

Additionally, `PathTraversalError(ValueError)` is raised by `LocalStorageProvider` when a relative path resolves outside the storage root.

Source: `src/agenttoodoux/errors.py`, `src/agenttoodoux/storage/local.py`

## Task Serialization Format

The system supports two distinct YAML/JSON formats for different use cases.

### Todolist format (planning)

Human-authored format for defining task lists. Loaded via `load_todolist_yaml()` / `load_todolist_file()`. Supports parameterized templates with `{variable}` placeholders.

#### Static todolist (no variables)

```yaml
list_id: "backend-api"
tasks:
  - title: "Design database schema"
    type: "task"
    priority: 1
    labels: ["backend", "database"]
    input_data: {scope: "users, sessions"}
  - title: "Implement login"
    type: "feature"
    priority: 1
    parent: "Design database schema"
    dependencies:
      - "Design database schema"
    discovered_from: "Design database schema"
  - title: "QA approval"
    gate:
      type: human
      approvers: ["qa-lead"]
```

**Key characteristics**:
- Dependencies, `parent`, and `discovered_from` reference tasks **by title** (not UUID)
- Tasks must be listed in **topological order**
- Supports `type`, `priority`, `labels`, and `gate` definitions
- The loader calls `service.create_task()` for each entry, resolving titles to UUIDs
- Gate definitions require passing a `gate_service` to the loader

#### Parameterized template

Templates declare expected variables and use `{variable}` placeholders in any string value. Pass a `context` dict when loading:

```yaml
variables:
  - user_id
  - user_name

list_id: "onboarding-{user_id}"
tasks:
  - title: "Gather info for {user_name}"
    input_data:
      user_id: "{user_id}"
      user_name: "{user_name}"
  - title: "Compute score for {user_name}"
    dependencies:
      - "Gather info for {user_name}"
```

**Template rules**:
- `variables` key is optional. If present, all listed variables must be in `context`.
- `context` can be passed even without `variables` (no validation, best-effort substitution).
- Substitution is recursive: works in dicts, lists, and nested structures.
- Non-string values (int, bool, None) are preserved as-is.
- The same template can be instantiated multiple times with different `context` values.

Source: `src/agenttoodoux/loader.py`

### Export format (backup / migration)

Machine-generated format produced by `export_tasks_json()` / `export_tasks_yaml()`.

```json
{
  "task_id": "a1b2c3d4-e5f6-7890-abcd-ef1234567890",
  "list_id": "backend-api",
  "parent_id": null,
  "status": "completed",
  "title": "Design database schema",
  "task_type": "task",
  "priority": 1,
  "labels": ["backend", "database"],
  "input_data": {"scope": "users, sessions"},
  "rel_path": "backend-api/a1b2c3d4-.../",
  "claimed_by": "db-agent",
  "heartbeat": "2025-01-15T10:05:00+00:00",
  "dependencies": [],
  "discovered_from": null,
  "failure_reason": null,
  "created_at": "2025-01-15T10:00:00+00:00",
  "updated_at": "2025-01-15T10:05:00+00:00"
}
```

**Type conversions**:
- `status` -> string value (`"pending"`, `"claimed"`, `"gated"`, etc.)
- `heartbeat`, `created_at`, `updated_at` -> ISO 8601 strings (or `null`)
- Dependencies reference tasks **by UUID**

### File I/O

`export_tasks_to_file()` / `import_tasks_from_file()` auto-detect format from extension:
- `.json` -> JSON array of task dicts
- `.yaml` / `.yml` -> YAML list of task dicts

Source: `src/agenttoodoux/serialization.py`, `src/agenttoodoux/models.py`

## MCP Tool Interface

The `tools.py` module provides 12 structured tool definitions for MCP hosts or function-calling frameworks. Each tool has a Pydantic input schema (in `tool_schemas.py`), a rich description, and a mapping to the corresponding service method.

`SYSTEM_PROMPT` provides the planning prompt to inject into an agent's system message.

Tools: `create_task`, `claim_task`, `complete_task`, `fail_task`, `skip_task`, `heartbeat`, `list_tasks`, `list_ready_tasks`, `get_task`, `list_subtasks`, `add_gate`, `approve_gate`, `skip_gate`.

Source: `src/agenttoodoux/tools.py`, `src/agenttoodoux/tool_schemas.py`
