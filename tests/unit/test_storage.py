"""File validation: extension, magic bytes, size and path traversal."""

import pytest

from core.exceptions import FileTooLargeError, NotFoundError, UnsupportedFileError
from core.storage import LocalStorage, detect_mime, validate_upload
from tests.pdf_builder import build_pdf


def test_valid_pdf_is_accepted():
    extension, mime = validate_upload(build_pdf(["hello"]), "invoice.pdf")

    assert extension == ".pdf"
    assert mime == "application/pdf"


def test_content_must_match_the_extension():
    png_header = b"\x89PNG\r\n\x1a\n" + b"\x00" * 64
    with pytest.raises(UnsupportedFileError):
        validate_upload(png_header, "invoice.pdf")


def test_unknown_extension_is_rejected():
    with pytest.raises(UnsupportedFileError):
        validate_upload(build_pdf(["x"]), "invoice.txt")


def test_script_with_pdf_extension_is_rejected():
    with pytest.raises(UnsupportedFileError):
        validate_upload(b"#!/bin/sh\necho pwned\n", "invoice.pdf")


def test_empty_file_is_rejected():
    with pytest.raises(UnsupportedFileError):
        validate_upload(b"", "invoice.pdf")


def test_size_limit_is_enforced(monkeypatch):
    from core.config import settings

    monkeypatch.setattr(settings, "max_upload_mb", 1)
    oversized = b"x" * (2 * 1024 * 1024)
    with pytest.raises(FileTooLargeError):
        validate_upload(oversized, "big.pdf")


def test_detect_mime_reads_magic_bytes():
    assert detect_mime(build_pdf(["x"])) == "application/pdf"
    assert detect_mime(b"\xff\xd8\xff\xe0" + b"\x00" * 32) == "image/jpeg"
    assert detect_mime(b"plain text") is None


def test_storage_uses_generated_keys_and_blocks_traversal(tmp_path):
    storage = LocalStorage(tmp_path)
    key = storage.save("org-1", build_pdf(["x"]), ".pdf")

    assert key.startswith("org-1/")
    assert storage.read(key) == build_pdf(["x"])

    with pytest.raises(NotFoundError):
        storage._resolve("../../etc/passwd")

    with pytest.raises(NotFoundError):
        storage.read("org-1/../../../../windows/win.ini")


def test_delete_removes_the_file(tmp_path):
    storage = LocalStorage(tmp_path)
    key = storage.save("org-1", build_pdf(["x"]), ".pdf")

    assert storage.delete(key) is True
    assert storage.exists(key) is False
    assert storage.delete(key) is False
