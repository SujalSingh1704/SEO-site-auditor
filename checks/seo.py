"""SEO agent checks. Each returns (passed, value, expected)."""
from __future__ import annotations

from checks.common import short, word_count as _wc
from core.models import PageContext


def title_length(ctx: PageContext, p: dict):
    lo, hi = p.get("min", 30), p.get("max", 60)
    n = len(ctx.title)
    return lo <= n <= hi, f"{n} chars: {short(ctx.title, 40)!r}" if n else "no title", f"{lo}-{hi} chars"


def meta_description(ctx: PageContext, p: dict):
    lo, hi = p.get("min", 70), p.get("max", 160)
    n = len(ctx.meta_description)
    return lo <= n <= hi, f"{n} chars" if n else "missing", f"{lo}-{hi} chars"


def single_h1(ctx: PageContext, p: dict):
    n = len(ctx.h1s)
    return n == 1, f"{n} H1", "exactly 1 H1"


def heading_order(ctx: PageContext, p: dict):
    prev = None
    for lvl, text in ctx.headings:
        if prev is not None and lvl > prev + 1:
            return False, f"H{prev} → H{lvl} ({short(text, 30)!r})", "no skipped levels"
        prev = lvl
    return True, f"{len(ctx.headings)} headings in order", "no skipped levels"


def canonical(ctx: PageContext, p: dict):
    for link in ctx.soup.find_all("link", href=True):
        rel = link.get("rel") or []
        rel = rel if isinstance(rel, list) else [rel]
        if "canonical" in [r.lower() for r in rel]:
            return True, short(link["href"]), "canonical link"
    return False, "missing", "canonical link"


def img_alt(ctx: PageContext, p: dict):
    total = len(ctx.images)
    if total == 0:
        return True, "no images", "alt text on images"
    ratio_needed = p.get("minRatio", 0.9)
    with_alt = sum(1 for _, alt in ctx.images if alt)
    return with_alt / total >= ratio_needed, f"{with_alt}/{total} with alt", f">= {int(ratio_needed * 100)}%"


def html_lang(ctx: PageContext, p: dict):
    return bool(ctx.html_lang), ctx.html_lang or "missing", "lang attribute"


def viewport(ctx: PageContext, p: dict):
    v = ctx.meta.get("viewport", "")
    return bool(v), short(v) or "missing", "viewport meta"


def not_noindex(ctx: PageContext, p: dict):
    robots = " ".join(ctx.meta.get(k, "") for k in ("robots", "googlebot")).lower()
    if "noindex" in robots:
        return False, "noindex", "indexable"
    return True, "indexable", "indexable"


def word_count(ctx: PageContext, p: dict):
    lo = p.get("min", 300)
    n = _wc(ctx.text)
    return n >= lo, f"{n} words", f">= {lo} words"


CHECKS = {f.__name__: f for f in (
    title_length, meta_description, single_h1, heading_order, canonical,
    img_alt, html_lang, viewport, not_noindex, word_count,
)}
