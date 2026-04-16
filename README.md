# AgentTooDoux

![AgentTooDoux](doc/AgentTooDoux.png)

![CI](https://github.com/tiry/ATooDoux/actions/workflows/ci.yml/badge.svg)
![Coverage](https://raw.githubusercontent.com/tiry/ATooDoux/badges/.github/coverage.svg)

Structured coordination layer for autonomous multi-agent task management. Enables agents to create, claim, and execute tasks across shared lists with artifact tracking and handover support.

## Project Structure

```
toodoux/
├── pyproject.toml                      # Project metadata and dependencies
├── Agent.md                            # Coding agent onboarding guide
├── codingrules/                        # Coding style, test, git, task guidelines
├── specs/
│   ├── 00-specification.md            # System specification
│   └── 01-core-module.md              # Implementation spec for core module
├── doc/
│   ├── AgentTooDoux.png               # Project logo
│   ├── DATA.md                        # Data structures reference
│   └── SAMPLE.md                      # API usage examples
├── src/
│   └── agenttoodoux/
│       ├── __init__.py                # Public API and create_service factory
│       ├── config.py                  # Settings (env vars with ATD_ prefix)
│       ├── metadata.py               # ExecutionMetadata model
│       ├── models.py                 # Task + Gate ORM models, enums
│       ├── errors.py                 # Domain exceptions
│       ├── helpers.py                # Shared validation helpers
│       ├── db.py                     # DBManager (SQLite/PostgreSQL)
│       ├── storage/
│       │   ├── __init__.py           # StorageProvider re-export
│       │   ├── base.py              # StorageProvider ABC
│       │   └── local.py             # Local filesystem provider
│       ├── manifest.py              # Artifact manifest (read/write/checksums)
│       ├── queries.py               # Read-only task queries
│       ├── claiming.py              # Atomic task claiming logic
│       ├── service.py               # TaskService (create/complete/fail/heartbeat)
│       ├── serialization.py         # JSON/YAML task export/import (machine format)
│       ├── loader.py                # YAML todolist loader (human-friendly format)
│       ├── gates.py                 # Gate service (async coordination primitives)
│       ├── tools.py                 # MCP-ready tool definitions + system prompt
│       ├── tool_schemas.py          # Pydantic input schemas for tools
│       └── reaper.py                # Heartbeat reaper for stale tasks
├── tests/
│   ├── conftest.py                  # Shared fixtures
│   ├── data/
│   │   ├── todolist_backend.yaml   # Static test data: backend project
│   │   ├── todolist_frontend.yaml  # Static test data: frontend project
│   │   ├── todolist_nested.yaml    # Static test data: 3-level nesting
│   │   ├── todolist_gated.yaml     # Static test data: gated workflow
│   │   └── todolist_onboarding.yaml # Template: parameterized onboarding
│   ├── test_models.py               # Model and metadata tests
│   ├── test_db.py                   # Database layer tests
│   ├── test_storage.py              # Storage provider + security tests
│   ├── test_manifest.py             # Manifest round-trip tests
│   ├── test_serialization.py        # JSON/YAML serialization tests
│   ├── test_service.py              # TaskService integration tests
│   ├── test_agent_workflow.py       # Full agent delegation + traceability
│   ├── test_templates.py            # Parameterized template tests
│   ├── test_gates.py                # Gate service tests
│   ├── test_tools.py                # Tool definition validation tests
│   ├── test_concurrency.py          # Multi-thread concurrency tests
│   └── test_reaper.py               # Reaper tests
└── storage/                          # Default local storage root
```

## Installation

### As a pip dependency (from GitHub)

```bash
# Latest version
pip install git+https://github.com/tiry/ATooDoux.git

# Specific version tag
pip install git+https://github.com/tiry/ATooDoux.git@v0.1.0

# Specific commit
pip install git+https://github.com/tiry/ATooDoux.git@4c920df
```

In another project's `pyproject.toml`:

```toml
dependencies = [
    "agenttoodoux @ git+https://github.com/tiry/ATooDoux.git",
]
```

Or in `requirements.txt`:

```
agenttoodoux @ git+https://github.com/tiry/ATooDoux.git
```

### Development install (from clone)

```bash
git clone https://github.com/tiry/ATooDoux.git
cd ATooDoux
python3 -m venv venv
source venv/bin/activate
pip install -e ".[dev]"
```

## Usage

```python
from agenttoodoux import create_service, ExecutionMetadata, ArtifactEntry

# Create service (uses env vars or defaults)
service = create_service()

# Agent identity
meta = ExecutionMetadata(agent_id="agent-a", workspace_context="research")

# Create a task
task = service.create_task(meta, list_id="project-1", title="Analyze data")

# Claim a task
claimed = service.claim_task(meta, task_id=task.task_id)

# Send heartbeat while working
service.heartbeat(meta, task.task_id)

# Complete with artifacts
artifacts = [ArtifactEntry(name="result.json", type="data", path="output/result.json")]
service.complete_task(meta, task.task_id, artifacts)

# Retrieve artifact paths
paths = service.get_task_artifacts(task.task_id)
```

## Configuration

Environment variables (prefix `ATD_`):

| Variable | Default | Description |
|---|---|---|
| `ATD_DATABASE_URL` | `sqlite:///atd_dev.db` | Database connection string |
| `ATD_STORAGE_TYPE` | `local` | Storage backend (`local`) |
| `ATD_STORAGE_ROOT` | `./storage/` | Root directory for artifacts |
| `ATD_HEARTBEAT_TTL_SECONDS` | `300` | Heartbeat timeout before reaping (min: 1) |

## Documentation

| Document | Description |
|---|---|
| [Agent.md](Agent.md) | Onboarding guide for AI coding agents working on this codebase |
| [doc/DATA.md](doc/DATA.md) | Data structures reference (Task, enums, manifest, config, exceptions) |
| [doc/SAMPLE.md](doc/SAMPLE.md) | API usage examples with full lifecycle walkthroughs |
| [specs/00-specification.md](specs/00-specification.md) | System specification |
| [specs/01-core-module.md](specs/01-core-module.md) | Implementation spec with post-review fixes |

## Testing

```bash
# Run all tests
pytest tests/ -v

# Run specific test file
pytest tests/test_service.py -v

# Lint
ruff check src/ tests/
```
