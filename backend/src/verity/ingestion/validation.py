"""Upload checks that run before a file is stored.

The extension and the browser's content type are only claims. The type is decided by looking at
the bytes, and it must agree with the extension.
"""

import re
import unicodedata
import zipfile
from pathlib import PurePosixPath
from typing import BinaryIO

from verity.errors import ValidationFailedError

CONTENT_TYPES = {
    "pdf": "application/pdf",
    "docx": "application/vnd.openxmlformats-officedocument.wordprocessingml.document",
    "txt": "text/plain; charset=utf-8",
    "md": "text/markdown; charset=utf-8",
}
_EXTENSIONS = {".pdf": "pdf", ".docx": "docx", ".txt": "txt", ".md": "md", ".markdown": "md"}

# A .docx file is a zip archive. These limits stop one that unpacks to something enormous.
_MAX_UNPACKED_BYTES = 300 * 1024 * 1024
_MAX_ARCHIVE_ENTRIES = 5000


def clean_filename(raw: str | None) -> str:
    """Reduce a client-supplied name to a safe display name. It is never used as a path."""
    name = PurePosixPath((raw or "").replace("\\", "/")).name
    name = unicodedata.normalize("NFC", name)
    # Control and format characters include the right-to-left override used to disguise extensions.
    name = "".join(c for c in name if unicodedata.category(c)[0] != "C")
    name = re.sub(r'[<>:"|?*]', "_", name).strip(" .")
    if not name:
        raise ValidationFailedError("The file needs a name.", code="invalid_filename")
    if len(name) > 200:
        stem, dot, extension = name.rpartition(".")
        name = f"{stem[: 199 - len(extension)]}{dot}{extension}" if dot else name[:200]
    return name


def detect_file_type(filename: str, file: BinaryIO) -> str:
    """Return the file type, or raise when it is unsupported or does not match its content."""
    file_type = _EXTENSIONS.get(PurePosixPath(filename).suffix.lower())
    if file_type is None:
        raise ValidationFailedError(
            "This file type is not supported. Upload a PDF, DOCX, TXT or Markdown file.",
            code="unsupported_file_type",
        )
    file.seek(0)
    head = file.read(1024)
    file.seek(0)
    if not head:
        raise ValidationFailedError("The file is empty.", code="empty_file")

    if file_type == "pdf":
        valid = b"%PDF-" in head
    elif file_type == "docx":
        valid = _is_docx(file)
    else:
        valid = _is_text(file)
    file.seek(0)
    if not valid:
        raise ValidationFailedError(
            f"The file's content does not match its .{file_type} extension.",
            code="content_mismatch",
        )
    return file_type


def _is_docx(file: BinaryIO) -> bool:
    try:
        with zipfile.ZipFile(file) as archive:
            entries = archive.infolist()
    except zipfile.BadZipFile:
        return False
    if (
        len(entries) > _MAX_ARCHIVE_ENTRIES
        or sum(entry.file_size for entry in entries) > _MAX_UNPACKED_BYTES
    ):
        raise ValidationFailedError(
            "The document unpacks to an unreasonable size.", code="archive_too_large"
        )
    names = {entry.filename for entry in entries}
    return "word/document.xml" in names and "[Content_Types].xml" in names


def _is_text(file: BinaryIO) -> bool:
    data = file.read()
    if b"\x00" in data:
        return False
    try:
        data.decode("utf-8-sig")
    except UnicodeDecodeError:
        return False
    return True
