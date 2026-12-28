"""Validated value-only requests for the isolated public-read boundary.

The namespaced paths deliberately do not impersonate the legacy Flask API.
Unknown routes (including every legacy result route) have no producer here.
"""
from __future__ import annotations

import re
from dataclasses import dataclass
from urllib.parse import parse_qsl
from uuid import UUID


@dataclass(frozen=True, slots=True)
class PublicRequest:
    operation: str
    document_id: str | None = None
    query: str | None = None
    limit: int = 100
    offset: int = 0


def _number(value: str, minimum: int, maximum: int) -> int:
    if not re.fullmatch(r"[0-9]{1,7}", value):
        raise ValueError("invalid number")
    value = int(value)
    if not minimum <= value <= maximum:
        raise ValueError("invalid number")
    return value


def parse_public_request(environ) -> PublicRequest | None:
    """Only these scalar request values cross into a producer, never WSGI."""
    try:
        if (environ.get("REQUEST_METHOD") != "GET"
                or environ.get("SCRIPT_NAME", "") != ""
                or environ.get("CONTENT_LENGTH", "") not in ("", "0")
                or environ.get("HTTP_TRANSFER_ENCODING")):
            return None
        path = environ.get("PATH_INFO")
        raw = environ.get("QUERY_STRING", "")
        if (type(path) is not str or len(path) > 160
                or type(raw) is not str or len(raw) > 4096
                or not raw.isascii() or re.search(r"%(?![0-9A-Fa-f]{2})", raw)
                or any(ord(c) < 32 or ord(c) == 127 for c in raw)):
            return None
        fields = parse_qsl(raw, keep_blank_values=True, strict_parsing=True,
                           encoding="utf-8", errors="strict", max_num_fields=2)
        params = dict(fields)
        if len(params) != len(fields):
            return None
        if path == "/" and not params:
            # Retain the original dedicated transport fixture only.
            return PublicRequest("fixture")
        if path == "/sec04/public/catalog" and not params:
            return PublicRequest("catalog")
        match = re.fullmatch(r"/sec04/public/documents/([0-9a-f-]{36})/chunks", path)
        if match:
            doc = match.group(1)
            if str(UUID(doc)) != doc or not params.keys() <= {"limit", "offset"}:
                return None
            return PublicRequest("chunks", document_id=doc,
                                 limit=_number(params.get("limit", "100"), 1, 100),
                                 offset=_number(params.get("offset", "0"), 0, 1_000_000))
        if path == "/sec04/public/keyword" and params.keys() <= {"q", "top_k"}:
            decoded = params.get("q", "")
            # Reject ASCII C0 and DEL before trimming, including at either
            # edge. Remaining Python whitespace is normalized only at the edges.
            if any(ord(c) < 32 or ord(c) == 127 for c in decoded):
                return None
            query = decoded.strip()
            if not 0 < len(query) <= 512:
                return None
            return PublicRequest("keyword", query=query,
                                 limit=_number(params.get("top_k", "6"), 1, 50))
        return None
    except (TypeError, ValueError, UnicodeError):
        return None
