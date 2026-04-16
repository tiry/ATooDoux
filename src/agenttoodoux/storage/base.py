"""Abstract base class for storage providers.

Defines the interface that all storage backends (local, S3, etc.)
must implement to handle file I/O for task artifacts.
"""

from abc import ABC, abstractmethod


class StorageProvider(ABC):
    """Abstract storage provider for task artifact management.

    All paths passed to methods are relative paths resolved
    against the provider's configured root.
    """

    @abstractmethod
    def ensure_directory(self, rel_path: str) -> None:
        """Create the directory at rel_path if it does not exist.

        Args:
            rel_path: Relative directory path to create.
        """

    @abstractmethod
    def write_file(self, rel_path: str, content: bytes) -> None:
        """Write content to a file at rel_path.

        Args:
            rel_path: Relative file path.
            content: Raw bytes to write.
        """

    @abstractmethod
    def read_file(self, rel_path: str) -> bytes:
        """Read and return the contents of a file at rel_path.

        Args:
            rel_path: Relative file path.

        Returns:
            The file contents as bytes.

        Raises:
            FileNotFoundError: If the file does not exist.
        """

    @abstractmethod
    def list_files(self, rel_path: str) -> list[str]:
        """List all files under the given relative directory path.

        Args:
            rel_path: Relative directory path.

        Returns:
            List of relative file paths under the directory.
        """

    @abstractmethod
    def file_exists(self, rel_path: str) -> bool:
        """Check whether a file exists at rel_path.

        Args:
            rel_path: Relative file path.

        Returns:
            True if the file exists, False otherwise.
        """

    @abstractmethod
    def resolve_path(self, rel_path: str) -> str:
        """Resolve a relative path to an absolute path or URL.

        Args:
            rel_path: Relative path to resolve.

        Returns:
            Absolute filesystem path or presigned URL.
        """
