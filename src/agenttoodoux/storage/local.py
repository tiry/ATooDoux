"""Local filesystem storage provider.

Implements the StorageProvider interface using pathlib
to read/write files relative to a configurable root directory.
"""

from pathlib import Path

from agenttoodoux.storage import StorageProvider


class PathTraversalError(ValueError):
    """Raised when a relative path resolves outside the storage root."""


class LocalStorageProvider(StorageProvider):
    """Storage provider backed by the local filesystem.

    All operations validate that resolved paths stay within
    the configured storage root to prevent path traversal attacks.

    Attributes:
        root: The absolute root directory for all storage operations.
    """

    def __init__(self, storage_root: str) -> None:
        """Initialize with a root directory path.

        Args:
            storage_root: Path to the root storage directory.
                          Will be created if it does not exist.
        """
        self.root = Path(storage_root).resolve()
        self.root.mkdir(parents=True, exist_ok=True)

    def _safe_resolve(self, rel_path: str) -> Path:
        """Resolve a relative path and validate it stays under root.

        Args:
            rel_path: Relative path to resolve.

        Returns:
            The resolved absolute Path.

        Raises:
            PathTraversalError: If the path escapes the storage root.
        """
        full_path = (self.root / rel_path).resolve()
        if not full_path.is_relative_to(self.root):
            raise PathTraversalError(f"Path '{rel_path}' resolves outside storage root")
        return full_path

    def ensure_directory(self, rel_path: str) -> None:
        """Create the directory at rel_path if it does not exist."""
        full_path = self._safe_resolve(rel_path)
        full_path.mkdir(parents=True, exist_ok=True)

    def write_file(self, rel_path: str, content: bytes) -> None:
        """Write content to a file at rel_path."""
        full_path = self._safe_resolve(rel_path)
        full_path.parent.mkdir(parents=True, exist_ok=True)
        full_path.write_bytes(content)

    def read_file(self, rel_path: str) -> bytes:
        """Read and return the contents of a file at rel_path.

        Raises:
            FileNotFoundError: If the file does not exist.
        """
        full_path = self._safe_resolve(rel_path)
        if not full_path.exists():
            raise FileNotFoundError(f"File not found: {rel_path}")
        return full_path.read_bytes()

    def list_files(self, rel_path: str) -> list[str]:
        """List all files under the given relative directory path."""
        full_path = self._safe_resolve(rel_path)
        if not full_path.exists():
            return []
        return [str(f.relative_to(self.root)) for f in full_path.rglob("*") if f.is_file()]

    def file_exists(self, rel_path: str) -> bool:
        """Check whether a file exists at rel_path."""
        return self._safe_resolve(rel_path).is_file()

    def resolve_path(self, rel_path: str) -> str:
        """Resolve a relative path to an absolute filesystem path."""
        return str(self._safe_resolve(rel_path))
