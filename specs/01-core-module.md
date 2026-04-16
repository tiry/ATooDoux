# 01 - Core Module Implementation

## Scope
Initial implementation of the AgentTooDoux task management module, covering:
- Configuration via environment variables
- SQLAlchemy data models (Task, TaskStatus)
- Database layer with SQLite support (WAL mode)
- Local filesystem storage provider
- Artifact manifest (write/read with SHA-256 checksums)
- Core TaskService with full lifecycle: create, claim, heartbeat, complete, fail
- Dependency resolution and automatic unblocking of blocked tasks
- Heartbeat reaper for stale task recovery
- Factory function for quick setup

## Architecture Decisions
- **ORM**: SQLAlchemy 2.0 with mapped_column declarative style
- **Validation**: Pydantic v2 for metadata, config, and manifest models
- **Storage**: Abstract provider pattern; only Local implemented (S3 deferred)
- **Concurrency**: Atomic SQL UPDATE for claim operations to prevent double-claiming
- **Reaper**: Synchronous loop with configurable TTL and interval

## Files

### Source (`src/agenttoodoux/`)
- `config.py` - Settings from env vars (pydantic-settings, `ATD_` prefix)
- `metadata.py` - ExecutionMetadata model
- `models.py` - Task + Gate ORM models, TaskStatus/GateType/GateStatus enums, to_dict/from_dict
- `db.py` - DBManager (engine, sessions, table management)
- `storage/base.py` - StorageProvider ABC
- `storage/__init__.py` - StorageProvider re-export
- `storage/local.py` - LocalStorageProvider (with path traversal guard)
- `manifest.py` - Manifest models, read/write, checksums
- `errors.py` - Domain exceptions (TaskServiceError, OwnershipError, etc.)
- `helpers.py` - Shared validation (validate_ownership, unblock_dependents)
- `queries.py` - Read-only queries (get_task, list_tasks, list_ready_tasks, list_subtasks)
- `claiming.py` - Priority-aware atomic task claiming (by ID, next in list)
- `service.py` - TaskService (create with priority/type/labels/discovered_from, heartbeat, complete, fail)
- `gates.py` - GateService (human/timer/external gates, approval, skip, polling)
- `serialization.py` - JSON/YAML task export/import (machine format)
- `loader.py` - YAML todolist loader (deps, parent, discovered_from, gates, all fields)
- `tool_schemas.py` - Pydantic input schemas for 12 MCP tool definitions
- `tools.py` - TOOL_DEFINITIONS registry + SYSTEM_PROMPT for agent integration
- `reaper.py` - HeartbeatReaper
- `__init__.py` - Public API, create_service factory

### Tests (`tests/`)
- `conftest.py` - Shared fixtures (in-memory DB, temp storage, service)
- `data/todolist_backend.yaml` - Static test data: backend API project (5 tasks)
- `data/todolist_frontend.yaml` - Static test data: frontend UI project (5 tasks)
- `data/todolist_nested.yaml` - Static test data: 3-level nested hierarchy (8 tasks)
- `data/todolist_gated.yaml` - Static test data: gated deploy pipeline (6 tasks)
- `data/todolist_onboarding.yaml` - Template: parameterized onboarding workflow (4 tasks)
- `test_models.py` - Model defaults, enums, JSON serialization, to_dict/from_dict
- `test_db.py` - Engine creation, sessions, WAL mode
- `test_storage.py` - Local storage CRUD + path traversal security
- `test_manifest.py` - Manifest round-trip + checksums
- `test_service.py` - Full lifecycle integration tests
- `test_concurrency.py` - Multi-thread concurrency tests (file-based SQLite + ThreadPoolExecutor)
- `test_serialization.py` - JSON/YAML round-trip serialization tests
- `test_agent_workflow.py` - Full agent delegation + traceability integration test
- `test_templates.py` - Parameterized template variable substitution and validation
- `test_gates.py` - Gate service tests (human/timer/external, multi-gate, skip)
- `test_tools.py` - MCP tool definition validation tests
- `test_reaper.py` - Stale task reaping + edge cases

## Post-Implementation Review Fixes

The following issues were identified during code review and addressed:

### Critical
1. **`PermissionError` shadowed Python built-in** - Renamed to `OwnershipError`
   and moved all domain exceptions into dedicated `errors.py` module.
2. **Path traversal vulnerability in `LocalStorageProvider`** - Added
   `_validate_path()` guard ensuring resolved paths stay under storage root.
3. **`service.py` exceeded 200-line limit (451 lines)** - Split into three files:
   `errors.py` (exceptions), `queries.py` (read-only methods), `service.py`
   (write operations).

### Medium
4. **Double-slash in manifest paths** - `rel_path` ending with `/` caused
   `list-1/task-1//manifest.json`. Fixed by stripping trailing slashes.
5. **No index on `status` column** - Added composite index `(list_id, status)`
   on the Task model for query performance.
6. **Reaper `reaped_ids` inaccuracy** - Changed to single-statement UPDATE
   with RETURNING emulation, using `rowcount` for accurate reporting.
7. **`workspace_context` required but unused** - Made optional with default
   empty string. Added `min_length=1` validation on `agent_id`.
8. **Config validation** - Added `ge=1` constraint on `heartbeat_ttl_seconds`,
   switched to `SettingsConfigDict`.

### Low
9. **`__init__.py` unused imports** - Cleaned up `__all__` to match actual
   imports. Removed `DBManager` and `LocalStorageProvider` from top-level
   (available via submodule import).
10. **Inline imports** - Moved `uuid` and `create_engine` to module level.
11. **Missing test edge cases** - Added tests for: `fail_task` wrong agent /
    nonexistent / unclaimed, `heartbeat` nonexistent, `get_task` nonexistent,
    path traversal, file overwrite, module-level pytest imports in tests.

## Not in Scope (future tasks)
- S3 storage provider
- PostgreSQL-specific optimizations (JSONB, `SELECT FOR UPDATE SKIP LOCKED`)
- CLI or REST API interface
- Async support
- Graceful reaper shutdown (threading.Event)
- `_snapshot_task` replacement with Pydantic DTO
