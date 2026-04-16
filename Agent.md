# Agent.md - Coding Agent Onboarding

This document helps AI coding agents understand the AgentTooDoux codebase so they can perform bug fixes, maintenance, or feature work efficiently.

## What is AgentTooDoux?

A Python library that provides structured task management for autonomous multi-agent systems. Agents create, claim, and complete tasks across shared lists, with artifact tracking, dependency-based handovers, priority ordering, gates for async coordination, and MCP-ready tool definitions.

## Key Documentation

| Document | Purpose |
|---|---|
| `specs/00-specification.md` | System specification (architecture, data models, interfaces) |
| `specs/01-core-module.md` | Implementation spec with post-review fixes |
| `codingrules/` | Coding style, test policy, git, task flow, README guidelines |
| `doc/DATA.md` | Data structures reference (Task, Gate, enums, manifest, config) |
| `doc/SAMPLE.md` | API usage examples (full lifecycle walkthroughs) |
| `README.md` | Installation, configuration, test commands |

## Architecture

The codebase follows a layered design where each module has a single responsibility:

```
config.py          Settings from environment variables
    |
metadata.py        ExecutionMetadata (agent identity)
    |
models.py          Task + Gate ORM models, TaskStatus, GateType, GateStatus enums
    |
errors.py          Domain exceptions (never shadow built-ins)
helpers.py         Shared validation (validate_ownership, unblock_dependents)
    |
db.py              DBManager (engine, sessions, WAL mode)
    |
storage/base.py    StorageProvider ABC
storage/local.py   LocalStorageProvider (with path traversal guard)
    |
manifest.py        Artifact manifest read/write + SHA-256 checksums
    |
queries.py         TaskQueries - read-only (get_task, list_tasks, list_ready_tasks, list_subtasks)
claiming.py        Atomic claim logic (priority-aware, claim by ID or next in list)
    |
service.py         TaskService (extends TaskQueries) - create, claim, heartbeat, complete, fail
gates.py           GateService - human/timer/external async coordination gates
    |
serialization.py   JSON/YAML export/import for task lists (machine format)
loader.py          YAML todolist loader (human-friendly, title-based deps + gates)
    |
tool_schemas.py    Pydantic input schemas for MCP tool definitions
tools.py           TOOL_DEFINITIONS registry + SYSTEM_PROMPT for agent integration
    |
reaper.py          HeartbeatReaper - recovers stale claimed tasks
    |
__init__.py        Public API re-exports + create_service() factory
```

## Module Map

| File | Lines | Responsibility | Key Dependencies |
|---|---|---|---|
| `config.py` | 19 | Env-based settings (`ATD_` prefix) | pydantic-settings |
| `metadata.py` | 19 | `ExecutionMetadata` model | pydantic |
| `models.py` | 155 | `Task` + `Gate` ORM, `TaskStatus`, `GateType`, `GateStatus` enums, `to_dict`/`from_dict` | sqlalchemy |
| `errors.py` | 21 | Exception hierarchy | - |
| `helpers.py` | 95 | `validate_ownership`, `unblock_dependents`, `snapshot_gate` | models, errors |
| `db.py` | 80 | `DBManager` (engine, sessions) | sqlalchemy, models |
| `storage/base.py` | 79 | `StorageProvider` ABC | abc |
| `storage/__init__.py` | 8 | `StorageProvider` re-export | storage/base |
| `storage/local.py` | 88 | Local filesystem provider | storage/base |
| `manifest.py` | 106 | `Manifest`, `ArtifactEntry`, checksums | pydantic, storage |
| `queries.py` | 148 | Read-only queries + `list_ready_tasks` + filters | db, models, manifest |
| `claiming.py` | 111 | Priority-aware atomic claim operations | models, queries, errors |
| `service.py` | 177 | `TaskService` (full lifecycle incl. skip) | queries, claiming, helpers, manifest |
| `gates.py` | 190 | `GateService` (human/timer/external gates) | db, models, errors |
| `serialization.py` | 110 | JSON/YAML task export/import (machine format) | models, pyyaml |
| `loader.py` | 191 | YAML todolist loader + template engine (variable substitution) | service, gates, pyyaml |
| `tool_schemas.py` | 109 | Pydantic input schemas for all tools | pydantic |
| `tools.py` | 174 | `TOOL_DEFINITIONS` registry + `SYSTEM_PROMPT` | tool_schemas |
| `reaper.py` | 106 | `HeartbeatReaper` | db, models |
| `__init__.py` | 84 | Public API + `create_service()` | all modules |

## Key Conventions

- **200-line limit**: All source files must stay at or under 200 lines. Split if needed.
- **ExecutionMetadata required**: Every mutating method takes `meta` as first arg for agent identity.
- **Snapshot pattern**: `_snapshot_task()` in `queries.py` detaches ORM objects from sessions.
- **Exception names**: Never shadow Python built-ins. Use `OwnershipError`, not `PermissionError`.
- **Storage paths**: Task directories use the pattern `{list_id}/{task_id}/` with trailing slash.
- **Path safety**: `LocalStorageProvider` validates all paths stay under the storage root.
- **Manifest paths**: Use `_manifest_path()` in `manifest.py` to avoid double slashes.
- **Priority ordering**: Lower numbers = higher priority (0=critical, 4=backlog). `None` sorts last.
- **No hardcoded values**: Constants go in `config.py` or are externalized.

## Test Infrastructure

Tests live in `tests/` and use `pytest`. Key patterns:

- **In-memory SQLite**: Most tests use `sqlite:///:memory:` for fast, isolated DB access.
- **File-based SQLite**: Concurrency tests use file-based DBs for real multi-thread testing.
- **`tmp_path` fixture**: Used for temporary storage directories (pytest built-in).
- **`conftest.py`**: Provides a shared `db` fixture for model tests.
- **Static test data**: `tests/data/` contains YAML todolists (backend, frontend, nested, gated).
- **Test data over mocks**: Tests use real data files and actual DB/storage rather than mocks.

Run tests:
```bash
source venv/bin/activate
pytest tests/ -v          # full suite
pytest tests/test_X.py -v # specific module
ruff check src/ tests/    # lint
```

## Common Maintenance Tasks

### Adding a new service method

1. Add the method to `service.py` (if it mutates state) or `queries.py` (if read-only).
2. If `service.py` approaches 200 lines, extract helpers into a new module (like `helpers.py`).
3. Add tests in `test_service.py` covering happy path, error cases, and edge cases.
4. Export from `__init__.py` if it introduces new public types.
5. Add a tool definition in `tools.py` and input schema in `tool_schemas.py`.

### Adding a new storage provider

1. Create `storage/s3.py` implementing the `StorageProvider` ABC from `storage/base.py`.
2. Add tests in `tests/test_storage_s3.py`.
3. Update `create_service()` in `__init__.py` to handle the new `storage_type` value.

### Modifying the Task schema

1. Add or change columns in `models.py` (keep under 200 lines).
2. Update `to_dict()` and `from_dict()` in `models.py` to include the new field.
3. Update `_snapshot_task()` in `queries.py` to include the new field.
4. Update `create_task()` in `service.py` if the field should be settable at creation.
5. Update `tool_schemas.py` (`CreateTaskInput`) if exposed via tools.
6. Update `doc/DATA.md` with the new field.
7. Add tests in `test_models.py` for the new field.
8. Note: no migration framework yet -- schema changes require `drop_tables()` + `create_tables()` in dev.

### Adding a new exception

1. Add it to `errors.py`, inheriting from `TaskServiceError`.
2. Export from `__init__.py` and add to `__all__`.
3. Never shadow Python built-in exception names.
