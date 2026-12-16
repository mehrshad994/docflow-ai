"""Local file storage with tenant-scoped, non-guessable keys.

The user supplied filename is never used to build a path: it is kept only as
``original_filename`` metadata. Production swaps this class for an S3-compatible
implementation without touching the services.
"""

import mimetypes
import uuid
from datetime import UTC, datetime
from pathlib import Path

from core.config import settings
from core.exceptions import NotFoundError

_PDF_MAGIC = b"%PDF"
_PNG_MAGIC = b"\x89PNG\r\n\x1a\n"
_JPEG_MAGIC = b"\xff\xd8\xff"

ALLOWED_EXTENSIONS = {".pdf", ".png", ".jpg", ".jpeg"}
ALLOWED_MIME_TYPES = {"application/pdf", "image/png", "image/jpeg"}

_EXTENSION_MIME = {
    ".pdf": "application/pdf",
    ".png": "image/png",
    ".jpg": "image/jpeg",
    ".jpeg": "image/jpeg",
}


def detect_extension(filename: str) -> str:
    suffix = Path(filename or "").suffix.lower()
    if suffix not in ALLOWED_EXTENSIONS:
        raise ValueError(f"Unsupported file extension '{suffix or 'none'}'.")
    return suffix


def detect_mime(data: bytes) -> str | None:
    """Identify the real content type from magic bytes, not from the filename."""
    if data[:4] == _PDF_MAGIC:
        return "application/pdf"
    if data[:8] == _PNG_MAGIC:
        return "image/png"
    if data[:3] == _JPEG_MAGIC:
        return "image/jpeg"
    return None


def validate_upload(data: bytes, filename: str) -> tuple[str, str]:
    """Return ``(extension, mime_type)`` or raise a domain error."""
    from core.exceptions import UnsupportedFileError

    if not data:
        raise UnsupportedFileError("The uploaded file is empty.")
    if len(data) > settings.max_upload_bytes:
        from core.exceptions import FileTooLargeError

        raise FileTooLargeError(
            f"File exceeds the {settings.max_upload_mb} MB limit.",
            details={"max_upload_mb": settings.max_upload_mb},
        )

    try:
        extension = detect_extension(filename)
    except ValueError as exc:
        raise UnsupportedFileError(str(exc)) from exc

    magic_mime = detect_mime(data)
    if magic_mime is None:
        raise UnsupportedFileError("File content does not match a supported format.")
    if magic_mime != _EXTENSION_MIME[extension]:
        raise UnsupportedFileError(
            "File extension does not match its actual content.",
            details={"declared_extension": extension, "detected_type": magic_mime},
        )
    return extension, magic_mime


class LocalStorage:
    """Stores files under ``{root}/{organization_id}/{YYYY}/{MM}/{uuid}{ext}``."""

    def __init__(self, root: Path | None = None) -> None:
        self._root = Path(root or settings.storage_root)

    @property
    def root(self) -> Path:
        return self._root

    def save(self, organization_id: str, data: bytes, extension: str) -> str:
        now = datetime.now(UTC)
        storage_key = f"{organization_id}/{now:%Y}/{now:%m}/{uuid.uuid4().hex}{extension}"
        destination = self._root / storage_key
        destination.parent.mkdir(parents=True, exist_ok=True)
        destination.write_bytes(data)
        return storage_key

    def read(self, storage_key: str) -> bytes:
        path = self._resolve(storage_key)
        if not path.is_file():
            raise NotFoundError("Stored file is missing.")
        return path.read_bytes()

    def delete(self, storage_key: str) -> bool:
        path = self._resolve(storage_key)
        if path.is_file():
            path.unlink()
            return True
        return False

    def exists(self, storage_key: str) -> bool:
        return self._resolve(storage_key).is_file()

    def _resolve(self, storage_key: str) -> Path:
        # ``resolve`` + prefix check blocks path traversal through storage keys.
        candidate = (self._root / storage_key).resolve()
        root = self._root.resolve()
        if root != candidate and root not in candidate.parents:
            raise NotFoundError("Invalid storage key.")
        return candidate


def guess_mime(filename: str) -> str:
    return mimetypes.guess_type(filename)[0] or "application/octet-stream"


__all__ = [
    "ALLOWED_EXTENSIONS",
    "ALLOWED_MIME_TYPES",
    "LocalStorage",
    "detect_mime",
    "guess_mime",
    "validate_upload",
]
