"""AEO agent checks. Each returns (passed, value, expected)."""
from __future__ import annotations

import re

from checks.common import has_type, is_question, word_count
from core.models import PageContext

DEFINITION_RE = re.compile(r"\b(is|are|means|refers to)\b", re.I)


def _question_answers(ctx: PageContext) -> list[str]:
    """Paragraph text directly following each question heading (H2-H6)."""
    out = []
    for h in ctx.soup.find_all(re.compile(r"^h[2-6]$")):
        if not is_question(h.get_text(" ", strip=True)):
            continue
        nxt = h.find_next_sibling()
        if nxt is not None and nxt.name == "p":
            out.append(nxt.get_text(" ", strip=True))
    return out


def faq_content(ctx: PageContext, p: dict):
    if has_type(ctx, "FAQPage", "QAPage"):
        return True, "FAQPage/QAPage schema", "FAQ schema or 2+ answered questions"
    n = len(_question_answers(ctx))
    return n >= 2, f"{n} answered question headings", "FAQ schema or 2+ answered questions"


def definition_lead(ctx: PageContext, p: dict):
    for para in ctx.paragraphs[:2]:
        for sentence in re.split(r"(?<=[.!?])\s+", para):
            if DEFINITION_RE.search(sentence) and word_count(sentence) <= 30:
                return True, f"{word_count(sentence)}-word definition", "definition in first 2 paragraphs"
    return False, "none found", "definition in first 2 paragraphs"


def snippet_answers(ctx: PageContext, p: dict):
    lo, hi = p.get("min", 40), p.get("max", 60)
    answers = _question_answers(ctx)
    n = sum(1 for a in answers if lo <= word_count(a) <= hi)
    return n >= 1, f"{n} of {len(answers)} answers in range", f">= 1 answer of {lo}-{hi} words"


def steps_structure(ctx: PageContext, p: dict):
    if has_type(ctx, "HowTo"):
        return True, "HowTo schema", "ordered list (3+ steps) or HowTo"
    best = max((len(ol.find_all("li")) for ol in ctx.soup.find_all("ol")), default=0)
    return best >= 3, f"longest ordered list: {best} items", "ordered list (3+ steps) or HowTo"


CHECKS = {f.__name__: f for f in (faq_content, definition_lead, snippet_answers, steps_structure)}
