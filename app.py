"""Agentic Search Visibility Auditor — one Streamlit page.

Five AI agents (SEO, GEO, AEO, ADO, SCO) audit a page, but only after a governance agent
has read the rulebook and confirmed the run is compliant. A second governance pass checks
the report before it is shown.
"""
from __future__ import annotations

import json
import os
import time
from pathlib import Path

import streamlit as st
from dotenv import load_dotenv

from agents.llm import get_llm
from agents.runner import AGENTS
from checks import CHECKS
from core.fetcher import FixtureFetcher, LiveFetcher
from core.rulebook import (
    RulebookError,
    apply_overrides,
    load_rulebook,
    rulebook_hash,
    validate_rulebook,
)
from governance import GOV_CHECKS
from governance.preflight import normalize_url
from pipeline import graph_dot, run_pipeline

ROOT = Path(__file__).resolve().parent
RULEBOOK_PATH = Path(os.environ.get("RULEBOOK_PATH") or ROOT / "config" / "rulebook.yaml")
SAMPLES = ROOT / "samples"
SAMPLE_URL = "https://sample.example/"
KNOWN_CHECKS = set(CHECKS) | GOV_CHECKS

PILLARS = [
    ("SEO", "Search Engine Optimization", "Crawlable, titled, described, structured."),
    ("GEO", "Generative Engine Optimization", "Easy for generative AI to quote and trust."),
    ("AEO", "Answer Engine Optimization", "Works as a direct answer in snippets and AI overviews."),
    ("ADO", "Agent Discovery Optimization", "AI agents and crawlers can find and use the site."),
    ("SCO", "Semantic Content Optimization", "Entities, structured data and topical coverage."),
]
NODE_LABELS = {
    "preflight": "Governance agent · pre-flight",
    "fetch": "Governed fetcher",
    "prepare": "Context builder · PII redaction",
    "seo": "SEO agent", "geo": "GEO agent", "aeo": "AEO agent", "ado": "ADO agent", "sco": "SCO agent",
    "judge": "Judge agent · weighted score",
    "postflight": "Governance agent · post-flight",
    "blocked": "Run stopped",
}

st.set_page_config(page_title="Agentic Search Visibility Auditor",
                   page_icon=str(ROOT / "docs" / "favicon-48.png"), layout="wide")

# Hide Streamlit's top-right toolbar (Share, star, edit, GitHub, menu) for a cleaner public page.
st.markdown(
    """<style>
    [data-testid="stToolbar"], [data-testid="stDecoration"], [data-testid="stAppDeployButton"],
    #MainMenu { display: none !important; }
    [data-testid="stHeader"] { background: transparent; }
    </style>""",
    unsafe_allow_html=True,
)

# ---------- secrets: .env locally, st.secrets on Streamlit Cloud ----------
load_dotenv(ROOT / ".env")
try:
    if "GROQ_API_KEY" in st.secrets:
        os.environ["GROQ_API_KEY"] = str(st.secrets["GROQ_API_KEY"])
    if "LLM_MODEL" in st.secrets:
        os.environ["LLM_MODEL"] = str(st.secrets["LLM_MODEL"])
except Exception:  # noqa: BLE001 - no secrets file is fine
    pass

ss = st.session_state
ss.setdefault("run_times", [])
ss.setdefault("report", None)


# ---------- rulebook: load, apply this session's toggles, validate ----------
def load_effective() -> tuple[dict, dict, list[str]]:
    """Returns (base rulebook, effective rulebook, validation errors)."""
    try:
        base = load_rulebook(RULEBOOK_PATH)
    except RulebookError as e:
        return {}, {}, [str(e)]
    disabled = {
        r["id"]
        for spec in (base.get("agents") or {}).values() if isinstance(spec, dict)
        for r in spec.get("rules") or []
        if isinstance(r, dict) and ss.get(f"rule_{r.get('id')}") is False
    }
    try:
        effective = apply_overrides(base, disabled)
    except ValueError as e:
        return base, base, [str(e)]
    return base, effective, validate_rulebook(effective, KNOWN_CHECKS)


base_rb, rulebook, validation_errors = load_effective()


@st.cache_data(show_spinner=False)
def cached_dot() -> str:
    return graph_dot()


def icon(passed: bool, severity: str) -> str:
    return "✅" if passed else ("⛔" if severity == "block" else "⚠️")


# ---------- header ----------
st.markdown("[← Back to project home](https://sujalsingh1704.github.io/SEO-site-auditor/)")
st.title("🔍 Agentic Search Visibility Auditor")
st.markdown(
    "**Paste a URL and five AI agents (SEO, GEO, AEO, ADO and SCO) audit it, but only after a "
    "governance agent has read the rulebook and confirmed the run is compliant.** Every score comes "
    "from written rules, every finding cites its rule id, and a second governance pass checks the "
    "report before you see it."
)
cols = st.columns(len(PILLARS))
for col, (abbr, name, desc) in zip(cols, PILLARS):
    col.markdown(f"**{abbr}** · {name}")
    col.caption(desc)

# ---------- input ----------
st.subheader("Run an audit")
mode = st.radio("What to audit", ["Live URL", "Sample page"], horizontal=True, key="mode")
if mode == "Live URL":
    url_input = st.text_input("Website URL (https only)", key="url", placeholder="https://example.com")
else:
    st.text_input("Sample site (bundled, never touches the network)", value=SAMPLE_URL,
                  disabled=True, key="sample_url")
    url_input = SAMPLE_URL
consent = st.checkbox("I own this site or have permission to audit it", key="consent")
has_key = bool(os.environ.get("GROQ_API_KEY", "").strip())
ai_on = st.toggle("AI explanations (Groq LLM)", value=has_key, key="ai", disabled=not has_key,
                  help="Adds AI-written recommendations and a summary. Scores never depend on it."
                  if has_key else "Set GROQ_API_KEY to enable. The rule-based audit works without it.")
run_clicked = st.button("Run audit", type="primary", key="run")

with st.expander("Architecture: the multi-agent graph", expanded=False):
    st.caption("LangGraph state graph. Yellow nodes are governance; dashed edges are conditional "
               "routes to the blocked path. The five agents run in parallel.")
    try:
        st.graphviz_chart(cached_dot())
    except Exception:  # noqa: BLE001
        st.code(cached_dot(), language="dot")

# ---------- run ----------
if run_clicked:
    sample = mode == "Sample page"
    fetcher = FixtureFetcher(SAMPLES) if sample else LiveFetcher()
    target = SAMPLE_URL if sample else normalize_url(url_input)
    llm = get_llm() if ai_on else None
    with st.status("Running governed multi-agent audit…", expanded=True) as status:
        def on_node(name: str, update: dict) -> None:
            status.write(f"**{NODE_LABELS.get(name, name)}**")
            for g in update.get("governance") or []:
                status.write(f"{icon(g.passed, g.severity)} `{g.rule_id}` {g.title}: {g.detail}")
            for key, res in (update.get("agent_results") or {}).items():
                score = "not scored" if res.score is None else f"{res.score}/100"
                status.write(f"🤖 {res.name}: {score}")

        report = run_pipeline(target, consent, rulebook, validation_errors, fetcher, llm,
                              ss["run_times"], on_node)
        done = report.get("status") == "complete"
        status.update(label="Audit complete" if done else "Audit stopped by governance",
                      state="complete" if done else "error", expanded=not done)
    ss["run_times"] = [t for t in ss["run_times"] if t > time.time() - 60] + [time.time()]
    ss["report"] = report

# ---------- report ----------
report = ss.get("report")
if report:
    st.subheader("Result")
    gov_rows = [{"": icon(g["passed"], g["severity"]), "Rule": g["rule_id"], "Stage": g["stage"],
                 "Title": g["title"], "Detail": g["detail"]} for g in report.get("governance", [])]
    if report["status"] == "blocked":
        b = report.get("blocked_by") or {}
        st.error(f"⛔ Blocked by {b.get('rule_id')}: {b.get('title')} — {b.get('detail')}")
        st.caption("No analysis agent ran. Fix the issue above and run again.")
    elif report["status"] == "withheld":
        failed = [g for g in report.get("governance", []) if g["stage"] == "postflight"
                  and g["severity"] == "block" and not g["passed"]]
        st.error("⛔ Report withheld by post-flight governance: "
                 + "; ".join(f"{g['rule_id']} {g['title']} ({g['detail']})" for g in failed))
    else:
        agents = report["agents"]
        mcols = st.columns(len(AGENTS) + 1)
        mcols[0].metric("Overall", "—" if report["overall"] is None else f"{report['overall']}/100",
                        report["band"], delta_color="off")
        for col, key in zip(mcols[1:], AGENTS):
            a = agents.get(key) or {}
            col.metric(a.get("name", key.upper()), "—" if a.get("score") is None else f"{a['score']}")
        if report.get("summary"):
            st.info(report["summary"])
            st.caption(f"🧑‍⚖️ {report.get('ai_label')}")
        tabs = st.tabs([agents[k]["name"] for k in AGENTS if k in agents])
        for tab, key in zip(tabs, [k for k in AGENTS if k in agents]):
            a = agents[key]
            with tab:
                if not a["findings"]:
                    st.caption("All rules for this agent are switched off in this session's rulebook.")
                else:
                    st.dataframe([{"": "✅" if f["passed"] else "❌", "Rule": f["rule_id"],
                                   "Check": f["title"], "Found": f["value"], "Expected": f["expected"],
                                   "Weight": f["weight"]} for f in a["findings"]],
                                 hide_index=True, width="stretch")
                if a["recommendations"]:
                    st.markdown("**AI recommendations**")
                    for rec in a["recommendations"]:
                        st.markdown(f"- `{rec['rule_id']}` {rec['text']}")
                    st.caption(f"🧑‍⚖️ {report.get('ai_label')}")
                elif a.get("llm_note"):
                    st.caption(a["llm_note"])
    with st.expander("Governance log", expanded=report["status"] != "complete"):
        st.dataframe(gov_rows, hide_index=True, width="stretch")
        st.caption(f"Rulebook v{report.get('rulebook_version')} · SHA-256 {report.get('rulebook_hash')}")
    st.download_button("Download JSON report", json.dumps(report, indent=2, default=str),
                       file_name="visibility-audit.json", mime="application/json", key="download")

# ---------- rulebook ----------
st.subheader("Rulebook")
if not base_rb:
    st.error("⛔ GOV-01: " + "; ".join(validation_errors))
else:
    st.markdown(f"**{base_rb.get('name')}** · v{base_rb.get('version')} · owner: {base_rb.get('owner')}")
    st.caption(f"Effective rulebook SHA-256 (this session): `{rulebook_hash(rulebook)}`")
    if validation_errors:
        st.error("⛔ GOV-01 will block runs: " + "; ".join(validation_errors))
    for p in base_rb.get("principles") or []:
        st.markdown(f"- {p}")
    with st.expander("🔒 Governance rules (locked, cannot be switched off)"):
        rows = []
        for stage in ("preflight", "postflight"):
            for r in (base_rb.get("governance") or {}).get(stage) or []:
                rows.append({"": "🔒", "Rule": r.get("id"), "Stage": stage, "Severity": r.get("severity"),
                             "Title": r.get("title"), "Why": r.get("why")})
        st.dataframe(rows, hide_index=True, width="stretch")
    st.caption("Agent rules: switch any off for this session. The rulebook is re-validated and "
               "re-hashed, and the check disappears from the next report. Policy, not code.")
    rcols = st.columns(len(AGENTS))
    for col, key in zip(rcols, AGENTS):
        spec = (base_rb.get("agents") or {}).get(key) or {}
        with col:
            st.markdown(f"**{spec.get('name', key.upper())}**")
            for r in spec.get("rules") or []:
                if not isinstance(r, dict) or not r.get("id"):
                    continue  # GOV-01 already reports the malformed rule
                st.checkbox(f"{r['id']} {r.get('title', '')}", value=ss.get(f"rule_{r['id']}", True),
                            key=f"rule_{r['id']}")
    with st.expander("Raw rulebook (YAML)"):
        st.code(RULEBOOK_PATH.read_text(encoding="utf-8"), language="yaml")
