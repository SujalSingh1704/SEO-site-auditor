"""Combine agent scores into an overall score and band (deterministic)."""
from __future__ import annotations

from core.models import AgentResult


def overall_score(results: dict[str, AgentResult]) -> int | None:
    scores = [r.score for r in results.values() if r.score is not None]
    return round(sum(scores) / len(scores)) if scores else None


def band(score: int | None, rb: dict) -> str:
    if score is None:
        return "Not scored"
    bands = sorted(((rb.get("scoring") or {}).get("bands") or []), key=lambda b: -b.get("min", 0))
    for b in bands:
        if score >= b.get("min", 0):
            return b.get("label", "")
    return "Not scored"
