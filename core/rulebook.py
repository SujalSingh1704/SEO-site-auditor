"""Load, hash, validate and override the YAML rulebook."""
from __future__ import annotations

import copy
import hashlib
import json
from pathlib import Path

import yaml

LOCKED_GOV_IDS: frozenset[str] = frozenset(
    [f"GOV-0{i}" for i in range(1, 9)] + [f"GOV-{i}" for i in range(20, 25)]
)
LOCKED_BLOCK_IDS: frozenset[str] = frozenset(
    ["GOV-01", "GOV-02", "GOV-03", "GOV-04", "GOV-05", "GOV-06", "GOV-08", "GOV-20", "GOV-21"])
AGENT_KEYS = ("seo", "geo", "aeo", "ado", "sco")


class RulebookError(Exception):
    """The rulebook file is missing or cannot be parsed."""


def load_rulebook(path: str | Path) -> dict:
    try:
        raw = Path(path).read_text(encoding="utf-8")
    except OSError as e:
        raise RulebookError(f"Cannot read rulebook: {e}") from e
    try:
        data = yaml.safe_load(raw)
    except yaml.YAMLError as e:
        raise RulebookError(f"Rulebook is not valid YAML: {e}") from e
    if not isinstance(data, dict):
        raise RulebookError("Rulebook must be a YAML mapping")
    return data


def rulebook_hash(rb: dict) -> str:
    canonical = json.dumps(rb, sort_keys=True, ensure_ascii=False, default=str)
    return hashlib.sha256(canonical.encode("utf-8")).hexdigest()


def _gov_rules(rb: dict) -> list[dict]:
    gov = rb.get("governance") or {}
    out: list[dict] = []
    for stage in ("preflight", "postflight"):
        rules = gov.get(stage) or []
        if isinstance(rules, list):
            out.extend(r for r in rules if isinstance(r, dict))
    return out


def _all_agent_rules(rb: dict) -> list[dict]:
    out: list[dict] = []
    for spec in (rb.get("agents") or {}).values():
        if isinstance(spec, dict):
            out.extend(r for r in (spec.get("rules") or []) if isinstance(r, dict))
    return out


def all_rule_ids(rb: dict) -> set[str]:
    return {r.get("id") for r in _gov_rules(rb) + _all_agent_rules(rb) if r.get("id")}


def agent_rules(rb: dict, agent: str) -> list[dict]:
    spec = (rb.get("agents") or {}).get(agent) or {}
    return [r for r in (spec.get("rules") or []) if r.get("enabled", True)]


def validate_rulebook(rb: dict, known_checks: set[str]) -> list[str]:
    errors: list[str] = []
    if not isinstance(rb.get("governance"), dict):
        errors.append("Missing 'governance' section")
    if not isinstance(rb.get("agents"), dict):
        errors.append("Missing 'agents' section")
    for key in AGENT_KEYS:
        if not isinstance((rb.get("agents") or {}).get(key), dict):
            errors.append(f"Missing agent '{key}'")

    gov = _gov_rules(rb)
    present = {r.get("id"): r for r in gov}
    for rid in sorted(LOCKED_GOV_IDS):
        rule = present.get(rid)
        if rule is None:
            errors.append(f"Locked governance rule {rid} is missing")
        elif rule.get("enabled", True) is False:
            errors.append(f"Locked governance rule {rid} cannot be disabled")
        elif rule.get("locked") is not True:
            errors.append(f"Governance rule {rid} must have locked: true")
        elif rid in LOCKED_BLOCK_IDS and rule.get("severity") != "block":
            errors.append(f"Locked governance rule {rid} must keep severity: block")

    seen: set[str] = set()
    for rule in gov + _all_agent_rules(rb):
        rid = rule.get("id")
        if not rid:
            errors.append(f"Rule without an id: {rule.get('title', '?')}")
            continue
        if rid in seen:
            errors.append(f"Duplicate rule id {rid}")
        seen.add(rid)
        check = rule.get("check")
        if check not in known_checks:
            errors.append(f"Rule {rid} uses unknown check '{check}'")
    return errors


def apply_overrides(rb: dict, disabled: set[str]) -> dict:
    gov_ids = {r.get("id") for r in _gov_rules(rb)}
    locked = sorted(set(disabled) & (gov_ids | LOCKED_GOV_IDS))
    if locked:
        raise ValueError(f"Governance rules are locked and cannot be disabled: {', '.join(locked)}")
    effective = copy.deepcopy(rb)
    for rule in _all_agent_rules(effective):
        if rule.get("id") in disabled:
            rule["enabled"] = False
    return effective
