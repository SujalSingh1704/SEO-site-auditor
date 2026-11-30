"""Helpers shared by the check modules."""
from __future__ import annotations

import re
from urllib.parse import urlparse

from core.models import PageContext

QUESTION_START = re.compile(
    r"^(what|how|why|when|where|who|which|can|does|do|is|are|should|will)\b", re.I)


def is_question(text: str) -> bool:
    t = text.strip()
    return t.endswith("?") or bool(QUESTION_START.match(t))


def word_count(text: str) -> int:
    return len(text.split())


def host(url: str) -> str:
    h = (urlparse(url).hostname or "").lower()
    return h[4:] if h.startswith("www.") else h


def jsonld_types(ctx: PageContext) -> set[str]:
    out: set[str] = set()
    for node in ctx.jsonld:
        t = node.get("@type")
        for item in t if isinstance(t, list) else [t]:
            if isinstance(item, str):
                out.add(item)
    return out


def has_type(ctx: PageContext, *names: str) -> bool:
    return bool(jsonld_types(ctx) & set(names))


def short(s: str, n: int = 60) -> str:
    s = s or ""
    return s if len(s) <= n else s[: n - 1] + "…"
