"""Run one agent: its enabled rulebook checks, a weighted score, then optional LLM advice."""
from __future__ import annotations

from agents.llm import LLM, recommend
from checks import CHECKS
from core.models import AgentResult, Finding, PageContext
from core.pii import redact
from core.rulebook import agent_rules

AGENTS = ("seo", "geo", "aeo", "ado", "sco")


def run_agent(agent: str, ctx: PageContext, rb: dict, llm: LLM | None) -> AgentResult:
    spec = (rb.get("agents") or {}).get(agent) or {}
    findings: list[Finding] = []
    for rule in agent_rules(rb, agent):
        check = CHECKS[rule["check"]]
        try:
            passed, value, expected = check(ctx, rule.get("params") or {})
        except Exception as e:  # noqa: BLE001 - a broken check must not crash the run
            passed, value, expected = False, f"check error: {type(e).__name__}", "check runs"
        findings.append(Finding(rule["id"], rule.get("title", rule["id"]), bool(passed),
                                redact(str(value))[0], redact(str(expected))[0],
                                int(rule.get("weight", 1))))
    total = sum(f.weight for f in findings)
    score = round(100 * sum(f.weight for f in findings if f.passed) / total) if total else None
    rule_ids = {f.rule_id for f in findings}
    recs, note = recommend(llm, agent, rule_ids, findings, ctx) if findings else ([], None)
    return AgentResult(agent=agent, name=spec.get("name", agent.upper()), score=score,
                       findings=findings, recommendations=recs, llm_note=note)
