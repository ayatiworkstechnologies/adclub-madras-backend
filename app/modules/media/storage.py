import os
import re
import uuid
from functools import lru_cache
from pathlib import Path
from typing import BinaryIO, Protocol

from app.core.config import settings


class MediaStorage(Protocol):
    """Where files live. Keys are relative, slash-separated names. An S3-compatible
    backend needs only these three methods and a new MEDIA_STORAGE value."""

    def save(self, key: str, data: bytes) -> None: ...

    def open(self, key: str) -> BinaryIO:
        """Raises FileNotFoundError when there is no such file."""
        ...

    def delete(self, key: str) -> None:
        """Does nothing when the file is already gone."""
        ...


# Keys are made by the service, never from user input. This is the second line of defence.
_KEY = re.compile(r"\d{4}/\d{2}/[0-9a-f]{32}(_web|_thumb|_share)?\.(png|jpg|webp|pdf)")


class LocalDiskStorage:

    def __init__(self, root: Path) -> None:
        self.root = root.resolve()

    def _path(self, key: str) -> Path:
        if not _KEY.fullmatch(key):
            raise ValueError("Invalid storage key")
        # Windows can return the same path with a \\?\ prefix while another upload is
        # creating the month folder, which would look like a path outside the root.
        path = Path(str((self.root / key).resolve()).removeprefix("\\\\?\\"))
        if not path.is_relative_to(self.root):
            raise ValueError("Storage key is outside the media folder")
        return path

    def save(self, key: str, data: bytes) -> None:
        path = self._path(key)
        path.parent.mkdir(parents=True, exist_ok=True)
        # Written beside the target and renamed, so a half-written file is never served.
        temporary = path.with_name(f".{uuid.uuid4().hex}.tmp")
        try:
            with temporary.open("xb") as file:
                file.write(data)
                file.flush()
                os.fsync(file.fileno())
            os.replace(temporary, path)
        finally:
            temporary.unlink(missing_ok=True)

    def open(self, key: str) -> BinaryIO:
        return self._path(key).open("rb")

    def delete(self, key: str) -> None:
        self._path(key).unlink(missing_ok=True)


@lru_cache
def get_storage() -> MediaStorage:
    return LocalDiskStorage(settings.media_root)
