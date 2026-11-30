"""Lookup helpers for governance rules."""
from __future__ import annotations

from core.models import GovResult

FALLBACK_TITLES = {
    "GOV-01": "Rulebook loaded, valid and hashed",
    "GOV-02": "Operator confirmed permission to audit",
    "GOV-03": "Input is a well-formed https URL",
    "GOV-04": "Host not denied and not a private address",
    "GOV-05": "Content under the size cap",
    "GOV-06": "robots.txt allows our user agent",
    "GOV-07": "Personal data detected and redacted before analysis",
    "GOV-08": "Run rate within limit",
}


def gov_rule(rb: dict, rule_id: str) -> dict:
    for stage in ("preflight", "postflight"):
        for r in ((rb.get("governance") or {}).get(stage) or []):
            if isinstance(r, dict) and r.get("id") == rule_id:
                return r
    return {"id": rule_id, "title": FALLBACK_TITLES.get(rule_id, rule_id), "severity": "block"}


def make_result(rb: dict, rule_id: str, passed: bool, detail: str, stage: str) -> GovResult:
    r = gov_rule(rb, rule_id)
    return GovResult(rule_id=rule_id, title=r.get("title", rule_id),
                     severity=r.get("severity", "block"), passed=passed, detail=detail, stage=stage)


def params(rb: dict, rule_id: str) -> dict:
    return gov_rule(rb, rule_id).get("params") or {}
