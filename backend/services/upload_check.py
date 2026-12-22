"""Checks that an uploaded file really is the type its name claims."""
from pathlib import Path
from typing import Optional

from config import ALLOWED_EXTENSIONS, IMAGE_EXTENSIONS, VIDEO_EXTENSIONS

_RIFF_VIDEO = {".avi"}


def _matches(suffix: str, head: bytes) -> bool:
    if suffix in (".jpg", ".jpeg"):
        return head.startswith(b"\xff\xd8\xff")
    if suffix == ".png":
        return head.startswith(b"\x89PNG\r\n\x1a\n")
    if suffix == ".gif":
        return head[:6] in (b"GIF87a", b"GIF89a")
    if suffix == ".bmp":
        return head.startswith(b"BM")
    if suffix == ".tiff":
        return head[:4] in (b"II*\x00", b"MM\x00*")
    if suffix == ".webp":
        return head[:4] == b"RIFF" and head[8:12] == b"WEBP"
    if suffix == ".pdf":
        return b"%PDF-" in head[:1024]
    if suffix in _RIFF_VIDEO:
        return head[:4] == b"RIFF" and head[8:12] == b"AVI "
    if suffix in (".mp4", ".mov", ".m4v"):
        return head[4:8] in (b"ftyp", b"moov", b"mdat", b"wide", b"free")
    if suffix in (".webm", ".mkv"):
        return head.startswith(b"\x1a\x45\xdf\xa3")
    if suffix == ".txt":
        return b"\x00" not in head
    return False


def problem_with(filename: str, content: bytes) -> Optional[str]:
    """Reason the file cannot be accepted, or None."""
    suffix = Path(filename or "").suffix.lower()
    if suffix not in ALLOWED_EXTENSIONS:
        return "file type not supported"
    if not content:
        return "file is empty"
    if not _matches(suffix, content[:2048]):
        return f"content is not a valid {suffix[1:].upper()} file"
    return None


def kind_of(filename: str) -> str:
    suffix = Path(filename).suffix.lower()
    if suffix in IMAGE_EXTENSIONS:
        return "image"
    if suffix in VIDEO_EXTENSIONS:
        return "video"
    return "pdf" if suffix == ".pdf" else "text"
