"""ADO agent checks. Each returns (passed, value, expected)."""
from __future__ import annotations

from core.fetcher import robots_allows
from core.models import PageContext

DEFAULT_BOTS = ["GPTBot", "ClaudeBot", "PerplexityBot", "Google-Extended"]


def robots_ai_access(ctx: PageContext, p: dict):
    bots = p.get("bots", DEFAULT_BOTS)
    if not ctx.robots_txt:
        return True, "no robots.txt (all allowed)", "AI crawlers allowed"
    url = ctx.url or "https://example.invalid/"
    blocked = [b for b in bots if not robots_allows(ctx.robots_txt, b, url)]
    return not blocked, ("blocks " + ", ".join(blocked)) if blocked else "all allowed", "AI crawlers allowed"


def llms_txt(ctx: PageContext, p: dict):
    ok = bool(ctx.llms_txt and ctx.llms_txt.strip())
    return ok, "found" if ok else "missing", "/llms.txt"


def sitemap_present(ctx: PageContext, p: dict):
    ok = bool(ctx.sitemap_xml and ctx.sitemap_xml.strip())
    return ok, "found" if ok else "missing", "XML sitemap"


def no_js_content(ctx: PageContext, p: dict):
    need = p.get("minTextRatio", 0.1)
    if not ctx.html:
        return False, "no HTML", f"text/HTML >= {need:.0%}"
    ratio = len(ctx.text) / len(ctx.html)
    return ratio >= need, f"text/HTML {ratio:.0%}", f"text/HTML >= {need:.0%}"


def open_graph(ctx: PageContext, p: dict):
    have = [k for k in ("og:title", "og:description") if ctx.meta.get(k)]
    return len(have) == 2, ", ".join(have) or "missing", "og:title and og:description"


CHECKS = {f.__name__: f for f in (robots_ai_access, llms_txt, sitemap_present, no_js_content, open_graph)}
