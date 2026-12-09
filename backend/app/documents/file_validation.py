from __future__ import annotations

import hashlib
import os
from dataclasses import dataclass
from io import BytesIO
from pathlib import Path
from zipfile import BadZipFile, ZipFile


class FileValidationError(ValueError):
    def __init__(self, code: str, message: str):
        super().__init__(message)
        self.code = code


@dataclass(frozen=True)
class ValidatedUpload:
    filename: str
    extension: str
    media_type: str
    size_bytes: int
    checksum_sha256: str
    content: bytes


MEDIA_TYPES = {
    ".pdf": "application/pdf",
    ".docx": "application/vnd.openxmlformats-officedocument.wordprocessingml.document",
    ".xlsx": "application/vnd.openxmlformats-officedocument.spreadsheetml.sheet",
}


def _validate_zip_package(content: bytes, extension: str) -> None:
    required_prefix = "word/" if extension == ".docx" else "xl/"
    try:
        with ZipFile(BytesIO(content)) as archive:
            names = archive.namelist()
            if "[Content_Types].xml" not in names or not any(name.startswith(required_prefix) for name in names):
                raise FileValidationError("content_mismatch", "File content does not match its extension")
    except BadZipFile as exc:
        raise FileValidationError("invalid_package", "Office document package is invalid") from exc


def validate_upload(filename: str, content: bytes, declared_media_type: str | None = None) -> ValidatedUpload:
    safe_name = Path(filename or "").name[:255]
    extension = Path(safe_name).suffix.lower()
    if not safe_name or extension not in MEDIA_TYPES:
        raise FileValidationError("unsupported_type", "Choose a PDF, DOCX or XLSX file")
    max_size = int(os.getenv("MAX_UPLOAD_BYTES", str(10 * 1024 * 1024)))
    if not content:
        raise FileValidationError("empty_file", "File cannot be empty")
    if len(content) > max_size:
        raise FileValidationError("file_too_large", "File exceeds the configured size limit")
    if extension == ".pdf" and not content.startswith(b"%PDF-"):
        raise FileValidationError("content_mismatch", "File content does not match its extension")
    if extension in {".docx", ".xlsx"}:
        _validate_zip_package(content, extension)
    expected = MEDIA_TYPES[extension]
    if declared_media_type and declared_media_type not in {expected, "application/octet-stream"}:
        raise FileValidationError("media_type_mismatch", "Declared media type does not match the file")
    return ValidatedUpload(
        filename=safe_name,
        extension=extension,
        media_type=expected,
        size_bytes=len(content),
        checksum_sha256=hashlib.sha256(content).hexdigest(),
        content=content,
    )
