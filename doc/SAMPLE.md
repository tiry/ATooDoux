# API Usage Samples

Working examples showing the full AgentTooDoux API lifecycle. All examples use in-memory SQLite and temporary storage so they can be run directly.

## Setup

```python
from agenttoodoux import (
    create_service, ExecutionMetadata, ArtifactEntry,
    Settings, TaskStatus, HeartbeatReaper,
)

# Default settings (SQLite file + local storage)
service = create_service()

# Custom settings (in-memory DB for experiments)
settings = Settings(
    database_url="sqlite:///:memory:",
    storage_root="/tmp/atd_demo/",
)
service = create_service(settings)
```

## Create a Todo List with Tasks

Tasks are grouped by `list_id`. Any string works as a list identifier.

```python
meta = ExecutionMetadata(agent_id="planner-agent")

# Create a project list with several tasks
t1 = service.create_task(meta, list_id="sprint-42", title="Gather requirements")
t2 = service.create_task(meta, list_id="sprint-42", title="Design API schema")
t3 = service.create_task(meta, list_id="sprint-42", title="Write unit tests")
t4 = service.create_task(
    meta, list_id="sprint-42", title="Implement endpoint",
    input_data={"endpoint": "/api/users", "method": "POST"},
)

print(f"Created {t1.task_id}: {t1.title} [{t1.status.value}]")
# Created a1b2c3d4-...: Gather requirements [pending]
```

## List and Filter Tasks

```python
# All tasks in a list
all_tasks = service.list_tasks("sprint-42")
print(f"Total tasks: {len(all_tasks)}")

# Filter by status
pending = service.list_tasks("sprint-42", status=TaskStatus.PENDING)
print(f"Pending: {len(pending)}")

# Get a single task by ID
task = service.get_task(t1.task_id)
print(f"{task.title} - status: {task.status.value}")
```

## Claim and Work on a Task

```python
worker = ExecutionMetadata(agent_id="worker-agent")

# Claim a specific task by ID
claimed = service.claim_task(worker, task_id=t1.task_id)
print(f"Claimed: {claimed.title} by {claimed.claimed_by}")
# Claimed: Gather requirements by worker-agent

# Or claim the next available task in a list
next_task = service.claim_task(worker, list_id="sprint-42")
print(f"Auto-claimed: {next_task.title}")

# Send heartbeats while doing long-running work
import time
for step in range(3):
    service.heartbeat(worker, claimed.task_id)
    time.sleep(0.1)  # simulate work
```

## Complete a Task with Artifacts

```python
worker = ExecutionMetadata(agent_id="worker-agent")

# Create and claim a task
task = service.create_task(worker, list_id="demo", title="Generate report")
service.claim_task(worker, task_id=task.task_id)

# Write output files to the task's storage directory
service.storage.write_file(
    f"{task.rel_path}output/report.json",
    b'{"summary": "All systems operational", "score": 98}',
)
service.storage.write_file(
    f"{task.rel_path}output/log.txt",
    b"2025-01-15 10:00:00 - Report generation started\n"
    b"2025-01-15 10:00:05 - Report generation complete\n",
)

# Declare artifacts and complete
artifacts = [
    ArtifactEntry(name="report.json", type="data", path="output/report.json"),
    ArtifactEntry(name="log.txt", type="log", path="output/log.txt"),
]
completed = service.complete_task(worker, task.task_id, artifacts)
print(f"Status: {completed.status.value}")  # completed

# Retrieve resolved artifact paths
paths = service.get_task_artifacts(task.task_id)
for name, path in paths.items():
    print(f"  {name}: {path}")
# report.json: /tmp/atd_demo/demo/{task_id}/output/report.json
# log.txt: /tmp/atd_demo/demo/{task_id}/output/log.txt
```

## Fail a Task

```python
worker = ExecutionMetadata(agent_id="worker-agent")

task = service.create_task(worker, list_id="demo", title="Risky operation")
service.claim_task(worker, task_id=task.task_id)

# Something went wrong
failed = service.fail_task(worker, task.task_id, "Connection timeout after 30s")
print(f"Status: {failed.status.value}")           # failed
print(f"Reason: {failed.failure_reason}")          # Connection timeout after 30s
```

## Task Dependencies

Tasks can declare dependencies on other tasks. A task with unmet dependencies starts in `blocked` status and automatically moves to `pending` when all dependencies complete.

```python
meta = ExecutionMetadata(agent_id="orchestrator")

# Create a pipeline: fetch -> process -> publish
fetch = service.create_task(meta, list_id="pipeline", title="Fetch raw data")
process = service.create_task(
    meta, list_id="pipeline", title="Process data",
    dependencies=[fetch.task_id],
)
publish = service.create_task(
    meta, list_id="pipeline", title="Publish results",
    dependencies=[process.task_id],
)

print(f"fetch:   {fetch.status.value}")    # pending
print(f"process: {process.status.value}")  # blocked
print(f"publish: {publish.status.value}")  # blocked

# Complete the fetch task
service.claim_task(meta, task_id=fetch.task_id)
service.complete_task(meta, fetch.task_id, [])

# process is now unblocked
process_refreshed = service.get_task(process.task_id)
print(f"process: {process_refreshed.status.value}")  # pending

# publish remains blocked (still waiting on process)
publish_refreshed = service.get_task(publish.task_id)
print(f"publish: {publish_refreshed.status.value}")  # blocked
```

## Subtasks

Tasks support multi-level nesting via `parent_id`. The parent must exist before creating a child.

```python
meta = ExecutionMetadata(agent_id="planner")

# Level 0: Epic
epic = service.create_task(meta, list_id="project", title="Build authentication")

# Level 1: Features (children of epic)
feature_a = service.create_task(
    meta, list_id="project", title="User registration",
    parent_id=epic.task_id,
)
feature_b = service.create_task(
    meta, list_id="project", title="Login flow",
    parent_id=epic.task_id,
)

# Level 2: Tasks (grandchildren of epic)
task_a1 = service.create_task(
    meta, list_id="project", title="Build signup form",
    parent_id=feature_a.task_id,
)
task_a2 = service.create_task(
    meta, list_id="project", title="Email verification API",
    parent_id=feature_a.task_id,
    dependencies=[task_a1.task_id],  # parent + dependency combined
)

# Query direct children
children = service.list_subtasks(epic.task_id)
print([t.title for t in children])
# ["User registration", "Login flow"]

# Grandchildren are NOT included -- only direct children
grandchildren = service.list_subtasks(feature_a.task_id)
print([t.title for t in grandchildren])
# ["Build signup form", "Email verification API"]

# Filter subtasks by status
pending = service.list_subtasks(epic.task_id, status=TaskStatus.PENDING)
```

## Heartbeat Reaper

The reaper recovers tasks from agents that stopped responding. If a claimed task's heartbeat exceeds the TTL, it is returned to `pending` so another agent can pick it up.

```python
from datetime import datetime, timedelta, UTC
from agenttoodoux.db import DBManager
from agenttoodoux.models import Task, TaskStatus
from agenttoodoux.reaper import HeartbeatReaper

# Setup with a short TTL for demonstration
settings = Settings(
    database_url="sqlite:///:memory:",
    storage_root="/tmp/atd_reaper_demo/",
    heartbeat_ttl_seconds=60,
)
service = create_service(settings)

meta = ExecutionMetadata(agent_id="flaky-agent")
task = service.create_task(meta, list_id="work", title="Long running job")
service.claim_task(meta, task_id=task.task_id)

# Simulate a stale heartbeat by directly updating the DB
# (In production, the agent simply stops calling heartbeat())
with service.db.get_session() as session:
    t = session.get(Task, task.task_id)
    t.heartbeat = datetime.now(UTC) - timedelta(seconds=120)

# Run the reaper
reaper = HeartbeatReaper(service.db, ttl_seconds=60)
reaped = reaper.reap()
print(f"Reaped tasks: {reaped}")  # [task.task_id]

# Task is now available for another agent
recovered = service.get_task(task.task_id)
print(f"Status: {recovered.status.value}")      # pending
print(f"Claimed by: {recovered.claimed_by}")     # None
```

## Error Handling

```python
from agenttoodoux import (
    TaskNotFoundError, InvalidStateError,
    OwnershipError, TaskServiceError,
)

meta = ExecutionMetadata(agent_id="agent-a")
meta_b = ExecutionMetadata(agent_id="agent-b")

task = service.create_task(meta, list_id="errors", title="Error demo")
service.claim_task(meta, task_id=task.task_id)

# Another agent cannot complete a task it doesn't own
try:
    service.complete_task(meta_b, task.task_id, [])
except OwnershipError as e:
    print(f"Ownership error: {e}")

# Cannot claim an already-claimed task
try:
    service.claim_task(meta_b, task_id=task.task_id)
except InvalidStateError as e:
    print(f"State error: {e}")

# Catch all service errors with the base class
try:
    service.get_task("nonexistent-id")
except TaskServiceError as e:
    print(f"Service error: {e}")
```

## Load a Todolist from YAML

The loader module supports a human-friendly YAML format where dependencies
reference other tasks by title rather than UUID.

```python
from agenttoodoux import create_service, ExecutionMetadata, Settings
from agenttoodoux import load_todolist_yaml, load_todolist_file

settings = Settings(database_url="sqlite:///:memory:", storage_root="/tmp/atd_load/")
service = create_service(settings)
meta = ExecutionMetadata(agent_id="planner")

# Load from a YAML string (supports parent and dependencies by title)
yaml_content = """
list_id: "my-project"
tasks:
  - title: "Research"
    input_data: {topic: "concurrency"}
  - title: "Implement"
    parent: "Research"
    dependencies:
      - "Research"
  - title: "Test"
    parent: "Implement"
    dependencies:
      - "Implement"
"""
title_to_id = load_todolist_yaml(service, meta, yaml_content)
print(title_to_id)
# {"Research": "a1b2...", "Implement": "c3d4...", "Test": "e5f6..."}

# Or load directly from a file
title_to_id = load_todolist_file(service, meta, "path/to/todolist.yaml")

# Tasks are now created with real UUIDs and proper dependency chains
tasks = service.list_tasks("my-project")
for t in tasks:
    print(f"{t.title} [{t.status.value}] deps={t.dependencies}")
```

## Import and Export Tasks (Machine Format)

Tasks can be exported to JSON or YAML for backup, migration, or inter-system exchange.
This format includes all fields with real UUIDs -- different from the human-friendly
todolist format above.

```python
from agenttoodoux import (
    create_service, ExecutionMetadata,
    export_tasks_json, import_tasks_json,
    export_tasks_yaml, import_tasks_yaml,
    export_tasks_to_file, import_tasks_from_file,
)

settings = Settings(database_url="sqlite:///:memory:", storage_root="/tmp/atd_io/")
service = create_service(settings)
meta = ExecutionMetadata(agent_id="setup")

# Create some tasks
service.create_task(meta, list_id="export-demo", title="Task A")
service.create_task(meta, list_id="export-demo", title="Task B")

# Export to JSON string
tasks = service.list_tasks("export-demo")
json_str = export_tasks_json(tasks)
print(json_str)

# Export to YAML string
yaml_str = export_tasks_yaml(tasks)
print(yaml_str)

# Export to file (format auto-detected from extension)
export_tasks_to_file(tasks, "/tmp/tasks_backup.json")
export_tasks_to_file(tasks, "/tmp/tasks_backup.yaml")

# Import from file
restored = import_tasks_from_file("/tmp/tasks_backup.yaml")
for t in restored:
    print(f"{t.task_id}: {t.title} [{t.status.value}]")

# Import from JSON string
reimported = import_tasks_json(json_str)
assert len(reimported) == 2
```

### Single task serialization

```python
# Use to_dict()/from_dict() directly on individual tasks
task = service.create_task(meta, list_id="ser", title="Serialize me")
d = task.to_dict()
print(d)  # plain dict with ISO 8601 dates, string status

# Reconstruct from dict
from agenttoodoux import Task
restored_task = Task.from_dict(d)
assert restored_task.title == "Serialize me"
```
