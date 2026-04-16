"""Execution metadata injected into every tool call.

Ensures identity security and context awareness for agent operations.
"""

from pydantic import BaseModel, Field


class ExecutionMetadata(BaseModel):
    """Identity and context for the calling agent.

    Attributes:
        agent_id: Unique identifier of the agent making the call.
        workspace_context: Optional description of the agent's current
                           workspace or goal.
    """

    agent_id: str = Field(min_length=1)
    workspace_context: str = ""
