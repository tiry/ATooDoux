"""Artifact manifest management for AgentTooDoux.

Handles creation, serialization, and reading of manifest.json files
that track task outputs, their types, and checksums.
"""

import hashlib
import json

from pydantic import BaseModel

from agenttoodoux.storage import StorageProvider

MANIFEST_FILENAME = "manifest.json"


class ArtifactEntry(BaseModel):
    """A single artifact produced by a task.

    Attributes:
        name: Human-readable name of the artifact.
        type: Category of the artifact (e.g., 'data', 'log').
        path: Relative path to the artifact file within the task directory.
    """

    name: str
    type: str
    path: str


class Manifest(BaseModel):
    """Complete manifest describing all artifacts for a task.

    Attributes:
        task_id: UUID of the task that produced these artifacts.
        agent_id: ID of the agent that completed the task.
        artifacts: List of artifact entries.
        checksums: Mapping of artifact name to SHA-256 hex digest.
    """

    task_id: str
    agent_id: str
    artifacts: list[ArtifactEntry]
    checksums: dict[str, str]


def compute_checksum(data: bytes) -> str:
    """Compute SHA-256 hex digest for the given data.

    Args:
        data: Raw bytes to hash.

    Returns:
        Hex-encoded SHA-256 hash string.
    """
    return hashlib.sha256(data).hexdigest()


def _manifest_path(rel_path: str) -> str:
    """Build the manifest file path, avoiding double slashes.

    Args:
        rel_path: Relative directory path (may or may not end with /).

    Returns:
        Clean path to manifest.json.
    """
    return f"{rel_path.rstrip('/')}/{MANIFEST_FILENAME}"


def write_manifest(
    storage: StorageProvider,
    rel_path: str,
    manifest: Manifest,
) -> None:
    """Write a manifest to storage at the given task directory.

    Args:
        storage: The storage provider to write to.
        rel_path: Relative path of the task directory.
        manifest: The manifest to serialize and write.
    """
    path = _manifest_path(rel_path)
    content = json.dumps(manifest.model_dump(), indent=2).encode("utf-8")
    storage.write_file(path, content)


def read_manifest(
    storage: StorageProvider,
    rel_path: str,
) -> Manifest:
    """Read and parse a manifest from storage.

    Args:
        storage: The storage provider to read from.
        rel_path: Relative path of the task directory.

    Returns:
        The parsed Manifest object.

    Raises:
        FileNotFoundError: If the manifest file does not exist.
    """
    path = _manifest_path(rel_path)
    data = storage.read_file(path)
    return Manifest.model_validate_json(data)
