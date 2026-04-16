"""Domain exceptions for AgentTooDoux.

All custom exceptions inherit from TaskServiceError to allow
callers to catch any service-level error with a single handler.
"""


class TaskServiceError(Exception):
    """Base exception for TaskService operations."""


class TaskNotFoundError(TaskServiceError):
    """Raised when a task cannot be found by its ID."""


class GateNotFoundError(TaskServiceError):
    """Raised when a gate cannot be found by its ID."""


class InvalidStateError(TaskServiceError):
    """Raised when a task operation is invalid for the current state."""


class OwnershipError(TaskServiceError):
    """Raised when an agent attempts an operation on a task it does not own."""
