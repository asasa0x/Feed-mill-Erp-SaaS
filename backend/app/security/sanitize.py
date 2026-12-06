from __future__ import annotations

import re
import unicodedata

_SCRIPT_TAG_RE = re.compile(r"<\s*script[^>]*>.*?<\s*/\s*script\s*>", re.IGNORECASE | re.DOTALL)
_HTML_TAG_RE = re.compile(r"<[^>]+>")
_CTRL_CHARS_RE = re.compile(r"[\x00-\x08\x0b\x0c\x0e-\x1f\x7f]")
_SLUG_RE = re.compile(r"[^a-z0-9]+")


def sanitize_text(value: str | None, max_len: int | None = None) -> str | None:
    if value is None:
        return None
    cleaned = _CTRL_CHARS_RE.sub("", value)
    cleaned = _SCRIPT_TAG_RE.sub("", cleaned)
    cleaned = _HTML_TAG_RE.sub("", cleaned)
    cleaned = cleaned.strip()
    if max_len is not None and len(cleaned) > max_len:
        cleaned = cleaned[:max_len]
    return cleaned


def sanitize_code(value: str) -> str:
    cleaned = sanitize_text(value, max_len=40) or ""
    cleaned = re.sub(r"[^A-Za-z0-9_-]", "", cleaned).upper()
    return cleaned


def slugify(value: str) -> str:
    normalized = unicodedata.normalize("NFKD", value).encode("ascii", "ignore").decode("ascii")
    slug = _SLUG_RE.sub("-", normalized.lower()).strip("-")
    return slug[:100] or "organization"
