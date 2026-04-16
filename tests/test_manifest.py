"""Tests for the artifact manifest module."""

import pytest

from agenttoodoux.manifest import (
    ArtifactEntry,
    Manifest,
    _manifest_path,
    compute_checksum,
    read_manifest,
    write_manifest,
)
from agenttoodoux.storage.local import LocalStorageProvider


class TestComputeChecksum:
    """Tests for SHA-256 checksum computation."""

    def test_known_hash(self) -> None:
        """Checksum of known data matches expected SHA-256."""
        data = b"hello world"
        expected = "b94d27b9934d3e08a52e52d7da7dabfac484efe37a5380ee9088f7ace2efcde9"
        assert compute_checksum(data) == expected

    def test_empty_data(self) -> None:
        """Checksum of empty bytes is the SHA-256 of empty input."""
        result = compute_checksum(b"")
        assert len(result) == 64  # SHA-256 hex length


class TestManifestPath:
    """Tests for manifest path construction."""

    def test_path_without_trailing_slash(self) -> None:
        """Path without trailing slash produces clean manifest path."""
        assert _manifest_path("list-1/task-1") == "list-1/task-1/manifest.json"

    def test_path_with_trailing_slash(self) -> None:
        """Trailing slash is stripped to avoid double-slash."""
        assert _manifest_path("list-1/task-1/") == "list-1/task-1/manifest.json"


class TestManifestRoundTrip:
    """Tests for writing and reading manifest files."""

    def test_write_and_read(self, tmp_path) -> None:
        """A manifest can be written and read back identically."""
        storage = LocalStorageProvider(str(tmp_path / "store"))
        storage.ensure_directory("list-1/task-1")

        manifest = Manifest(
            task_id="task-1",
            agent_id="agent-a",
            artifacts=[
                ArtifactEntry(
                    name="output.json",
                    type="data",
                    path="output/output.json",
                ),
                ArtifactEntry(
                    name="log.txt",
                    type="log",
                    path="output/log.txt",
                ),
            ],
            checksums={"output.json": "abc123"},
        )

        write_manifest(storage, "list-1/task-1", manifest)
        loaded = read_manifest(storage, "list-1/task-1")

        assert loaded.task_id == manifest.task_id
        assert loaded.agent_id == manifest.agent_id
        assert len(loaded.artifacts) == 2
        assert loaded.checksums == manifest.checksums

    def test_write_and_read_with_trailing_slash(self, tmp_path) -> None:
        """Manifest round-trips correctly even with trailing slash in rel_path."""
        storage = LocalStorageProvider(str(tmp_path / "store"))
        storage.ensure_directory("list-1/task-2")

        manifest = Manifest(
            task_id="task-2",
            agent_id="agent-b",
            artifacts=[],
            checksums={},
        )

        write_manifest(storage, "list-1/task-2/", manifest)
        loaded = read_manifest(storage, "list-1/task-2/")

        assert loaded.task_id == "task-2"

    def test_read_nonexistent_raises(self, tmp_path) -> None:
        """Reading a manifest that doesn't exist raises FileNotFoundError."""
        storage = LocalStorageProvider(str(tmp_path / "store"))
        with pytest.raises(FileNotFoundError):
            read_manifest(storage, "nonexistent/task")
