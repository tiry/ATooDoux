"""Storage package for AgentTooDoux.

Re-exports the StorageProvider ABC for convenient imports.
"""

from agenttoodoux.storage.base import StorageProvider

__all__ = ["StorageProvider"]
