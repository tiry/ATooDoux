# API Usage Samples

Working examples showing the full AgentTooDoux API lifecycle. All examples use in-memory SQLite and temporary storage so they can be run directly.

## Setup

```python
from agenttoodoux import (
    create_service, ExecutionMetadata, ArtifactEntry,
    Settings, TaskStatus, HeartbeatReaper, GateService,
)

# Default settings (SQLite file + local storage)
service = create_service()

# Custom settings (in-memory DB for experiments)
settings = Settings(
    database_url="sqlite:///:memory:",
    storage_root="/tmp/atd_demo/",
)
service = create_service(settings)

# Gate service (shares the same DB)
gate_service = GateService(db=service.db)
```

## Create a Todo List with Tasks

Tasks are grouped by `list_id`. Any string works as a list identifier. Tasks support priority, type, and labels for categorization.

```python
meta = ExecutionMetadata(agent_id="planner-agent")

# Create tasks with priority, type, and labels
t1 = service.create_task(
    meta, list_id="sprint-42", title="Gather requirements",
    task_type="task", priority=1, labels=["planning"],
)
t2 = service.create_task(
    meta, list_id="sprint-42", title="Fix auth bug",
    task_type="bug", priority=0, labels=["security", "urgent"],
)
t3 = service.create_task(
    meta, list_id="sprint-42", title="Design API schema",
    task_type="feature", priority=2,
)

print(f"Created {t1.task_id}: {t1.title} [P{t1.priority}]")
```

## List and Filter Tasks

```python
# All tasks in a list (ordered by priority, then created_at)
all_tasks = service.list_tasks("sprint-42")

# Filter by status
pending = service.list_tasks("sprint-42", status=TaskStatus.PENDING)

# Filter by task type
bugs = service.list_tasks("sprint-42", task_type="bug")

# Filter by label
security = service.list_tasks("sprint-42", label="security")

# Get a single task by ID
task = service.get_task(t1.task_id)
```

## Ready Tasks

List tasks that are immediately claimable (pending + all dependencies met), ordered by priority.

```python
ready = service.list_ready_tasks("sprint-42")
for t in ready:
    print(f"P{t.priority}: {t.title} [{t.task_type}]")

# Output (sorted by priority):
# P0: Fix auth bug [bug]
# P1: Gather requirements [task]
# P2: Design API schema [feature]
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

## Skip a Task

Skip tasks that cannot be completed for external reasons. Skipping satisfies dependencies -- downstream tasks unblock as if the skipped task was completed. Can be called from any non-terminal state (pending, blocked, claimed, gated).

```python
meta = ExecutionMetadata(agent_id="orchestrator")

# Create a pipeline
dep = service.create_task(meta, list_id="pipeline", title="Vendor API call")
next_step = service.create_task(
    meta, list_id="pipeline", title="Process results",
    dependencies=[dep.task_id],
)
print(f"next_step: {next_step.status.value}")  # blocked

# Vendor API is down -- skip the dependency
skipped = service.skip_task(meta, dep.task_id, "Vendor API discontinued")
print(f"Status: {skipped.status.value}")       # skipped
print(f"Reason: {skipped.failure_reason}")     # Vendor API discontinued

# Downstream task is now unblocked
refreshed = service.get_task(next_step.task_id)
print(f"next_step: {refreshed.status.value}")  # pending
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

## Discovered From (Provenance)

Track where new work was discovered during task execution.

```python
meta = ExecutionMetadata(agent_id="agent-a")

feature = service.create_task(meta, list_id="proj", title="Implement auth")
service.claim_task(meta, task_id=feature.task_id)

# While working on auth, we discover a security bug
bug = service.create_task(
    meta, list_id="proj", title="Fix XSS in login form",
    task_type="bug", priority=0, labels=["security"],
    discovered_from=feature.task_id,
)
print(f"Bug {bug.task_id} discovered from {bug.discovered_from}")
```

## Gates (Async Coordination)

Gates block tasks until external conditions are met: human approval, timer expiry, or external events.

```python
from agenttoodoux import GateService

gate_service = GateService(db=service.db)
meta = ExecutionMetadata(agent_id="orchestrator")

# Create a task and add a human approval gate
task = service.create_task(meta, list_id="deploy", title="Deploy to prod")
gate = gate_service.add_human_gate(
    task.task_id, approvers=["qa-lead", "tech-lead"], require_all=False,
)
print(f"Task status: {service.get_task(task.task_id).status.value}")  # gated

# QA lead approves (any one approver suffices since require_all=False)
approved = gate_service.approve_gate("qa-lead", gate.gate_id)
print(f"Gate: {approved.status.value}")  # approved
print(f"Task: {service.get_task(task.task_id).status.value}")  # pending

# Timer gate: add a cooldown period
cooldown_task = service.create_task(meta, list_id="deploy", title="Cooldown")
gate_service.add_timer_gate(cooldown_task.task_id, duration_seconds=7200)  # 2h

# External gate: wait for CI to pass
ci_task = service.create_task(meta, list_id="deploy", title="Wait for CI")
ci_gate = gate_service.add_external_gate(
    ci_task.task_id,
    external_type="github_ci", external_ref="run/123",
    expected_status="success",
)

# External system pushes result
gate_service.resolve_external_gate(ci_gate.gate_id, "success")

# Emergency skip
gate_service.skip_gate(gate.gate_id, "Emergency hotfix deploy")

# Poll timer gates (run periodically or in a loop)
unblocked = gate_service.check_gates()
print(f"Unblocked tasks: {unblocked}")
```

## MCP Tool Definitions

AgentTooDoux provides structured tool definitions for MCP hosts or function-calling frameworks.

```python
from agenttoodoux import TOOL_DEFINITIONS, SYSTEM_PROMPT, ToolDef

# TOOL_DEFINITIONS is a list of 12 ToolDef objects
for tool in TOOL_DEFINITIONS:
    print(f"{tool.name}: {tool.description[:60]}...")
    print(f"  Service: {tool.service}.{tool.method}")
    print(f"  Schema: {tool.input_schema.__name__}")

# SYSTEM_PROMPT is the planning prompt for agent system messages
print(SYSTEM_PROMPT)

# Example: an MCP host wrapping tool definitions
for tool_def in TOOL_DEFINITIONS:
    # Register with your MCP framework:
    # mcp.register_tool(
    #     name=tool_def.name,
    #     description=tool_def.description,
    #     input_schema=tool_def.input_schema.model_json_schema(),
    # )
    pass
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

# Load from a YAML string (supports all fields + gates)
yaml_content = """
list_id: "my-project"
tasks:
  - title: "Research"
    type: "task"
    priority: 1
    labels: ["planning"]
    input_data: {topic: "concurrency"}
  - title: "Implement"
    type: "feature"
    priority: 2
    parent: "Research"
    dependencies:
      - "Research"
  - title: "QA Approval"
    type: "task"
    priority: 1
    dependencies:
      - "Implement"
    gate:
      type: human
      approvers: ["qa-lead"]
"""
# Pass gate_service to create gates from YAML
title_to_id = load_todolist_yaml(service, meta, yaml_content, gate_service=gate_service)
print(title_to_id)
# {"Research": "a1b2...", "Implement": "c3d4...", "Test": "e5f6..."}

# Or load directly from a file
title_to_id = load_todolist_file(service, meta, "path/to/todolist.yaml")

# Tasks are now created with real UUIDs and proper dependency chains
tasks = service.list_tasks("my-project")
for t in tasks:
    print(f"{t.title} [{t.status.value}] deps={t.dependencies}")
```

## Create Todolist from Template

Templates use `{variable}` placeholders that are substituted at load time via a `context` dict. This enables reusable workflow definitions.

```python
from agenttoodoux import load_todolist_file, create_service, ExecutionMetadata, Settings

settings = Settings(database_url="sqlite:///:memory:", storage_root="/tmp/atd_tpl/")
service = create_service(settings)
meta = ExecutionMetadata(agent_id="orchestrator")

# Instantiate the onboarding template for a specific user
titles = load_todolist_file(
    service, meta,
    "tests/data/todolist_onboarding.yaml",
    context={
        "user_id": "u-789",
        "user_name": "Jane Smith",
        "user_email": "jane@example.com",
    },
)
print(titles)
# {"Gather info for Jane Smith": "uuid-1", "Validate identity for Jane Smith": "uuid-2", ...}

# Each user gets their own isolated list
tasks = service.list_tasks("onboarding-u-789")
for t in tasks:
    print(f"  {t.title} [P{t.priority}] input={t.input_data}")

# Reuse the same template for another user
titles_b = load_todolist_file(
    service, meta,
    "tests/data/todolist_onboarding.yaml",
    context={"user_id": "u-456", "user_name": "Bob", "user_email": "bob@example.com"},
)
# Creates a separate "onboarding-u-456" list with Bob's data
```

### Writing a template

```yaml
# templates/onboarding.yaml
variables:        # Declares expected variables (validated at load time)
  - user_id
  - user_name

list_id: "onboarding-{user_id}"
tasks:
  - title: "Gather info for {user_name}"
    type: "task"
    priority: 1
    input_data:
      user_id: "{user_id}"
      user_name: "{user_name}"
  - title: "Score {user_name}"
    dependencies:
      - "Gather info for {user_name}"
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
