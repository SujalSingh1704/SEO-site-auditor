"""SCO agent checks. Each returns (passed, value, expected)."""
from __future__ import annotations

import re

from checks.common import host, jsonld_types
from core.models import PageContext

KNOWN_TYPES = {"Article", "WebPage", "WebApplication", "Organization", "Person", "FAQPage",
               "HowTo", "Product", "BlogPosting", "BreadcrumbList", "WebSite", "NewsArticle",
               "LocalBusiness", "QAPage", "SoftwareApplication"}
STOPWORDS = {"this", "that", "with", "from", "your", "have", "what", "when", "where", "which",
             "about", "into", "there", "their", "they", "will", "more", "than", "then", "them",
             "also", "here", "home", "page", "welcome", "best", "guide"}
TOKEN_RE = re.compile(r"[a-z][a-z0-9-]{3,}")


def jsonld_present(ctx: PageContext, p: dict):
    n = len(ctx.jsonld)
    return n > 0, f"{n} JSON-LD entities", ">= 1 JSON-LD entity"


def schema_type(ctx: PageContext, p: dict):
    types = jsonld_types(ctx)
    known = sorted(types & KNOWN_TYPES)
    return bool(known), ", ".join(known) or (", ".join(sorted(types)) or "none"), "recognised schema.org type"


def entity_sameas(ctx: PageContext, p: dict):
    for node in ctx.jsonld:
        t = node.get("@type")
        types = t if isinstance(t, list) else [t]
        if {"Organization", "Person"} & set(types) and node.get("sameAs"):
            return True, "entity with sameAs", "Organization/Person with sameAs"
    return False, "missing", "Organization/Person with sameAs"


def breadcrumb(ctx: PageContext, p: dict):
    ok = "BreadcrumbList" in jsonld_types(ctx)
    return ok, "found" if ok else "missing", "BreadcrumbList"


def _tokens(s: str) -> set[str]:
    return {t for t in TOKEN_RE.findall(s.lower()) if t not in STOPWORDS}


def topic_consistency(ctx: PageContext, p: dict):
    h1 = " ".join(ctx.h1s)
    shared = _tokens(ctx.title) & _tokens(h1) & _tokens(" ".join(ctx.paragraphs))
    return bool(shared), ", ".join(sorted(shared)[:3]) or "no shared term", "shared topic term"


def internal_links(ctx: PageContext, p: dict):
    need = p.get("min", 3)
    own = host(ctx.url)
    n = sum(1 for u, _ in ctx.links if host(u) == own)
    return n >= need, f"{n} internal links", f">= {need}"


CHECKS = {f.__name__: f for f in (jsonld_present, schema_type, entity_sameas, breadcrumb,
                                  topic_consistency, internal_links)}
