# Specification: AgentTooDoux Task Management Module

## 1. System Overview
**AgentTooDoux** is a structured coordination layer designed for autonomous multi-agent systems. It enables agents to create, claim, and execute tasks across shared lists. The module serves as the source of truth for task state and artifact lineage, facilitating seamless handovers between agents in both local development and distributed production environments.

---

## 2. Core Architecture

### 2.1 Storage Abstraction (`StorageProvider`)
The module utilizes a provider pattern to handle file I/O. Business logic interacts only with relative paths, while the provider resolves them against a `STORAGE_ROOT`.
* **Local (Dev):** Filesystem path under `./storage/`
* **Cloud (Prod):** `s3://bucket-name/prefix/` *(not yet implemented)*

All storage operations include a path traversal guard to ensure resolved paths remain under the configured root.

### 2.2 Database Layer (`DBManager`)
Implemented via SQLAlchemy 2.0 ORM to ensure dialect compatibility:
* **SQLite:** Used for local development (WAL mode enabled for concurrent access).
* **PostgreSQL:** Supported for production (utilizing `JSONB` for task metadata). *(not yet optimized)*

---

## 3. Data Models

### 3.1 Task Schema
| Field | Type | Nullable | Description |
| :--- | :--- | :--- | :--- |
| `task_id` | String (UUID) | No (PK) | Unique identifier, auto-generated. |
| `list_id` | String (UUID) | No | Grouping identifier for task sets. |
| `parent_id` | String (UUID) | Yes | Supports recursive subtasking. |
| `status` | Enum | No | `pending`, `claimed`, `completed`, `failed`, `blocked`. Default: `pending`. |
| `title` | Text | No | Brief description of the work. |
| `input_data` | JSON | Yes | Parameters required for agent execution. |
| `rel_path` | String | No | Relative folder path (e.g., `{list_id}/{task_id}/`). |
| `claimed_by` | String | Yes | Agent ID of the current owner. Set on claim, cleared on reap. |
| `heartbeat` | DateTime (UTC) | Yes | Timestamp of the last agent activity. |
| `dependencies` | JSON (list of strings) | Yes | Task IDs that must be `completed` first. Default: `[]`. |
| `failure_reason` | Text | Yes | Description of why the task failed. Set by `fail_task`. |
| `created_at` | DateTime (UTC) | No | When the task was created. Auto-set. |
| `updated_at` | DateTime (UTC) | No | Last modification time. Auto-updated on every change. |

**Indexes**: Primary key on `task_id`, index on `list_id`, composite index on `(list_id, status)`.

### 3.2 Artifact Manifest (`manifest.json`)
Located at `{rel_path}/manifest.json` (trailing slash stripped to avoid double-slash).
```json
{
  "task_id": "a1b2c3d4-e5f6-7890-abcd-ef1234567890",
  "agent_id": "agent_name",
  "artifacts": [
    {"name": "output.json", "type": "data", "path": "output/output.json"},
    {"name": "log.txt", "type": "log", "path": "output/log.txt"}
  ],
  "checksums": {"output.json": "sha256_hex_digest"}
}
```

---

## 4. Interface Definition

### 4.1 Injected Metadata
The module expects an `ExecutionMetadata` object for every mutating tool call to ensure identity security and context awareness.
```python
class ExecutionMetadata(BaseModel):
    agent_id: str       # min_length=1, required
    workspace_context: str = ""  # optional, defaults to empty string
```

### 4.2 Primary Tool Methods

* **`create_task`**: Initializes a task record and its corresponding directory structure. Tasks with dependencies start in `blocked` status. If `parent_id` is provided, validates the parent task exists.
* **`claim_task`**: Atomically finds and locks an actionable task (dependencies met) for the requesting agent. Supports claim by specific ID or next-in-list.
* **`heartbeat`**: Updates the heartbeat timestamp for a claimed task. Validates agent ownership.
* **`complete_task`**: Validates output existence, computes checksums, writes the manifest, updates status to `completed`, and unblocks dependent tasks.
* **`fail_task`**: Marks a claimed task as `failed` with a recorded reason.
* **`get_task`**: Retrieves a single task by ID.
* **`get_task_artifacts`**: Returns resolved paths for a completed task's output files.
* **`list_tasks`**: Lists tasks in a given list, optionally filtered by status.
* **`list_subtasks`**: Lists direct children of a parent task, optionally filtered by status.

### 4.3 Serialization

Two formats are supported for different use cases:

**Todolist format** (human-friendly, for planning) -- via the `loader` module:
* **`load_todolist_yaml`** / **`load_todolist_file`**: Load YAML files where dependencies reference tasks by title. Tasks must be listed in topological order. The loader creates tasks via `TaskService`, resolving title-based dependencies to real UUIDs.

**Export format** (machine, for backup/migration) -- via the `serialization` module:
* **`Task.to_dict()`** / **`Task.from_dict()`**: Convert individual tasks to/from plain dictionaries with ISO 8601 datetime strings and string enum values.
* **`export_tasks_json`** / **`import_tasks_json`**: Serialize/deserialize task lists as JSON strings.
* **`export_tasks_yaml`** / **`import_tasks_yaml`**: Serialize/deserialize task lists as YAML strings.
* **`export_tasks_to_file`** / **`import_tasks_from_file`**: File-based import/export with auto-format detection from `.json`/`.yaml`/`.yml` extensions.

---

## 5. Handover Logic
**AgentTooDoux** manages handovers through **Path Resolution**:
1.  **Dependency Check**: When Agent B claims a task, the module identifies all upstream dependencies.
2.  **Context Injection**: The module provides Agent B with the `rel_path` of Agent A's output folder.
3.  **Access**: On local storage, the path resolves to an absolute filesystem path. *(On S3, the module would generate temporary credentials or presigned URLs -- not yet implemented.)*

---

## 6. Concurrency & Safety
* **Atomic Locking**: Status transitions to `claimed` use atomic SQL `UPDATE ... WHERE status='pending'` to prevent double-claiming, even under concurrent access from multiple threads.
* **Deadlock Recovery**: The `HeartbeatReaper` class monitors `heartbeat` timestamps. Tasks that exceed a configurable TTL are atomically returned to `pending` via a single `UPDATE` statement.
* **State Immutability**: `completed` tasks are locked. Any modification requires the creation of a new task version or a correction subtask.

---

## 7. Configuration Defaults

All settings are loaded from environment variables with the `ATD_` prefix (via pydantic-settings).

| Variable | Dev Value | Prod Value |
| :--- | :--- | :--- |
| `ATD_DATABASE_URL` | `sqlite:///atd_dev.db` | `postgresql://user:pw@host:5432/db` |
| `ATD_STORAGE_TYPE` | `local` | `s3` |
| `ATD_STORAGE_ROOT` | `./storage/` | `s3://agenttoodoux-artifacts/` |
| `ATD_HEARTBEAT_TTL_SECONDS` | `300` | `300` (configurable, minimum 1) |

---

## Note on Project Rebranding
The technical specification reflects the project name **AgentTooDoux**. All architectural constraints -- specifically the decoupling of metadata from physical storage and the injection of agent identity -- remain central to the design.
