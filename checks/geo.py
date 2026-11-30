"""GEO agent checks. Each returns (passed, value, expected)."""
from __future__ import annotations

import re

from checks.common import host, is_question, word_count
from core.models import PageContext

NUMBER_RE = re.compile(r"\d[\d,]*(?:\.\d+)?\s*%?")


def answer_first(ctx: PageContext, p: dict):
    limit = p.get("maxWords", 60)
    first = next((para for para in ctx.paragraphs if word_count(para) > 0), "")
    n = word_count(first)
    if not n:
        return False, "no opening paragraph", f"<= {limit} words"
    return n <= limit, f"{n} words", f"<= {limit} words"


def stats_present(ctx: PageContext, p: dict):
    need = p.get("min", 3)
    n = len(NUMBER_RE.findall(ctx.text))
    return n >= need, f"{n} numbers", f">= {need}"


def outbound_citations(ctx: PageContext, p: dict):
    need = p.get("min", 2)
    own = host(ctx.url)
    n = len({h for h in (host(u) for u, _ in ctx.links) if h and h != own})
    return n >= need, f"{n} external sources", f">= {need}"


def author_byline(ctx: PageContext, p: dict):
    if ctx.meta.get("author"):
        return True, "meta author", "named author or organisation"
    for node in ctx.jsonld:
        if node.get("author") or node.get("publisher"):
            return True, "JSON-LD author/publisher", "named author or organisation"
    if ctx.soup.find(attrs={"rel": "author"}) or ctx.soup.find(class_=re.compile("author|byline", re.I)):
        return True, "byline element", "named author or organisation"
    return False, "missing", "named author or organisation"


def freshness(ctx: PageContext, p: dict):
    if ctx.soup.find("time", attrs={"datetime": True}):
        return True, "<time datetime>", "machine-readable date"
    for key in ("article:published_time", "article:modified_time", "date", "last-modified"):
        if ctx.meta.get(key):
            return True, f"meta {key}", "machine-readable date"
    for node in ctx.jsonld:
        if node.get("dateModified") or node.get("datePublished"):
            return True, "JSON-LD date", "machine-readable date"
    return False, "missing", "machine-readable date"


def question_headings(ctx: PageContext, p: dict):
    need = p.get("min", 2)
    n = sum(1 for lvl, t in ctx.headings if lvl >= 2 and is_question(t))
    return n >= need, f"{n} question headings", f">= {need}"


def short_paragraphs(ctx: PageContext, p: dict):
    limit = p.get("maxAvgWords", 80)
    if not ctx.paragraphs:
        return False, "no paragraphs", f"avg <= {limit} words"
    avg = sum(word_count(x) for x in ctx.paragraphs) / len(ctx.paragraphs)
    return avg <= limit, f"avg {avg:.0f} words", f"avg <= {limit} words"


def lists_tables(ctx: PageContext, p: dict):
    n = len(ctx.soup.find_all(["ul", "ol", "table"]))
    return n > 0, f"{n} lists/tables", ">= 1 list or table"


CHECKS = {f.__name__: f for f in (
    answer_first, stats_present, outbound_citations, author_byline, freshness,
    question_headings, short_paragraphs, lists_tables,
)}
