"""LangGraph multi-agent pipeline with governance before and after the agents.

preflight ─┬─► fetch ─┬─► prepare ─► (seo | geo | aeo | ado | sco) ─► judge ─► postflight ─► END
           └─► blocked ◄┘
"""
from __future__ import annotations

import operator
import time
from dataclasses import asdict
from typing import Annotated, Callable, TypedDict

from langgraph.graph import END, StateGraph

from agents.judge import band, overall_score
from agents.llm import LLM, summarize
from agents.runner import AGENTS, run_agent
from core.fetcher import FetchBlocked, FetchError, Fetcher, FixtureFetcher
from core.models import AgentResult, FetchResult, GovResult, PageContext
from core.page import build_context
from core.rulebook import rulebook_hash
from governance.common import make_result, params
from governance.postflight import run_postflight
from governance.preflight import blocked_by, run_preflight


def _merge(a: dict, b: dict) -> dict:
    return {**a, **b}


class PipelineState(TypedDict, total=False):
    url: str
    consent: bool
    rulebook: dict
    rulebook_hash: str
    validation_errors: list[str]
    run_times: list[float]
    now: float
    fetch: FetchResult | None
    ctx: PageContext | None
    governance: Annotated[list[GovResult], operator.add]
    agent_results: Annotated[dict[str, AgentResult], _merge]
    report: dict


def _base_report(state: PipelineState) -> dict:
    rb = state["rulebook"]
    return {
        "status": "complete",
        "url": state["url"],
        "rulebook_version": str(rb.get("version", "")),
        "rulebook_hash": state["rulebook_hash"],
        "blocked_by": None,
        "governance": [],
        "agents": {},
        "overall": None,
        "band": "Not scored",
        "summary": None,
        "ai_label": None,
    }


def build_graph(fetcher: Fetcher, llm: LLM | None):
    def preflight(state: PipelineState):
        results = run_preflight(state["rulebook"], state["validation_errors"], state["url"],
                                state["consent"], state["run_times"], state["now"],
                                fetcher.resolves_dns)
        return {"governance": results}

    def fetch(state: PipelineState):
        rb = state["rulebook"]
        try:
            fr = fetcher.fetch(state["url"],
                               max_bytes=int(params(rb, "GOV-05").get("maxBytes", 1_500_000)),
                               user_agent=params(rb, "GOV-06").get("userAgent", "SearchVisibilityAuditor"),
                               deny=params(rb, "GOV-04").get("deny", []))
        except FetchBlocked as e:
            return {"governance": [make_result(rb, e.rule_id, False, e.detail, "fetch")]}
        except FetchError as e:
            return {"governance": [GovResult("FETCH", "Page could not be fetched", "block", False,
                                             str(e)[:200], "fetch")]}
        return {"fetch": fr, "governance": [
            make_result(rb, "GOV-05", True, f"{fr.size} bytes", "fetch"),
            make_result(rb, "GOV-06", True, "robots.txt allows this page", "fetch"),
        ]}

    def prepare(state: PipelineState):
        ctx = build_context(state["fetch"])
        n = ctx.pii_redactions
        detail = f"Redacted {n} personal data item(s) before analysis" if n else "No personal data found"
        return {"ctx": ctx, "governance": [make_result(state["rulebook"], "GOV-07", n == 0, detail, "prepare")]}

    def agent_node(key: str):
        def node(state: PipelineState):
            return {"agent_results": {key: run_agent(key, state["ctx"], state["rulebook"], llm)}}
        node.__name__ = key
        return node

    def judge(state: PipelineState):
        results = {k: state["agent_results"][k] for k in AGENTS if k in state["agent_results"]}
        overall = overall_score(results)
        b = band(overall, state["rulebook"])
        report = _base_report(state)
        report.update(agents={k: asdict(v) for k, v in results.items()}, overall=overall, band=b,
                      summary=summarize(llm, overall, b, results))
        return {"report": report}

    def postflight(state: PipelineState):
        report, results = run_postflight(state["report"], state["rulebook"])
        report["governance"] = [asdict(g) for g in state["governance"] + results]
        return {"report": report, "governance": results}

    def blocked(state: PipelineState):
        report = _base_report(state)
        b = blocked_by(state["governance"])
        report.update(status="blocked", governance=[asdict(g) for g in state["governance"]],
                      blocked_by={"rule_id": b.rule_id, "title": b.title, "detail": b.detail} if b else None)
        return {"report": report}

    def route(state: PipelineState) -> str:
        return "blocked" if blocked_by(state["governance"]) else "ok"

    g = StateGraph(PipelineState)
    for name, fn in (("preflight", preflight), ("fetch", fetch), ("prepare", prepare),
                     ("judge", judge), ("postflight", postflight), ("blocked", blocked)):
        g.add_node(name, fn)
    for key in AGENTS:
        g.add_node(key, agent_node(key))
    g.set_entry_point("preflight")
    g.add_conditional_edges("preflight", route, {"ok": "fetch", "blocked": "blocked"})
    g.add_conditional_edges("fetch", route, {"ok": "prepare", "blocked": "blocked"})
    for key in AGENTS:
        g.add_edge("prepare", key)
    g.add_edge(list(AGENTS), "judge")
    g.add_edge("judge", "postflight")
    g.add_edge("postflight", END)
    g.add_edge("blocked", END)
    return g.compile()


def run_pipeline(url: str, consent: bool, rulebook: dict, validation_errors: list[str],
                 fetcher: Fetcher, llm: LLM | None, run_times: list[float],
                 on_node: Callable[[str, dict], None] | None = None) -> dict:
    state: PipelineState = {
        "url": url, "consent": consent, "rulebook": rulebook,
        "rulebook_hash": rulebook_hash(rulebook), "validation_errors": list(validation_errors),
        "run_times": list(run_times), "now": time.time(), "fetch": None, "ctx": None,
        "governance": [], "agent_results": {}, "report": {},
    }
    try:
        report: dict = {}
        for update in build_graph(fetcher, llm).stream(state, stream_mode="updates"):
            for name, delta in update.items():
                if on_node:
                    on_node(name, delta or {})
                if delta and "report" in delta:
                    report = delta["report"]
        return report or _system_error(state, "Pipeline ended without a report")
    except Exception as e:  # noqa: BLE001 - the UI must never see a traceback
        return _system_error(state, f"{type(e).__name__}: {str(e)[:160]}")


def _system_error(state: PipelineState, detail: str) -> dict:
    report = _base_report(state)
    report.update(status="blocked",
                  blocked_by={"rule_id": "SYSTEM", "title": "Internal error", "detail": detail})
    return report


def graph_dot() -> str:
    graph = build_graph(FixtureFetcher("samples"), None).get_graph()
    lines = ["digraph G {", '  rankdir=LR; node [shape=box, style="rounded,filled", fillcolor="#eef2ff"];']
    for node_id in graph.nodes:
        if node_id in ("__start__", "__end__"):
            shape = "circle" if node_id == "__start__" else "doublecircle"
            lines.append(f'  "{node_id}" [label="", shape={shape}, width=0.25, fillcolor="#334155"];')
        elif node_id in ("preflight", "postflight", "blocked"):
            lines.append(f'  "{node_id}" [fillcolor="#fde68a"];')
    for e in graph.edges:
        style = ' [style=dashed]' if e.conditional else ""
        lines.append(f'  "{e.source}" -> "{e.target}"{style};')
    lines.append("}")
    return "\n".join(lines)
