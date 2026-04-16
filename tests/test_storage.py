"""Tests for the storage layer."""

import pytest

from agenttoodoux.storage.local import LocalStorageProvider, PathTraversalError


class TestLocalStorageProvider:
    """Tests for the local filesystem storage provider."""

    def test_ensure_directory(self, tmp_path) -> None:
        """Directories are created under the storage root."""
        storage = LocalStorageProvider(str(tmp_path / "store"))
        storage.ensure_directory("list-1/task-1")
        assert (tmp_path / "store" / "list-1" / "task-1").is_dir()

    def test_write_and_read_file(self, tmp_path) -> None:
        """A file can be written and read back."""
        storage = LocalStorageProvider(str(tmp_path / "store"))
        content = b'{"key": "value"}'
        storage.write_file("list-1/task-1/output.json", content)

        result = storage.read_file("list-1/task-1/output.json")
        assert result == content

    def test_read_file_not_found(self, tmp_path) -> None:
        """Reading a nonexistent file raises FileNotFoundError."""
        storage = LocalStorageProvider(str(tmp_path / "store"))
        with pytest.raises(FileNotFoundError):
            storage.read_file("nonexistent/file.txt")

    def test_list_files(self, tmp_path) -> None:
        """All files under a directory are listed recursively."""
        storage = LocalStorageProvider(str(tmp_path / "store"))
        storage.write_file("list-1/task-1/a.txt", b"a")
        storage.write_file("list-1/task-1/sub/b.txt", b"b")

        files = storage.list_files("list-1/task-1")
        assert len(files) == 2
        assert "list-1/task-1/a.txt" in files
        assert "list-1/task-1/sub/b.txt" in files

    def test_list_files_empty(self, tmp_path) -> None:
        """Listing files in a nonexistent directory returns empty list."""
        storage = LocalStorageProvider(str(tmp_path / "store"))
        assert storage.list_files("nonexistent") == []

    def test_file_exists(self, tmp_path) -> None:
        """file_exists returns True for existing files, False otherwise."""
        storage = LocalStorageProvider(str(tmp_path / "store"))
        assert storage.file_exists("nope.txt") is False

        storage.write_file("exists.txt", b"data")
        assert storage.file_exists("exists.txt") is True

    def test_resolve_path(self, tmp_path) -> None:
        """resolve_path returns the absolute path under storage root."""
        storage = LocalStorageProvider(str(tmp_path / "store"))
        resolved = storage.resolve_path("list-1/task-1/output.json")
        expected = str((tmp_path / "store" / "list-1" / "task-1" / "output.json").resolve())
        assert resolved == expected

    def test_write_creates_parent_dirs(self, tmp_path) -> None:
        """Writing a file auto-creates parent directories."""
        storage = LocalStorageProvider(str(tmp_path / "store"))
        storage.write_file("deep/nested/dir/file.txt", b"data")
        assert (tmp_path / "store" / "deep" / "nested" / "dir" / "file.txt").exists()

    def test_write_overwrites_existing_file(self, tmp_path) -> None:
        """Writing to the same path overwrites previous content."""
        storage = LocalStorageProvider(str(tmp_path / "store"))
        storage.write_file("overwrite.txt", b"original")
        storage.write_file("overwrite.txt", b"replaced")
        assert storage.read_file("overwrite.txt") == b"replaced"

    def test_write_empty_content(self, tmp_path) -> None:
        """Writing empty bytes creates a zero-length file."""
        storage = LocalStorageProvider(str(tmp_path / "store"))
        storage.write_file("empty.txt", b"")
        assert storage.file_exists("empty.txt")
        assert storage.read_file("empty.txt") == b""


class TestPathTraversalProtection:
    """Tests for path traversal security."""

    def test_traversal_in_read_raises(self, tmp_path) -> None:
        """Reading a path that escapes root raises PathTraversalError."""
        storage = LocalStorageProvider(str(tmp_path / "store"))
        with pytest.raises(PathTraversalError):
            storage.read_file("../../etc/passwd")

    def test_traversal_in_write_raises(self, tmp_path) -> None:
        """Writing a path that escapes root raises PathTraversalError."""
        storage = LocalStorageProvider(str(tmp_path / "store"))
        with pytest.raises(PathTraversalError):
            storage.write_file("../../../tmp/evil.txt", b"hacked")

    def test_traversal_in_ensure_directory_raises(self, tmp_path) -> None:
        """Creating a directory outside root raises PathTraversalError."""
        storage = LocalStorageProvider(str(tmp_path / "store"))
        with pytest.raises(PathTraversalError):
            storage.ensure_directory("../../breakout")

    def test_traversal_in_list_files_raises(self, tmp_path) -> None:
        """Listing files outside root raises PathTraversalError."""
        storage = LocalStorageProvider(str(tmp_path / "store"))
        with pytest.raises(PathTraversalError):
            storage.list_files("../../../")

    def test_traversal_in_resolve_path_raises(self, tmp_path) -> None:
        """Resolving a path outside root raises PathTraversalError."""
        storage = LocalStorageProvider(str(tmp_path / "store"))
        with pytest.raises(PathTraversalError):
            storage.resolve_path("../../secret")

    def test_traversal_in_file_exists_raises(self, tmp_path) -> None:
        """Checking existence outside root raises PathTraversalError."""
        storage = LocalStorageProvider(str(tmp_path / "store"))
        with pytest.raises(PathTraversalError):
            storage.file_exists("../../../etc/hosts")
