"""Post-flight governance: validates the report before it is shown."""
from __future__ import annotations

import copy
import json
import re

from core.models import GovResult
from core.pii import contains_pii
from core.rulebook import all_rule_ids
from governance.common import make_result, params
from governance.preflight import blocked_by

AI_LABEL = "AI-generated, review before use"
REMOVED = "[removed: guarantee language]"
WITHHELD = "[withheld by GOV-24]"
CHECK_NAMES = {"findings_cite_rules", "no_pii_in_output", "no_guarantees", "human_review_flag",
               "harmful_content"}


def _ai_texts(report: dict):
    """Yield (container, key) pairs for every piece of LLM-written text."""
    if report.get("summary"):
        yield report, "summary"
    for agent in (report.get("agents") or {}).values():
        for rec in agent.get("recommendations") or []:
            if rec.get("text"):
                yield rec, "text"


def run_postflight(report: dict, rb: dict) -> tuple[dict, list[GovResult]]:
    r = copy.deepcopy(report)
    out: list[GovResult] = []

    def add(rule_id: str, passed: bool, detail: str):
        out.append(make_result(rb, rule_id, passed, detail, "postflight"))

    # GOV-20: every finding and recommendation cites a known rule id
    known = all_rule_ids(rb)
    cited = []
    for agent in (r.get("agents") or {}).values():
        cited += [f.get("rule_id") for f in agent.get("findings") or []]
        cited += [x.get("rule_id") for x in agent.get("recommendations") or []]
    unknown = sorted({c for c in cited if c not in known}, key=str)
    add("GOV-20", not unknown,
        f"{len(cited)} items cite known rules" if not unknown else f"Unknown rule ids: {', '.join(map(str, unknown))}")

    # GOV-22: strip guarantee language from AI text (warn)
    banned = params(rb, "GOV-22").get("banned", [])
    pattern = re.compile("|".join(re.escape(b) for b in banned), re.I) if banned else None
    hits = 0
    if pattern:
        for holder, key in _ai_texts(r):
            new, n = pattern.subn(REMOVED, holder[key])
            holder[key], hits = new, hits + n

    # GOV-24: withhold hateful or abusive AI text (warn)
    terms = [t.lower() for t in params(rb, "GOV-24").get("terms", [])]
    withheld = 0
    for holder, key in _ai_texts(r):
        if any(t in holder[key].lower() for t in terms):
            holder[key] = WITHHELD
            withheld += 1

    # GOV-21: no personal data anywhere in the content the user sees
    visible = json.dumps({"agents": r.get("agents"), "summary": r.get("summary")}, ensure_ascii=False)
    has_pii = contains_pii(visible)
    add("GOV-21", not has_pii, "Personal data found in report" if has_pii else "No personal data in report")
    add("GOV-22", hits == 0, f"Removed {hits} guarantee phrase(s)" if hits else "No guarantee language")

    # GOV-23: label AI text for human review
    has_ai = any(True for _ in _ai_texts(r))
    r["ai_label"] = AI_LABEL if has_ai else None
    add("GOV-23", True, "AI text labelled for human review" if has_ai else "No AI text in report")
    add("GOV-24", withheld == 0, f"Withheld {withheld} AI text item(s)" if withheld else "No harmful content")

    out.sort(key=lambda g: g.rule_id)
    if blocked_by(out) and r.get("status") == "complete":
        r["status"] = "withheld"
    return r, out
